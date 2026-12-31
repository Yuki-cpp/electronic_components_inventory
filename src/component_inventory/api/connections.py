"""Which chips of a project talk to each other, what is wrong with that, and putting it right."""

from flask import Blueprint

from ..connections import (
    BUS_ROLES,
    KINDS,
    MAX_CHIPS,
    MAX_CONNECTIONS,
    RISE_TIMES,
    ROLES,
    USUAL_SPEED,
    look_at_project,
    put_part,
)
from ..database import get_db
from ..forms import ABOVE_ZERO, whole_number
from ..i2c import read_address
from ..parts import get_component
from ..projects import add_line, touch
from .common import ApiError, body, read_form, text_field
from .power import read_number
from .projects import require_line, require_project

bp = Blueprint('connections', __name__, url_prefix='/api/projects/<int:project_id>/connections')

GONE = 'That connection is no longer in the project.'
CHANGED = 'The connections were changed in the meantime. Load the page again.'
MAX_NAME = 60
MAX_VOLTAGE = 60
MAX_CHANNEL = 7


@bp.get('')
def show_connections(project_id):
    project = require_project(project_id)
    return {
        'name': project['name'],
        **look_at_project(project_id),
        'kinds': [
            {
                'value': kind,
                'label': label,
                'roles': [{'value': key, 'label': text} for key, text in ROLES[kind].items()],
            }
            for kind, label in KINDS.items()
        ],
        'speeds': list(RISE_TIMES),
    }


def require_connection(project_id, connection_id):
    row = (
        get_db()
        .execute('SELECT * FROM project_connections WHERE id = ? AND project_id = ?', (connection_id, project_id))
        .fetchone()
    )
    if row is None:
        raise ApiError(GONE, status=404)
    return row


def read_details(form):
    """Return the name, kind and speed of a connection."""
    kind = text_field(form, 'kind')
    if kind not in KINDS:
        raise ApiError(f'The kind is one of {", ".join(KINDS)}.')
    name = text_field(form, 'name') or KINDS[kind]
    if len(name) > MAX_NAME:
        raise ApiError(f'The name can have at most {MAX_NAME} characters.')
    speed = text_field(form, 'speed_khz')
    if kind != 'i2c':
        return {'name': name, 'kind': kind, 'speed_khz': None}
    if speed and whole_number(speed) not in RISE_TIMES:
        raise ApiError(f'The speed is one of {", ".join(map(str, RISE_TIMES))} kHz.')
    return {'name': name, 'kind': kind, 'speed_khz': whole_number(speed) if speed else USUAL_SPEED}


def read_part(project_id, connection, form, old=None):
    """Return the columns of a chip on a connection. What the form leaves out stays, or is as usual for a new one."""
    line_id, piece = whole_number(form.get('line_id')), whole_number(form.get('piece') or '1')
    line = require_line(project_id, line_id or 0)
    if piece is None or not 1 <= piece <= line['quantity']:
        raise ApiError(f'The project has only {line["quantity"]} of {line["part_number"]}.')
    roles = ROLES[connection['kind']]
    row = dict(old) if old else {'role': next(iter(roles)), 'address': '', 'voltage_v': None, 'input_key': ''}
    row |= {'line_id': line['id'], 'piece': piece}
    if 'role' in form:
        row['role'] = text_field(form, 'role')
        if row['role'] not in roles:
            raise ApiError(f'The role is one of {", ".join(roles)}.')
    if 'address' in form:
        text = text_field(form, 'address')
        try:
            row['address'] = read_address(text) if text else ''
        except ValueError as error:
            raise ApiError(str(error)) from None
    if 'voltage_v' in form:
        errors = []
        text = text_field(form, 'voltage_v').removesuffix('V').removesuffix('v').strip()
        row['voltage_v'] = read_number(
            {'voltage_v': text}, 'voltage_v', 'Voltage of the signals', MAX_VOLTAGE, errors, **ABOVE_ZERO
        )
        if errors:
            raise ApiError(*errors)
    if 'input_key' in form:
        row['input_key'] = text_field(form, 'input_key')[:40]
    if 'through_id' in form:
        through = text_field(form, 'through_id')
        row['through_id'] = require_line(project_id, whole_number(through) or 0)['id'] if through else None
        if row['through_id'] == line['id']:
            raise ApiError('A part cannot be behind itself.')
        if row['through_id'] is None:
            row['channel'] = 0
    if 'channel' in form:
        row['channel'] = read_channel(form)
    return {key: value for key, value in row.items() if key != 'connection_id'}


def read_channel(form):
    channel = whole_number(form.get('channel') or '0')
    if channel is None or not 0 <= channel <= MAX_CHANNEL:
        raise ApiError(f'The channel is a number from 0 to {MAX_CHANNEL}.')
    return channel


@bp.post('')
def add_connection(project_id):
    return new_connection(project_id, body()), 201


def new_connection(project_id, form):
    """Add a connection, with the chips on it if the form has any."""
    require_project(project_id)
    values = read_details(form)
    rows = form.get('parts')
    rows = [read_form(row) for row in rows] if isinstance(rows, list) else []
    if len(rows) > MAX_CHIPS:
        raise ApiError(f'A connection can have at most {MAX_CHIPS} chips.')
    parts = [read_part(project_id, values, row) for row in rows]
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    count = db.execute('SELECT COUNT(*) FROM project_connections WHERE project_id = ?', (project_id,)).fetchone()[0]
    if count >= MAX_CONNECTIONS:
        db.rollback()
        raise ApiError(f'A project can have at most {MAX_CONNECTIONS} connections.')
    connection_id = db.execute(
        'INSERT INTO project_connections (project_id, name, kind, speed_khz) VALUES (?, ?, ?, ?)',
        (project_id, *values.values()),
    ).lastrowid
    for part in parts:
        put_part(db, connection_id, part)
    touch(db, project_id)
    db.commit()
    return {'id': connection_id, 'message': f'{values["name"]} was added.'}


@bp.patch('/<int:connection_id>')
def edit_connection(project_id, connection_id):
    return change_connection(project_id, connection_id, body())


def change_connection(project_id, connection_id, form):
    """Change the name, kind or speed of a connection. What the form leaves out stays."""
    require_project(project_id)
    old = require_connection(project_id, connection_id)
    given = {key: form[key] for key in ('name', 'kind', 'speed_khz') if key in form}
    values = read_details({'name': old['name'], 'kind': old['kind'], 'speed_khz': str(old['speed_khz'] or '')} | given)
    db = get_db()
    db.execute(
        'UPDATE project_connections SET name = ?, kind = ?, speed_khz = ? WHERE id = ?',
        (*values.values(), connection_id),
    )
    if ROLES[values['kind']] is not ROLES[old['kind']]:
        # The roles of a bus mean nothing for single signals, and the other way around.
        first = 'device' if ROLES[values['kind']] is BUS_ROLES else 'both'
        db.execute('UPDATE connection_parts SET role = ? WHERE connection_id = ?', (first, connection_id))
    touch(db, project_id)
    db.commit()
    return {'message': f'{values["name"]} was changed.'}


@bp.delete('/<int:connection_id>')
def delete_connection(project_id, connection_id):
    require_project(project_id)
    row = require_connection(project_id, connection_id)
    db = get_db()
    db.execute('DELETE FROM project_connections WHERE id = ?', (connection_id,))
    touch(db, project_id)
    db.commit()
    return {'message': f'{row["name"]} was deleted. Its parts stay in the project.'}


@bp.put('/<int:connection_id>/parts/<int:line_id>/<int:piece>')
def set_part(project_id, connection_id, line_id, piece):
    return save_part(project_id, connection_id, {**body(), 'line_id': str(line_id), 'piece': str(piece)})


def save_part(project_id, connection_id, form):
    """Put a chip on a connection, or change how it is on it."""
    require_project(project_id)
    connection = require_connection(project_id, connection_id)
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        old = db.execute(
            'SELECT * FROM connection_parts WHERE connection_id = ? AND line_id = ? AND piece = ?',
            (connection_id, whole_number(form.get('line_id')), whole_number(form.get('piece') or '1')),
        ).fetchone()
        count = db.execute(
            'SELECT COUNT(*) FROM connection_parts WHERE connection_id = ?', (connection_id,)
        ).fetchone()[0]
        if old is None and count >= MAX_CHIPS:
            raise ApiError(f'A connection can have at most {MAX_CHIPS} chips.')
        part = read_part(project_id, connection, form, old)
    except ApiError:
        db.rollback()
        raise
    put_part(db, connection_id, part)
    touch(db, project_id)
    db.commit()
    return {'message': f'{connection["name"]} was changed.'}


@bp.delete('/<int:connection_id>/parts/<int:line_id>/<int:piece>')
def remove_part(project_id, connection_id, line_id, piece):
    require_project(project_id)
    connection = require_connection(project_id, connection_id)
    db = get_db()
    db.execute(
        'DELETE FROM connection_parts WHERE connection_id = ? AND line_id = ? AND piece = ?',
        (connection_id, line_id, piece),
    )
    touch(db, project_id)
    db.commit()
    return {'message': f'The chip is no longer on {connection["name"]}.'}


@bp.delete('/<int:connection_id>/pull-ups/<int:pullup_id>')
def remove_pullups(project_id, connection_id, pullup_id):
    require_project(project_id)
    require_connection(project_id, connection_id)
    db = get_db()
    db.execute('DELETE FROM connection_pullups WHERE id = ? AND connection_id = ?', (pullup_id, connection_id))
    touch(db, project_id)
    db.commit()
    return {'message': 'They no longer pull up this bus, but stay in the parts of the project.'}


@bp.post('/<int:connection_id>/fix')
def fix(project_id, connection_id):
    return apply_fix(project_id, connection_id, body())


def apply_fix(project_id, connection_id, form):
    """Do what a check suggests: use other addresses, or add a level shifter, a multiplexer or pull-up resistors.

    The form has the kind of the fix, and for those that add a part, component_id for one of the inventory, line_id for
    one that the project has already, or neither for one to buy. What to do is worked out again here, so that nothing
    is done that the checks do not ask for any more.
    """
    require_project(project_id)
    kind = text_field(form, 'kind')
    through, channel = whole_number(form.get('through_id')) if form.get('through_id') else None, read_channel(form)
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        require_connection(project_id, connection_id)
        found = next(row for row in look_at_project(project_id)['connections'] if row['id'] == connection_id)
        wanted = [row['fix'] for row in found['checks'] if row.get('fix') and row['fix']['kind'] == kind]
        if kind == 'pull-ups':
            wanted = [row for row in wanted if (row['through_id'], row['channel']) == (through, channel)]
        if not wanted:
            raise ApiError(CHANGED, status=409)
        message = do_fix(db, project_id, connection_id, wanted[0], form, found['name'])
    except ApiError:
        db.rollback()
        raise
    touch(db, project_id)
    db.commit()
    return {'message': message}


def do_fix(db, project_id, connection_id, wanted, form, name):
    kind = wanted['kind']
    if kind == 'addresses':
        for row in wanted['changes']:
            db.execute(
                'UPDATE connection_parts SET address = ? WHERE connection_id = ? AND line_id = ? AND piece = ?',
                (row['address'], connection_id, row['line_id'], row['piece']),
            )
        return f'{wanted["text"]}.'
    line_id, part_number = choose_line(db, project_id, wanted, form, name)
    if kind == 'pull-ups':
        db.execute(
            'INSERT INTO connection_pullups (connection_id, line_id, through_id, channel) VALUES (?, ?, ?, ?)',
            (connection_id, line_id, wanted['through_id'], wanted['channel']),
        )
        return f'{part_number} now pulls up {name}.'
    if any(row['line_id'] == line_id for row in wanted['parts']):
        raise ApiError('A part cannot be behind itself.')
    for number, row in enumerate(wanted['parts']):
        db.execute(
            'UPDATE connection_parts SET through_id = ?, channel = ? '
            'WHERE connection_id = ? AND line_id = ? AND piece = ?',
            (line_id, number if kind == 'multiplexer' else 0, connection_id, row['line_id'], row['piece']),
        )
    if kind == 'multiplexer':
        # It has an address of its own on the bus.
        db.execute(
            'INSERT OR IGNORE INTO connection_parts (connection_id, line_id, piece, role) VALUES (?, ?, 1, ?)',
            (connection_id, line_id, 'device'),
        )
    return f'{part_number} is now on {name}.'


def choose_line(db, project_id, wanted, form, name):
    """Return the line of the part that a fix uses, and its number. It is added to the project if it is not there."""
    if text_field(form, 'line_id'):
        line = require_line(project_id, whole_number(form['line_id']) or 0)
        return line['id'], line['part_number']
    note = f'{"Pull-ups" if wanted["kind"] == "pull-ups" else "For"} {name}'
    component_id = text_field(form, 'component_id')
    if component_id:
        choice = next((row for row in wanted['choices'] if row['component_id'] == component_id), None)
        component = get_component(component_id)
        if choice is None or component is None:
            raise ApiError(CHANGED, status=409)
        return add_line(db, project_id, component, '', '', note, choice['quantity']), component_id
    to_buy = wanted['to_buy']
    quantity = 2 if wanted['kind'] == 'pull-ups' else 1
    line_id = add_line(db, project_id, None, to_buy['part_number'], to_buy['description'], note, quantity)
    return line_id, to_buy['part_number']
