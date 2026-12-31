"""Projects: their details, parts, files and builds."""

import io
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, request, send_file

from ..blocks import fill_block, find_block, list_places, put_back, trim_blocks
from ..connections import restore_line, save_of_line
from ..database import get_db
from ..forms import whole_number
from ..part_data import FIELDS, KIND_OF, DataError, describe_kinds, value_input, value_text
from ..part_profiles import line_params
from ..parts import find_by_part_number, find_components, get_component
from ..photos import photo_type
from ..pins import restore_plan, saved_rows
from ..power import LOAD_COLUMNS, get_load, list_rails
from ..power_sources import (
    SUPPLY_FIELDS,
    describe_supply,
    find_made_rail,
    load_project_values,
    release_rail,
    save_project_values,
    set_opted_out,
    suggest_project_values,
    sync_rails,
    take_over_rail,
)
from ..project_companions import load_covered, load_skipped, set_covered, set_skipped
from ..project_copy import copy_project
from ..projects import (
    MAX_DELETED,
    MAX_LINES,
    MAX_QUANTITY,
    MAX_UNITS,
    STATUSES,
    StockError,
    add_line,
    all_parts,
    build,
    get_project,
    list_builds,
    list_lines,
    list_projects,
    list_users_of,
    match_parts,
    read_list,
    refill_missing,
    touch,
    undo_build,
    uses_project,
)
from ..stock_history import MAX_NOTE, write_time
from ..web import is_pdf
from .common import ApiError, body, count_parts, read_form, text_field
from .parts import describe_part

bp = Blueprint('projects', __name__, url_prefix='/api/projects')

MAX_NAME = 80
MAX_DESCRIPTION = 500
MAX_NOTES = 50_000
MAX_LINKS = 50
MAX_UPLOAD = 50 * 1024 * 1024
NOT_FOUND = 'Project not found.'
NO_LINE = 'That part is no longer in the project.'
# How the pictures start that every browser can show.


def require_project(project_id):
    project = get_project(project_id)
    if project is None:
        raise ApiError(NOT_FOUND, status=404)
    return project


def read_units(text):
    units = whole_number(text)
    if units is None or not 1 <= units <= MAX_UNITS:
        raise ApiError(f'The number of units must be a whole number from 1 to {MAX_UNITS:,}.')
    return units


def read_quantity(text):
    quantity = whole_number(text)
    if quantity is None or not 1 <= quantity <= MAX_QUANTITY:
        raise ApiError(f'The quantity must be a whole number from 1 to {MAX_QUANTITY:,}.')
    return quantity


def read_note(form):
    note = text_field(form, 'note')
    if len(note) > MAX_NOTE:
        raise ApiError(f'The note can have at most {MAX_NOTE} characters.')
    return note


@bp.get('')
def show_projects():
    deleted = get_db().execute(
        'SELECT id, name, deleted_at FROM projects WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC, id DESC'
    )
    return {'projects': list_projects(), 'deleted': [dict(row) for row in deleted]}


@bp.post('')
def create_project():
    return add_project(body()), 201


def add_project(form):
    values = read_details(form)
    db = get_db()
    project_id = db.execute(
        f"""INSERT INTO projects ({', '.join(values)}, changed_at) VALUES ({', '.join('?' for _ in values)}, ?)""",
        (*values.values(), write_time(datetime.now(UTC))),
    ).lastrowid
    db.commit()
    return {'id': project_id, 'message': f'{values["name"]} was added.'}


def read_details(form):
    """Return the columns of a project from a form with all of its details."""
    errors = []
    values = {name: text_field(form, name) for name in ('name', 'description', 'notes')}
    values['status'] = text_field(form, 'status') or 'idea'
    if not values['name']:
        errors.append('Enter a name for the project.')
    for name, limit in (('name', MAX_NAME), ('description', MAX_DESCRIPTION), ('notes', MAX_NOTES)):
        if len(values[name]) > limit:
            verb = 'have' if name == 'notes' else 'has'
            errors.append(f'The {name} {verb} more than {limit:,} characters.')
    if values['status'] not in STATUSES:
        errors.append('Choose a status.')
    links = form.get('links')
    rows = [read_form(row) for row in links] if isinstance(links, list) else []
    rows = [{'title': text_field(row, 'title'), 'url': text_field(row, 'url')} for row in rows]
    rows = [row for row in rows if any(row.values())]
    if len(rows) > MAX_LINKS:
        errors.append(f'A project can have at most {MAX_LINKS} links.')
    if not all(re.fullmatch(r'https?://\S+', row['url'], re.IGNORECASE) for row in rows):
        errors.append('Each link must start with http:// or https://.')
    if errors:
        raise ApiError(*errors)
    return {**values, 'links': json.dumps(rows)}


def copy_name(name):
    """The name of a copy, which still fits when the name of the project is as long as it may be."""
    return f'{name[: MAX_NAME - len(" (copy)")].rstrip()} (copy)'


@bp.post('/<int:project_id>/copy')
def copy(project_id):
    """Make a copy of a project, such as for a new version of a board."""
    project = require_project(project_id)
    name = text_field(body(), 'name') or copy_name(project['name'])
    if len(name) > MAX_NAME:
        raise ApiError(f'The name has more than {MAX_NAME:,} characters.')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    new_id = copy_project(db, project_id, name)
    db.commit()
    return {'id': new_id, 'message': f'{name} was made from {project["name"]}.'}, 201


@bp.get('/<int:project_id>')
def show_project(project_id):
    """Return a project, with what is missing for as many units as asked for."""
    project = require_project(project_id)
    units = read_units(request.args.get('units', '1'))
    db = get_db()
    files = db.execute(
        'SELECT id, filename, photo_type, size FROM project_files WHERE project_id = ? ORDER BY id', (project_id,)
    )
    summary = next(row for row in list_projects() if row['id'] == project_id)
    return {
        'project': {**project, **summary},
        'units': units,
        'lines': [describe_line(line) for line in list_lines(project_id, units)],
        'files': [
            {**{key: row[key] for key in ('id', 'filename', 'size')}, 'is_photo': bool(row['photo_type'])}
            for row in files
        ],
        'builds': list_builds(project_id),
    }


def describe_line(line):
    return {
        **line,
        'component': describe_part(line['component']) if line['component'] else None,
        'substitutes': [describe_part(part) for part in line['substitutes']],
        'parts': [describe_line(part) for part in line['parts']],
    }


@bp.put('/<int:project_id>')
def edit_project(project_id):
    return change_project(project_id, body())


def change_project(project_id, form):
    """Change a project's details. What the form leaves out stays."""
    project = require_project(project_id)
    values = read_details(
        {**{key: project[key] for key in ('name', 'description', 'status', 'notes', 'links')}, **form}
    )
    db = get_db()
    db.execute(
        f'UPDATE projects SET {", ".join(f"{column} = ?" for column in values)} WHERE id = ?',
        (*values.values(), project_id),
    )
    touch(db, project_id)
    db.commit()
    return {'message': f'{values["name"]} was changed.'}


@bp.delete('/<int:project_id>')
def delete_project(project_id):
    """Put a project aside, so that it can be brought back. Only the last few are kept."""
    project = require_project(project_id)
    users = list_users_of(project_id)
    if users:
        raise ApiError(f'{project["name"]} is a part of {", ".join(users)}. Remove it there first.', status=409)
    db = get_db()
    db.execute('UPDATE projects SET deleted_at = ? WHERE id = ?', (write_time(datetime.now(UTC)), project_id))
    db.execute(
        """DELETE FROM projects WHERE deleted_at IS NOT NULL AND id NOT IN (
            SELECT id FROM projects WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC, id DESC LIMIT ?
        )""",
        (MAX_DELETED,),
    )
    db.commit()
    return {'message': f'{project["name"]} was deleted.'}


@bp.post('/<int:project_id>/restore')
def restore_project(project_id):
    db = get_db()
    restored = db.execute(
        'UPDATE projects SET deleted_at = NULL WHERE id = ? AND deleted_at IS NOT NULL', (project_id,)
    ).rowcount
    db.commit()
    if not restored:
        raise ApiError('That project can no longer be restored.', status=409)
    return {'message': f'{require_project(project_id)["name"]} was restored.'}


@bp.post('/<int:project_id>/parts')
def add_parts(project_id):
    return add_lines(project_id, body())


def add_lines(project_id, form):
    """Add parts of the inventory, others by their number, and other projects. All of them, or none if one is wrong."""
    require_project(project_id)
    rows = form.get('parts')
    rows = [read_form(row) for row in rows] if isinstance(rows, list) else []
    if not rows:
        raise ApiError('Choose at least one part.')
    if len(rows) > MAX_LINES:
        raise ApiError(f'Add at most {MAX_LINES} parts at a time.')
    everything = find_components({})[0]
    components = {component['id']: component for component in everything}
    lines, blocks = [], []
    for row in rows:
        component_id, part_number = text_field(row, 'component_id'), text_field(row, 'part_number')
        component = module = None
        if text_field(row, 'module_id'):
            module = require_project(whole_number(row['module_id']))
            if uses_project(module['id'], project_id):
                raise ApiError(f'{module["name"]} cannot be a part of this project, because it contains it.')
        elif component_id:
            component = components.get(component_id)
            if component is None:
                raise ApiError(f'{component_id} is no longer in the inventory.', status=404)
        elif part_number:
            component = next(iter(find_by_part_number(everything, part_number)), None)
        else:
            raise ApiError('Enter a part number.')
        block_id = None
        if text_field(row, 'block_id'):
            block_id = whole_number(row['block_id'])
            if find_block(project_id, block_id) is None:
                raise ApiError('That block is no longer in the diagram.', status=404)
        blocks.append(block_id)
        texts = part_number, text_field(row, 'description'), read_note(row)
        lines.append((component, *texts, read_quantity(row.get('quantity')), module))
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    ids = [
        fill_block(db, project_id, block_id, line) if block_id else add_line(db, project_id, *line)
        for line, block_id in zip(lines, blocks, strict=True)
    ]
    for line_id, row in zip(ids, rows, strict=True):
        if text_field(row, 'made_rail').isdecimal():
            # Undo after removing a part whose rail has stayed.
            take_over_rail(db, project_id, int(row['made_rail']), line_id)
        if isinstance(row.get('restore'), dict):
            restore_power(db, project_id, line_id, row['restore'])
            if isinstance(row['restore'].get('pins'), list):
                restore_plan(db, line_id, row['restore']['pins'])
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': f'Added {count_parts(len(set(ids)))}.', 'ids': ids}


def plain_amount(value):
    """Return a current or a percent that Undo sent back, if it is one, as it was saved: a plain number."""
    if not isinstance(value, str) or len(value) > 30:
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return value if number.is_finite() and 0 <= number <= 1000 else None


def restore_power(db, project_id, line_id, saved):
    """Bring back what a part that was removed had in the power budget: its parameters, inputs and rails."""
    rails = {rail['id'] for rail in list_rails(project_id)}
    texts = ('params', 'connections')
    saved = {key: value for key, value in saved.items() if isinstance(value, dict if key in texts else list)}
    for rail_id in saved.get('made_rails', []):
        if isinstance(rail_id, int) and rail_id in rails:
            take_over_rail(db, project_id, rail_id, line_id)
    for row in saved.get('inputs', []):
        if not isinstance(row, dict) or not isinstance(row.get('input_key'), str) or not row['input_key']:
            continue
        values = [plain_amount(row.get(name)) for name in LOAD_COLUMNS[1:]]
        rail_id = row.get('rail_id') if row.get('rail_id') in rails else None
        db.execute(
            'INSERT OR REPLACE INTO project_inputs (line_id, input_key, rail_id, current_a, sleep_current_a, '
            'active_percent) VALUES (?, ?, ?, ?, ?, ?)',
            (line_id, row['input_key'][:40], rail_id, *values),
        )
    for key in saved.get('opted_out', []):
        if isinstance(key, str) and len(key) <= 40:
            set_opted_out(db, line_id, True, key)
    for key in saved.get('opted_in', []):
        if isinstance(key, str) and len(key) <= 40:
            set_opted_out(db, line_id, False, key)
    for key in saved.get('skipped', []):
        if isinstance(key, str) and len(key) <= 300:
            set_skipped(db, line_id, key, True)
    lines = {row['id'] for row in db.execute('SELECT id FROM project_parts WHERE project_id = ?', (project_id,))}
    for row in saved.get('covers', []):
        # None stands for the part that comes back.
        if not isinstance(row, dict) or not isinstance(row.get('key'), str) or len(row['key']) > 300:
            continue
        owner, covered_by = (row.get(name) or line_id for name in ('line_id', 'covered_by'))
        if owner in lines and covered_by in lines and owner != covered_by:
            set_covered(db, owner, row['key'], covered_by)
    put_back(db, project_id, line_id, saved.get('blocks'))
    restore_line(db, project_id, line_id, saved.get('connections'))
    params = saved.get('params')
    if isinstance(params, dict):
        clean = {key: value for key, value in params.items() if isinstance(key, str) and isinstance(value, str)}
        db.execute('UPDATE project_parts SET params = ? WHERE id = ?', (json.dumps(clean), line_id))


@bp.post('/read-list')
def read_pasted_list():
    """Tell which parts a pasted list has. Nothing is saved."""
    text = body().get('text')
    rows = read_list(text) if isinstance(text, str) else []
    if not rows:
        raise ApiError('No parts were found in this text. Put each part on a line of its own.')
    if len(rows) > MAX_LINES:
        raise ApiError(f'This list has more than {MAX_LINES} parts. Paste it in pieces.')
    return {'parts': match_parts(rows)}


def require_line(project_id, line_id):
    row = (
        get_db()
        .execute('SELECT * FROM project_parts WHERE id = ? AND project_id = ?', (line_id, project_id))
        .fetchone()
    )
    if row is None:
        raise ApiError(NO_LINE, status=404)
    return row


@bp.patch('/<int:project_id>/parts/<int:line_id>')
def change_part(project_id, line_id):
    return change_line(project_id, line_id, body())


def change_line(project_id, line_id, form):
    """Change the quantity or note of a part, or use another part instead."""
    require_project(project_id)
    require_line(project_id, line_id)
    changes = {}
    if 'quantity' in form:
        changes['quantity'] = read_quantity(form['quantity'])
    if 'note' in form:
        changes['note'] = read_note(form)
    if 'component_id' in form:
        component = get_component(text_field(form, 'component_id'))
        if component is None:
            raise ApiError('That part is no longer in the inventory.', status=404)
        changes |= {
            'module_id': None,
            'component_id': component['id'],
            'part_number': component['id'],
            'description': component['description'],
        }
    if not changes:
        raise ApiError('Choose what to change.')
    db = get_db()
    db.execute(
        f'UPDATE project_parts SET {", ".join(f"{column} = ?" for column in changes)} WHERE id = ?',
        (*changes.values(), line_id),
    )
    trim_blocks(db, line_id)
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The parts list was changed.'}


@bp.delete('/<int:project_id>/parts/<int:line_id>')
def remove_part(project_id, line_id):
    require_project(project_id)
    line = require_line(project_id, line_id)
    load, rail = get_load(line_id), find_made_rail(line_id)
    db = get_db()
    kept = []
    for made in db.execute('SELECT * FROM project_rails WHERE line_id = ? ORDER BY id', (line_id,)).fetchall():
        if not release_rail(db, dict(made)):
            kept.append(made['id'])
    if rail and rail['id'] not in kept:
        rail = None
    inputs = [
        {key: row[key] for key in ('input_key', 'rail_id', 'current_a', 'sleep_current_a', 'active_percent')}
        for row in db.execute('SELECT * FROM project_inputs WHERE line_id = ?', (line_id,))
    ]
    # The rails that the user deleted, so that Undo does not make them again.
    opted_out = [
        row['output_key']
        for row in db.execute('SELECT output_key FROM project_rails_off WHERE line_id = ?', (line_id,))
    ]
    if db.execute('SELECT 1 FROM project_loads WHERE line_id = ? AND no_rail = 1', (line_id,)).fetchone():
        opted_out.append('')
    opted_in = [
        row['output_key'] for row in db.execute('SELECT output_key FROM project_rails_on WHERE line_id = ?', (line_id,))
    ]
    skipped = [key for owner, key in load_skipped(project_id) if owner == line_id]
    covers = [
        {'line_id': None if owner == line_id else owner, 'key': key, 'covered_by': None if by == line_id else by}
        for (owner, key), by in load_covered(project_id).items()
        if line_id in (owner, by)
    ]
    blocks = list_places(db, line_id)
    connections = save_of_line(db, line_id)
    pins = saved_rows(line_id)
    db.execute('DELETE FROM project_parts WHERE id = ?', (line_id,))
    touch(db, project_id)
    db.commit()
    # What it draws and the rails it made are sent along, so that Undo can bring that back too.
    return {
        'message': f'{line["component_id"] or line["part_number"]} was removed from the project.',
        'load': load,
        'made_rail': rail and rail['id'],
        'restore': {
            'made_rails': kept,
            'inputs': inputs,
            'params': line_params(line),
            'opted_out': opted_out,
            'opted_in': opted_in,
            'skipped': skipped,
            'covers': covers,
            'blocks': blocks,
            'connections': connections,
            'pins': pins,
        },
    }


@bp.get('/<int:project_id>/values')
def show_values(project_id):
    """Return what a project gives when another one uses it as a power source."""
    require_project(project_id)
    values = load_project_values(project_id)
    kind, _columns, missing = describe_supply(values)
    suggested = {} if values else suggest_project_values(project_id)
    return {
        'kind': kind or next((KIND_OF[name] for name in suggested), ''),
        'kinds': [
            {**row, 'fields': [field for field in row['fields'] if field['name'] in SUPPLY_FIELDS[row['key']]]}
            for row in describe_kinds()
            if row['key'] in SUPPLY_FIELDS
        ],
        'values': [
            {
                'name': name,
                'label': FIELDS[name].label,
                'text': value_text(name, value),
                'input': value_input(name, value),
            }
            for name, value in values.items()
        ],
        'suggested': {
            name: value if FIELDS[name].choices else value_text(name, value) for name, value in suggested.items()
        },
        'missing': [FIELDS[name].label for name in missing],
        'used_in': list_users_of(project_id),
    }


@bp.put('/<int:project_id>/values')
def save_values(project_id):
    require_project(project_id)
    form = body()
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        save_project_values(db, project_id, text_field(form, 'kind'), read_form(form.get('values')))
    except DataError as error:
        db.rollback()
        raise ApiError(*error.messages) from None
    touch(db, project_id)
    db.commit()
    return {'message': 'What the project gives was saved.'}


@bp.post('/<int:project_id>/refill')
def refill_project(project_id):
    return refill_for(project_id, body())


def refill_for(project_id, form):
    """Put on the refill list what is missing for a number of units."""
    require_project(project_id)
    count = refill_missing(list_lines(project_id, read_units(form.get('units'))))
    get_db().commit()
    if not count:
        return {'message': 'Nothing is missing that is not on order already.', 'count': 0}
    return {'message': f'The refill list now has {count_parts(count)} for this project.', 'count': count}


@bp.post('/<int:project_id>/builds')
def build_project(project_id):
    return take_parts(project_id, body()), 201


def take_parts(project_id, form):
    """Take the parts of a build from the stock. The numbers can differ from what the project needs."""
    project = require_project(project_id)
    units, note = read_units(form.get('units')), read_note(form)
    listed = {line['component']['id'] for line in all_parts(list_lines(project_id, 1)) if line['component']}
    taken = {}
    parts = form.get('parts')
    for row in map(read_form, parts if isinstance(parts, list) else []):
        component_id, quantity = text_field(row, 'component_id'), whole_number(row.get('quantity'))
        if not component_id or component_id not in listed:
            raise ApiError('The parts list was changed in the meantime. Load the page again.', status=409)
        if quantity is None or quantity < 0:
            raise ApiError(f'Enter how many of {component_id} you take, or 0.')
        if quantity:
            taken[component_id] = taken.get(component_id, 0) + quantity
    if not taken:
        raise ApiError('Take at least one part.')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        build_id = build(db, project, units, note, taken)
    except StockError as error:
        db.rollback()
        raise ApiError(str(error), status=409) from None
    touch(db, project_id)
    db.commit()
    what = 'unit was' if units == 1 else 'units were'
    return {'message': f'{units:,} {what} built. {count_parts(len(taken))} left the stock.', 'id': build_id}


@bp.post('/<int:project_id>/builds/<int:build_id>/undo')
def undo_project_build(project_id, build_id):
    require_project(project_id)
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        if not db.execute(
            'SELECT 1 FROM project_builds WHERE id = ? AND project_id = ? AND is_undone = 0', (build_id, project_id)
        ).fetchone():
            raise ApiError('That build can no longer be undone.', status=409)
        gone = undo_build(db, build_id)
    except StockError as error:
        db.rollback()
        raise ApiError(f'The build was not undone. {error}', status=409) from None
    except ApiError:
        db.rollback()
        raise
    touch(db, project_id)
    db.commit()
    message = 'The build was undone, and its parts are back in stock.'
    if gone:
        message = f'The build was undone. No longer in the inventory, so not put back: {", ".join(gone)}.'
    return {'message': message, 'is_problem': bool(gone)}


@bp.post('/<int:project_id>/files')
def add_files(project_id):
    """Add photos and other files."""
    request.max_content_length = MAX_UPLOAD
    require_project(project_id)
    uploads = [
        (upload.filename.replace('\\', '/').rsplit('/', 1)[-1], upload.read())
        for upload in request.files.getlist('files')
        if upload.filename
    ]
    if not uploads:
        raise ApiError('Choose at least one file.')
    if not all(content for _name, content in uploads):
        raise ApiError('An empty file cannot be added.')
    db = get_db()
    db.executemany(
        'INSERT INTO project_files (project_id, filename, photo_type, size, content) VALUES (?, ?, ?, ?, ?)',
        [(project_id, name[:200], photo_type(content), len(content), content) for name, content in uploads],
    )
    touch(db, project_id)
    db.commit()
    return {'message': f'Added {len(uploads)} file{"" if len(uploads) == 1 else "s"}.'}, 201


@bp.get('/<int:project_id>/files/<int:file_id>')
def send_project_file(project_id, file_id):
    """Send a file. Only pictures and PDFs open in the browser, because others could run as part of the app."""
    require_project(project_id)
    row = (
        get_db()
        .execute('SELECT * FROM project_files WHERE id = ? AND project_id = ?', (file_id, project_id))
        .fetchone()
    )
    if row is None:
        raise ApiError('That file is no longer in the project.', status=404)
    kind = row['photo_type'] or ('application/pdf' if is_pdf(row['content']) else '')
    return send_file(
        io.BytesIO(row['content']),
        mimetype=kind or 'application/octet-stream',
        download_name=row['filename'],
        as_attachment=not kind,
    )


@bp.delete('/<int:project_id>/files/<int:file_id>')
def delete_project_file(project_id, file_id):
    require_project(project_id)
    db = get_db()
    deleted = db.execute('DELETE FROM project_files WHERE id = ? AND project_id = ?', (file_id, project_id)).rowcount
    if deleted:
        touch(db, project_id)
    db.commit()
    if not deleted:
        raise ApiError('That file is no longer in the project.', status=404)
    return {'message': 'The file was deleted.'}
