"""The power profiles of parts and projects, the parameters projects set for their parts, and what parts need around
them in a project."""

from flask import Blueprint, request

from ..database import get_db
from ..forms import whole_number
from ..part_data import (
    MAX_COMPANIONS,
    DataError,
    add_companion,
    check_type,
    companion_form,
    companion_text,
    guess_regulator,
    load_companions,
    load_values,
    read_companion,
)
from ..part_profiles import (
    mark_profile_checked,
    part_profile,
    project_profile,
    save_line_params,
    save_part_profile,
    save_project_profile,
)
from ..parts import get_component
from ..power_sources import load_project_values, sync_projects_with, sync_rails
from ..profile_templates import TEMPLATES
from ..profiles import (
    FIELD_LABELS,
    FIELD_UNITS,
    OUTPUT_KINDS,
    PARAM_KINDS,
    UNITS,
    ProfileError,
    derive_profile,
    describe_profile,
    evaluate,
    read_profile,
    read_quantity,
    show_quantity,
)
from ..project_companions import (
    add_project_companion,
    change_project_companion,
    load_project_companions,
    needed_companions,
    set_covered,
    set_skipped,
)
from ..project_power import list_lines, profile_of
from ..projects import touch
from .common import ApiError, body, is_yes, read_form, text_field
from .part_data import GONE
from .parts import describe_part, require_part
from .projects import read_units, require_line, require_project

bp = Blueprint('profiles', __name__, url_prefix='/api')


def describe(found, derived):
    return {
        'profile': found['profile'],
        'is_own': found['is_own'],
        'agent': found['agent'],
        'is_checked': found['is_checked'],
        'summary': describe_profile(found['profile']),
        # What it would be without its own, from the datasheet values.
        'derived': derived,
    }


@bp.get('/profiles/help')
def show_help():
    """Return what the editor needs to know: the units, kinds and templates."""
    return {
        'templates': [
            {key: template[key] for key in ('key', 'label', 'text', 'profile', 'companions')} for template in TEMPLATES
        ],
        'units': list(UNITS),
        'param_kinds': list(PARAM_KINDS),
        'output_kinds': [{'value': key, 'label': label} for key, label in OUTPUT_KINDS.items()],
        'fields': {name: {'label': FIELD_LABELS[name], 'unit': FIELD_UNITS[name][0]} for name in FIELD_LABELS},
    }


@bp.get('/part/profile')
def show_part_profile():
    component = require_part()
    values = load_values(component['id'])
    found = part_profile(component, values)
    texts = {name: row['value'] for name, row in values.items()}
    return describe(found, derive_profile(texts, guess_regulator(component)))


def read_body_profile(form):
    try:
        return read_profile(form.get('profile'))
    except ProfileError as error:
        raise ApiError(*error.messages) from None


def read_new_companions(form):
    rows = form.get('add_companions') or []
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ApiError('add_companions must be a list.')
    found = []
    for row in rows:
        try:
            found.append(read_companion(read_form(row)))
        except DataError as error:
            raise ApiError(*error.messages) from None
    return found


@bp.put('/part/profile')
def save_profile():
    component, form = require_part(), body()
    profile = read_body_profile(form)
    companions = read_new_companions(form)
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        check_type(component)
        if len(load_companions(component['id'])) + len(companions) > MAX_COMPANIONS:
            raise DataError(f'A part can have at most {MAX_COMPANIONS} companions.')
        save_part_profile(db, component['id'], profile)
        for companion in companions:
            add_companion(db, component['id'], companion)
        sync_projects_with(db, component['id'])
    except DataError as error:
        db.rollback()
        raise ApiError(*error.messages) from None
    db.commit()
    return {'message': f'The profile of {component["id"]} was saved.'}


@bp.delete('/part/profile')
def forget_profile():
    component = require_part()
    db = get_db()
    save_part_profile(db, component['id'], None)
    sync_projects_with(db, component['id'])
    db.commit()
    return {'message': f'{component["id"]} follows its datasheet values again.'}


@bp.post('/part/profile/checked')
def confirm_profile():
    component = require_part()
    db = get_db()
    mark_profile_checked(db, component['id'])
    db.commit()
    return {'message': f'You checked the profile of {component["id"]}.'}


@bp.get('/projects/<int:project_id>/profile')
def show_project_profile(project_id):
    require_project(project_id)
    found = project_profile(project_id)
    return describe(found, derive_profile(load_project_values(project_id)))


@bp.put('/projects/<int:project_id>/profile')
def save_own_project_profile(project_id):
    require_project(project_id)
    form = body()
    profile = read_body_profile(form)
    companions = read_new_companions(form)
    if len(load_project_companions(project_id)) + len(companions) > MAX_COMPANIONS:
        raise ApiError(f'A project can have at most {MAX_COMPANIONS} companions.')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    save_project_profile(db, project_id, profile)
    for companion in companions:
        add_project_companion(db, project_id, companion)
    sync_projects_with(db, module_id=project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The profile of the project was saved.'}


@bp.delete('/projects/<int:project_id>/profile')
def forget_project_profile(project_id):
    require_project(project_id)
    db = get_db()
    save_project_profile(db, project_id, None)
    sync_projects_with(db, module_id=project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The project follows what it gives again.'}


@bp.post('/profiles/try')
def try_profile():
    """Work out a profile without saving it, for voltages on its inputs and currents on its outputs that are typed."""
    form = body()
    profile = read_body_profile(form)
    place = read_place(profile, form)
    if text_field(form, 'part_id'):
        component = get_component(text_field(form, 'part_id'))
        if component:
            place['values'] = part_profile(component)['values']
            place['part'] = {'id': component['id'], 'description': component['description']}
    result = evaluate(profile, place)
    return {
        'inputs': {
            key: {name: show(name, value) for name, value in found.items()} for key, found in result['inputs'].items()
        },
        'outputs': {
            key: {name: show(name, value) if name in FIELD_UNITS else value for name, value in found.items()}
            for key, found in result['outputs'].items()
        },
        'companions': [
            {**row, **{name: row[name] for name in ('value', 'highest', 'rating')}} for row in result['companions']
        ],
        'warnings': result['warnings'],
        'problems': result['problems'],
    }


def show(name, value):
    unit = FIELD_UNITS[name][0]
    if value is None:
        return None
    return show_quantity(value, unit) if unit != '' else f'{value:.6g}'


def read_place(profile, form):
    """Return the voltages and currents typed to try a profile, as a place in a project."""
    params = form.get('params') if isinstance(form.get('params'), dict) else {}
    voltages = form.get('inputs') if isinstance(form.get('inputs'), dict) else {}
    currents = form.get('outputs') if isinstance(form.get('outputs'), dict) else {}
    inputs = {}
    for row in profile['inputs']:
        voltage = read_quantity(str(voltages.get(row['key']) or ''), 'V')
        inputs[row['key']] = {'voltage': voltage, 'rail': 'the rail you typed' if voltage is not None else None}
    outputs = {}
    for row in profile['outputs']:
        current = read_quantity(str(currents.get(row['key']) or ''), 'A') or 0.0
        outputs[row['key']] = {'current': current, 'average': current, 'voltage': None, 'rail': None}
    return {
        'params': {key: str(value) for key, value in params.items() if isinstance(key, str)},
        'inputs': inputs,
        'outputs': outputs,
        'values': {},
        'pieces': 1,
        'part': {},
    }


@bp.put('/projects/<int:project_id>/power/params/<int:line_id>')
def set_params(project_id, line_id):
    """Set what this project chooses for the parameters of one of its parts."""
    require_project(project_id)
    require_line(project_id, line_id)
    line = next(line for line in list_lines(project_id) if line['id'] == line_id)
    profile = profile_of(line)['profile']
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        save_line_params(db, line_id, profile, body().get('params'))
    except ProfileError as error:
        db.rollback()
        raise ApiError(*error.messages) from None
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The parameters were saved.'}


@bp.get('/projects/<int:project_id>/companions')
def show_needed_companions(project_id):
    """Return what the parts of a project need around them here, with what in stock suits each."""
    require_project(project_id)
    groups = needed_companions(project_id, read_units(request.args.get('units', '1')), request.args.get('size', ''))
    return {
        'parts': [
            {
                **group,
                'companions': [
                    {**row, 'choices': [describe_part(part) for part in row['choices']]} for row in group['companions']
                ],
            }
            for group in groups
        ]
    }


@bp.put('/projects/<int:project_id>/companions/skipped')
def skip_companion(project_id):
    form = body()
    return skip(project_id, whole_number(form.get('line_id')), text_field(form, 'key'), is_yes(form.get('is_skipped')))


def require_companion(project_id, line_id, key):
    require_project(project_id)
    groups = needed_companions(project_id)
    known = {(group['line_id'], row['key']) for group in groups for row in group['companions']}
    if (line_id, key) not in known:
        raise ApiError('That companion is no longer in the project.', status=404)


@bp.put('/projects/<int:project_id>/companions/covered')
def cover_companion(project_id):
    form = body()
    covered_by = whole_number(form.get('covered_by')) if text_field(form, 'covered_by') else None
    return cover(project_id, whole_number(form.get('line_id')), text_field(form, 'key'), covered_by)


def cover(project_id, line_id, key, covered_by):
    """Remember which line of a project is a companion of one of its parts, or with None, forget that."""
    require_companion(project_id, line_id, key)
    if covered_by is not None:
        line = require_line(project_id, covered_by)
        if covered_by == line_id or line['module_id']:
            raise ApiError('Choose another part of this project.')
    db = get_db()
    set_covered(db, line_id, key, covered_by)
    if covered_by is not None:
        set_skipped(db, line_id, key, False)
    touch(db, project_id)
    db.commit()
    return {'message': 'The app looks for it again.' if covered_by is None else 'That part is the companion now.'}


def skip(project_id, line_id, key, is_skipped):
    """Remember that a project does without a companion of one of its parts, or wants it again."""
    require_companion(project_id, line_id, key)
    db = get_db()
    set_skipped(db, line_id, key, is_skipped)
    touch(db, project_id)
    db.commit()
    return {'message': 'The project does without it.' if is_skipped else 'The project needs it again.'}


def read_companion_body():
    try:
        return read_companion({name: text_field(form, name) for form in (body(),) for name in form})
    except DataError as error:
        raise ApiError(*error.messages) from None


@bp.get('/projects/<int:project_id>/own-companions')
def show_own_companions(project_id):
    """Return what a project needs around it when another project uses it."""
    require_project(project_id)
    return {
        'companions': [
            {
                'id': row['id'],
                'type': row['type'],
                'text': companion_text(row),
                'purpose': row['purpose'],
                'note': row['note'],
                'quantity': row['quantity'],
                'form': companion_form(row),
            }
            for row in load_project_companions(project_id)
        ]
    }


@bp.post('/projects/<int:project_id>/own-companions')
def create_own_companion(project_id):
    require_project(project_id)
    companion = read_companion_body()
    if len(load_project_companions(project_id)) >= MAX_COMPANIONS:
        raise ApiError(f'A project can have at most {MAX_COMPANIONS} companions.')
    db = get_db()
    companion_id = add_project_companion(db, project_id, companion)
    touch(db, project_id)
    db.commit()
    return {'message': 'The companion part was added.', 'id': companion_id}, 201


@bp.put('/projects/<int:project_id>/own-companions/<int:companion_id>')
def edit_own_companion(project_id, companion_id):
    require_project(project_id)
    companion = read_companion_body()
    db = get_db()
    changed = change_project_companion(db, project_id, companion_id, companion)
    touch(db, project_id)
    db.commit()
    if not changed:
        raise ApiError(GONE, status=404)
    return {'message': 'The companion part was changed.'}


@bp.delete('/projects/<int:project_id>/own-companions/<int:companion_id>')
def remove_own_companion(project_id, companion_id):
    require_project(project_id)
    db = get_db()
    removed = db.execute(
        'DELETE FROM project_companions WHERE id = ? AND project_id = ?', (companion_id, project_id)
    ).rowcount
    touch(db, project_id)
    db.commit()
    if not removed:
        raise ApiError(GONE, status=404)
    return {'message': 'The companion part was removed.'}
