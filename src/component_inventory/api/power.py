"""The power budget of a project: its supply rails, and what each part draws from them."""

import re
from decimal import Decimal

from flask import Blueprint, request

from ..database import get_db
from ..forms import ABOVE_ZERO, decimal_input, whole_number
from ..power import LOAD_COLUMNS, feeding_order, get_load, known_currents, list_loads, list_rails
from ..power_flow import MODES, power_flow
from ..power_sources import (
    FOLLOWING,
    MAX_RAILS,
    find_made_rail,
    list_warnings,
    module_currents,
    release_rail,
    set_opted_out,
    sync_rails,
)
from ..profiles import OUTPUT_KINDS, PASSTHROUGH
from ..project_power import (
    MAX_RAIL_NAME,
    connection_key,
    describe_line,
    describe_supplies,
    evaluate_project,
    find_output,
    fitting_rails,
    input_keys,
    list_lines,
    load_connections,
    output_columns,
    outputs_from,
    profile_of,
    stored_key,
    unused_outputs,
)
from ..project_split import SplitError, join_lines, split_line
from ..projects import touch
from ..units import decimal_text
from .common import ApiError, body, is_yes, text_field
from .projects import require_line, require_project

bp = Blueprint('power', __name__, url_prefix='/api/projects/<int:project_id>/power')

MAX_VOLTAGE = 1000
MAX_CURRENT = 1000
MAX_BATTERY = 10_000_000
# The columns of a rail that only matter to the app itself, or to the block diagram.
HIDDEN = ('typed', 'diagram_x', 'diagram_y')
NO_RAIL = 'That rail is no longer in the project.'
# A number without a unit is in milliamperes, as in most datasheets of small parts.
CURRENT = re.compile(r'(\d+\.?\d*|\.\d+)\s*(?:([munµμ]?)A|([munµμ]))?')
PREFIXES = {'': Decimal(1), 'm': Decimal('1e-3'), 'u': Decimal('1e-6'), 'n': Decimal('1e-9')}


@bp.get('')
def show_power(project_id):
    project = require_project(project_id)
    power = evaluate_project(project_id)
    rails, loads = power['rails'], list_loads(project_id)
    figures, hours = power['figures'], power['hours']
    known, supplies = known_currents(project_id), describe_supplies(power)
    connections = load_connections(project_id)
    made = {rail['line_id']: rail['id'] for rail in rails if rail['line_id'] and not rail['output_key']}
    warnings = list_warnings(rails, power)
    names = {load['line_id']: load['part_number'] for load in loads}
    unused = unused_outputs(project_id, power['lines'])
    lines = {line_id: describe_line(state, power, connections, unused) for line_id, state in power['lines'].items()}
    problems = []
    if power['circle']:
        problems.append('Some rails feed each other in a circle, so nothing can be added up.')
    elif not power['is_steady']:
        problems.append('Some formulas depend on each other and never settle, so these numbers are not right.')
    return {
        'name': project['name'],
        'rails': [
            {
                **{key: value for key, value in rail.items() if key not in HIDDEN},
                **as_floats(figures.get(rail['id'], EMPTY_FIGURES)),
                # The part that makes it.
                'made_by': names.get(rail['line_id']),
                'warnings': warnings[rail['id']],
            }
            for rail in rails
        ],
        'loads': [
            {
                **load,
                'known': find_known(load, known, supplies[load['line_id']]) if load['current_a'] is None else None,
                'supply': describe_supply(supplies[load['line_id']], made.get(load['line_id'])),
                **lines[load['line_id']],
            }
            for load in loads
        ],
        'battery_hours': None if hours is None else float(hours),
        'problems': problems,
        'checks': list_checks(power, lines, names),
    }


@bp.get('/flow')
def show_flow(project_id):
    """Where the power goes, from the sources through the rails to the parts and to heat."""
    require_project(project_id)
    mode = request.args.get('mode', 'active')
    if mode not in MODES:
        raise ApiError('The mode is active or average.')
    return power_flow(project_id, mode)


def list_checks(power, lines, names):
    """Return everything that needs attention in one list: what it is about, with its part or rail, and the text."""
    found = []
    warnings = list_warnings(power['rails'], power, of_its_part=False)
    for rail in power['rails']:
        texts = list(warnings[rail['id']])
        if power['figures'].get(rail['id'], EMPTY_FIGURES)['state'] == 'over':
            texts.append('The parts on it draw more than it can give.')
        found += [{'about': rail['name'], 'rail_id': rail['id'], 'line_id': None, 'text': text} for text in texts]
    for line_id, line in lines.items():
        texts = [*line['problems'], *line['warnings']]
        profile = power['lines'][line_id]['profile']
        for row in line['inputs']:
            is_used = Decimal(row['effective']['current_a'] or 0) > 0 or outputs_from(profile, row['key'])
            if row['rail_id'] is None and is_used:
                name = f'{row["label"]} is' if len(line['inputs']) > 1 else 'It is'
                texts.append(f'{name} on no rail yet, so what it draws does not count.')
        found += [{'about': names[line_id], 'rail_id': None, 'line_id': line_id, 'text': text} for text in texts]
    return found


# What a rail shows when the budget cannot be worked out.
EMPTY_FIGURES = {
    'current_a': 0,
    'average_a': 0,
    'power_w': 0,
    'limit_a': None,
    'limited_by': None,
    'percent': None,
    'heat_w': None,
    'taken_a': None,
    'state': 'no-limit',
    'battery_hours': None,
}


def find_known(load, known, supply):
    if load['module_id'] and not supply['kind']:
        return module_currents(load['module_id'])
    return known.get(load['component_id'])


def describe_supply(supply, rail_id):
    """Return what a part gives, or None for one that only draws. missing says what is needed to make its rail."""
    if not supply['kind'] and rail_id is None:
        return None
    return {
        # What the rail would be, unless the user typed something else for it.
        'rail': supply['columns'],
        'kind': supply['kind'],
        'rail_id': rail_id,
        'has_values': supply['has_values'],
        'missing': supply['missing'],
    }


def as_floats(figures):
    return {key: float(value) if isinstance(value, Decimal) else value for key, value in figures.items()}


def read_current(form, field, label, errors, above_zero=False):
    """Return a current in amperes as decimal text. "20", "20m" and "0.02 A" are the same."""
    text = text_field(form, field)
    if not text:
        return None
    match = CURRENT.fullmatch(text)
    if not match:
        errors.append(f'{label} must be a current, such as 20 mA, 5 µA or 1.5 A.')
        return None
    number, with_unit, prefix = match.groups()
    prefix = with_unit if with_unit is not None else prefix or 'm'
    value = Decimal(number) * PREFIXES[re.sub('[µμ]', 'u', prefix)]
    if value > MAX_CURRENT or (above_zero and not value):
        errors.append(f'{label} must be {"above zero and " if above_zero else ""}at most {MAX_CURRENT:,} A.')
        return None
    return decimal_text(value)


def read_number(form, field, label, limit, errors, required=False, **rules):
    text = decimal_input({field: text_field(form, field)}, field, label, errors, required=required, **rules)
    if text is not None and Decimal(text) > limit:
        errors.append(f'{label} can be at most {limit:,}.')
        return None
    return text


def read_rail(form, rails):
    """Return the columns of a rail. What does not apply to its kind is left out."""
    errors = []
    name, kind = text_field(form, 'name'), text_field(form, 'kind')
    if kind not in OUTPUT_KINDS:
        raise ApiError('Choose what kind of rail it is.')
    if not name:
        errors.append('Enter a name for the rail.')
    elif len(name) > MAX_RAIL_NAME:
        errors.append(f'The name has more than {MAX_RAIL_NAME} characters.')
    if kind == PASSTHROUGH and not text_field(form, 'voltage_v'):
        # Without a voltage of its own, it has that of the rail before it.
        feeder = next((rail for rail in rails if str(rail['id']) == text_field(form, 'fed_by')), None)
        form = {**form, 'voltage_v': feeder['voltage_v'] if feeder else ''}
    values = {
        'name': name,
        'kind': kind,
        'fed_by': None,
        'voltage_v': read_number(form, 'voltage_v', 'Voltage', MAX_VOLTAGE, errors, required=True, **ABOVE_ZERO),
        'max_current_a': read_current(form, 'max_current_a', 'The most it can give', errors, above_zero=True),
        'efficiency_percent': None,
        'own_current_a': None,
        'battery_mah': None,
        'usable_percent': None,
    }
    if kind == 'source':
        values['battery_mah'] = read_number(form, 'battery_mah', 'Battery capacity', MAX_BATTERY, errors, **ABOVE_ZERO)
        values['usable_percent'] = read_number(form, 'usable_percent', 'Usable capacity', 100, errors, **ABOVE_ZERO)
    else:
        feeding = {str(rail['id']): rail['id'] for rail in rails}
        values['fed_by'] = feeding.get(text_field(form, 'fed_by'))
        if values['fed_by'] is None:
            errors.append('Choose what feeds the rail.')
        values['own_current_a'] = read_current(form, 'own_current_a', 'What the regulator uses itself', errors)
        if kind == 'switching':
            values['efficiency_percent'] = read_number(
                form, 'efficiency_percent', 'Efficiency', 100, errors, required=True, **ABOVE_ZERO
            )
    if errors:
        raise ApiError(*errors)
    return values


def check_rails(rails, changed):
    """Refuse a change of a rail that cannot work with those before and after it.

    What the parts give is not refused, but shown as a warning, so another rail can be wrong already.
    """
    by_id = {rail['id']: rail for rail in rails}
    try:
        feeding_order(rails)
    except ValueError as error:
        raise ApiError(str(error)) from None
    for rail in rails:
        feeder = by_id.get(rail['fed_by'])
        changes = changed if isinstance(changed, set) else {changed}
        if feeder is None or not changes & {rail['id'], feeder['id']}:
            continue
        if rail['kind'] == 'linear' and Decimal(rail['voltage_v']) > Decimal(feeder['voltage_v']):
            raise ApiError(
                f'{rail["name"]} has a linear regulator, which cannot make {rail["voltage_v"]} V '
                f'from the {feeder["voltage_v"]} V of {feeder["name"]}. Use a switching one.'
            )
        # A part that passes its input on follows the rail before it, as soon as the parts are worked out again.
        if (
            rail['kind'] == PASSTHROUGH
            and not rail.get('line_id')
            and Decimal(rail['voltage_v']) > Decimal(feeder['voltage_v'])
        ):
            raise ApiError(
                f'{rail["name"]} only passes on the {feeder["voltage_v"]} V of {feeder["name"]}, so it cannot have '
                f'{rail["voltage_v"]} V.'
            )


def find_rail(rails, rail_id):
    rail = next((rail for rail in rails if rail['id'] == rail_id), None)
    if rail is None:
        raise ApiError(NO_RAIL, status=404)
    return rail


@bp.post('/rails')
def add_rail(project_id):
    return new_rail(project_id, body()), 201


def new_rail(project_id, form):
    require_project(project_id)
    rails = list_rails(project_id)
    if len(rails) >= MAX_RAILS:
        raise ApiError(f'A project can have at most {MAX_RAILS} rails.')
    values = read_rail(form, rails)
    # It has no ID yet, and nothing can be fed by it.
    check_rails([*rails, {'id': 0, **values}], 0)
    values |= read_maker(project_id, form, values, None)
    db = get_db()
    rail_id = db.execute(
        f"""INSERT INTO project_rails (project_id, {', '.join(values)})
        VALUES (?, {', '.join('?' for _ in values)})""",
        (project_id, *values.values()),
    ).lastrowid
    connect_maker(db, project_id, values)
    touch(db, project_id)
    db.commit()
    return {'id': rail_id, 'message': f'{values["name"]} was added.'}


@bp.put('/rails/<int:rail_id>')
def change_rail(project_id, rail_id):
    return replace_rail(project_id, rail_id, body())


def replace_rail(project_id, rail_id, form):
    require_project(project_id)
    rails = list_rails(project_id)
    rail = find_rail(rails, rail_id)
    values = read_rail(form, rails)
    followers = following_rails(rails, rail, values['voltage_v'])
    # The rails after those that follow must still work with the new voltage, as the regulator after a load switch.
    after = following_rails(rails, rail, values['voltage_v'], with_parts=True)
    # With the names they have now, which are the names that the user knows.
    check_rails(
        [
            {**other, **values}
            if other is rail
            else {**other, 'voltage_v': after[other['id']]['voltage_v']}
            if other['id'] in after
            else other
            for other in rails
        ],
        {rail_id, *after},
    )
    # Without line_id, the part that makes it stays the same.
    values |= read_maker(project_id, {'line_id': str(rail['line_id'] or ''), **form}, values, rail)
    # A rail that another part makes now is its first output.
    values['output_key'] = rail['output_key'] if rail['line_id'] == values['line_id'] else ''
    db = get_db()
    db.execute(
        f'UPDATE project_rails SET {", ".join(f"{column} = ?" for column in values)} WHERE id = ?',
        (*values.values(), rail_id),
    )
    for follower_id, columns in followers.items():
        db.execute(
            f'UPDATE project_rails SET {", ".join(f"{column} = ?" for column in columns)} WHERE id = ?',
            (*columns.values(), follower_id),
        )
    if rail['line_id'] and rail['line_id'] != values['line_id']:
        set_opted_out(db, rail['line_id'], True, rail['output_key'])
    connect_maker(db, project_id, values, rail['output_key'] if rail['line_id'] == values['line_id'] else '')
    # Rails that parts make after this one follow it.
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': f'{values["name"]} was changed.'}


def following_rails(rails, rail, voltage, with_parts=False):
    """Return the new voltage and name of the rails made by hand that only pass on the voltage of this one, and of
    those after them. One whose voltage is not that of the rail before it was typed, and stays as it is.

    with_parts adds those that parts make, which always follow once the parts are worked out again.
    """
    found, changed = {}, [(rail, voltage)]
    while changed:
        feeder, new_voltage = changed.pop()
        for other in rails:
            if (
                other['fed_by'] != feeder['id']
                or other['kind'] != PASSTHROUGH
                or other['id'] in found
                or Decimal(new_voltage) == Decimal(feeder['voltage_v'])
            ):
                continue
            if other['line_id'] and not with_parts:
                continue
            if not other['line_id'] and Decimal(other['voltage_v']) != Decimal(feeder['voltage_v']):
                continue
            columns = {'voltage_v': new_voltage}
            if other['name'] == f'{feeder["voltage_v"]} V':
                columns['name'] = f'{new_voltage} V'
            found[other['id']] = columns
            changed.append((other, new_voltage))
    return found


def read_maker(project_id, form, values, rail):
    """Return the part that makes a rail, and which columns the user typed other than the part has them."""
    text = text_field(form, 'line_id')
    if not text:
        return {'line_id': None, 'typed': ''}
    line_id = require_line(project_id, int(text) if text.isdecimal() else 0)['id']
    output_key = rail['output_key'] if rail and rail['line_id'] == line_id else ''
    other = find_made_rail(line_id, output_key)
    if other and (rail is None or other['id'] != rail['id']):
        raise ApiError(f'That part makes {other["name"]} already.')
    power = evaluate_project(project_id)
    state = power['lines'][line_id]
    index = find_output(state, output_key)
    columns = output_columns(state, index)[0] if index is not None else dict.fromkeys(FOLLOWING)
    is_source = index is not None and state['profile']['outputs'][index]['kind'] == 'source'
    if columns['kind'] and is_source != (values['kind'] == 'source'):
        raise ApiError(f'By its values, that part is a {"power source" if is_source else "regulator"}.')
    return {'line_id': line_id, 'typed': ' '.join(name for name in FOLLOWING if values[name] != columns[name])}


def connect_maker(db, project_id, values, output_key=''):
    """Put the input of the part that makes a rail on the rail that feeds it."""
    if not values['line_id']:
        return
    set_opted_out(db, values['line_id'], False, output_key)
    line = next(line for line in list_lines(project_id) if line['id'] == values['line_id'])
    profile = profile_of(line)['profile']
    index = next(
        (index for index, row in enumerate(profile['outputs']) if stored_key(index, row['key']) == output_key), None
    )
    first = profile['inputs'][0]['key'] if profile['inputs'] else ''
    source = (profile['outputs'][index]['from'] or first) if index is not None else first
    key = connection_key(profile, source) if source else ''
    if key:
        db.execute(
            'INSERT INTO project_inputs (line_id, input_key, rail_id) VALUES (?, ?, ?) '
            'ON CONFLICT (line_id, input_key) DO UPDATE SET rail_id = excluded.rail_id',
            (values['line_id'], key, values['fed_by']),
        )
    else:
        db.execute('UPDATE project_loads SET rail_id = ? WHERE line_id = ?', (values['fed_by'], values['line_id']))
    sync_rails(db, project_id)


@bp.delete('/rails/<int:rail_id>')
def delete_rail(project_id, rail_id):
    """Delete a rail that feeds no other. Its parts keep their currents, but are on no rail."""
    require_project(project_id)
    rails = list_rails(project_id)
    rail = find_rail(rails, rail_id)
    fed = [other['name'] for other in rails if other['fed_by'] == rail_id]
    if fed:
        raise ApiError(f'{rail["name"]} feeds {", ".join(fed)}. Delete that first, or feed it from another rail.')
    db = get_db()
    db.execute('DELETE FROM project_rails WHERE id = ?', (rail_id,))
    if rail['line_id']:
        # Otherwise its part would make it again.
        set_opted_out(db, rail['line_id'], True, rail['output_key'])
    touch(db, project_id)
    db.commit()
    return {'message': f'{rail["name"]} was deleted.'}


@bp.patch('/loads/<int:line_id>')
def change_load(project_id, line_id):
    return set_load(project_id, line_id, body())


@bp.patch('/inputs/<int:line_id>/<key>')
def change_input(project_id, line_id, key):
    return set_load(project_id, line_id, body(), key)


def set_load(project_id, line_id, form, input_key=None):
    """Set what one piece of a part draws on one of its inputs, and from which rail. Without an input, it is the first.
    What the form leaves out stays."""
    db = get_db()
    # Two changes at once must not both start from the same values, or the second one would undo the first.
    db.execute('BEGIN IMMEDIATE')
    write_load(db, project_id, line_id, form, input_key)
    touch(db, project_id)
    db.commit()
    return {'message': 'The power budget was changed.'}


def write_load(db, project_id, line_id, form, input_key=None):
    """Do the work of set_load, in a transaction of the caller."""
    require_project(project_id)
    require_line(project_id, line_id)
    rails = list_rails(project_id)
    line = next(line for line in list_lines(project_id) if line['id'] == line_id)
    profile = profile_of(line)['profile']
    keys = input_keys(profile)
    if input_key is not None and input_key not in keys:
        known = ', '.join(key for key in keys if key) or 'only one, without a name'
        raise ApiError(f'{line["component_id"] or line["part_number"]} has no input {input_key}. It has {known}.')
    key = '' if input_key is None else connection_key(profile, input_key)
    load = (get_load(line_id) if not key else get_input(line_id, key)) or dict.fromkeys(LOAD_COLUMNS)
    errors = []
    if 'rail_id' in form:
        rail_id = text_field(form, 'rail_id')
        load['rail_id'] = find_rail(rails, int(rail_id) if rail_id.isdecimal() else 0)['id'] if rail_id else None
    if 'current_a' in form:
        load['current_a'] = read_current(form, 'current_a', 'The current', errors)
        if load['current_a'] is None:
            load['sleep_current_a'] = None
        elif load['rail_id'] is None and len(rails) == 1:
            # There is only one it can be on.
            load['rail_id'] = rails[0]['id']
    if 'sleep_current_a' in form:
        load['sleep_current_a'] = read_current(form, 'sleep_current_a', 'The current asleep', errors)
    if 'active_percent' in form:
        load['active_percent'] = read_number(form, 'active_percent', 'Active time', 100, errors, minimum=Decimal(0))
    if not errors and Decimal(load['sleep_current_a'] or 0) > Decimal(load['current_a'] or 0):
        errors.append('The current asleep must not be higher than the current while active.')
    if errors:
        raise ApiError(*errors)
    check_feeding(rails, line, profile, input_key if input_key is not None else keys[0], load['rail_id'])
    save_input(db, line_id, key, load)
    if is_yes(form.get('makes_rail')):
        wanted = text_field(form, 'output_key')
        index = next((index for index, row in enumerate(profile['outputs']) if row['key'] == wanted), 0)
        set_opted_out(db, line_id, False, stored_key(index, wanted) if wanted else '')
    sync_rails(db, project_id)


@bp.post('/split/<int:line_id>')
def split_part(project_id, line_id):
    return split_pieces(project_id, line_id, body()), 201


def split_pieces(project_id, line_id, form):
    """Give some pieces of a part a line of their own, so that they can be on another rail than the others."""
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    require_project(project_id)
    line = require_line(project_id, line_id)
    pieces = whole_number(form.get('pieces'))
    if pieces is None:
        raise ApiError('Enter how many pieces to split off.')
    try:
        new_id = split_line(db, project_id, line, pieces)
    except SplitError as error:
        raise ApiError(str(error)) from None
    if 'rail_id' in form:
        write_load(db, project_id, new_id, {'rail_id': form['rail_id']}, text_field(form, 'input') or None)
    else:
        sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'id': new_id, 'message': f'{pieces:,} × {line["component_id"] or line["part_number"]} can differ now.'}


@bp.post('/join/<int:line_id>')
def join_part(project_id, line_id):
    return join_pieces(project_id, line_id, body())


def join_pieces(project_id, line_id, form):
    """Undo a split: put the pieces of another line with the same part on this one, with its rails and currents."""
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    require_project(project_id)
    line, other = require_line(project_id, line_id), require_line(project_id, whole_number(form.get('other')))
    try:
        join_lines(db, project_id, line, other)
    except SplitError as error:
        raise ApiError(str(error), status=409) from None
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': f'All {line["quantity"] + other["quantity"]:,} pieces have the same settings again.'}


@bp.put('/outputs/<int:line_id>')
def change_outputs(project_id, line_id):
    return choose_outputs(project_id, line_id, body())


def choose_outputs(project_id, line_id, form):
    """Choose which outputs of a part this project uses, as a list of their keys. Only these make a rail."""
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    require_project(project_id)
    require_line(project_id, line_id)
    line = next(line for line in list_lines(project_id) if line['id'] == line_id)
    outputs = profile_of(line)['profile']['outputs']
    wanted, known = form.get('outputs'), [row['key'] for row in outputs]
    if not isinstance(wanted, list) or not all(isinstance(key, str) for key in wanted):
        raise ApiError('outputs must be a list of the keys of its outputs.')
    if unknown := [key for key in wanted if key not in known]:
        raise ApiError(
            f'{line["component_id"] or line["part_number"]} has no output {", ".join(unknown)}. '
            f'It has {", ".join(known) or "none"}.'
        )
    for index, row in enumerate(outputs):
        key = stored_key(index, row['key'])
        rail = find_made_rail(line_id, key)
        if row['key'] not in wanted and rail and not release_rail(db, rail):
            raise ApiError(
                f'{rail["name"]} still supplies {", ".join(users_of(project_id, rail["id"]))}. '
                'Choose another rail there first.'
            )
        set_opted_out(db, line_id, row['key'] not in wanted, key)
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The outputs were changed.'}


def users_of(project_id, rail_id):
    """Return the names of the parts and rails that are on a rail."""
    names = {line['id']: line['component_id'] or line['part_number'] for line in list_lines(project_id)}
    on_it = [line for (line, _key), row in load_connections(project_id).items() if row['rail_id'] == rail_id]
    rails = [rail['name'] for rail in list_rails(project_id) if rail['fed_by'] == rail_id]
    return list(dict.fromkeys([names[line] for line in on_it] or rails))


def save_input(db, line_id, key, load):
    """Save the rail of an input and what was typed for it. The key is the one that connection_key gives."""
    if key:
        db.execute(
            f"""INSERT INTO project_inputs (line_id, input_key, {', '.join(LOAD_COLUMNS)})
            VALUES (?, ?, {', '.join('?' for _ in LOAD_COLUMNS)})
            ON CONFLICT (line_id, input_key) DO UPDATE SET
            {', '.join(f'{name} = excluded.{name}' for name in LOAD_COLUMNS)}""",
            (line_id, key, *(load[column] for column in LOAD_COLUMNS)),
        )
        db.execute(
            f'DELETE FROM project_inputs WHERE line_id = ? AND input_key = ? '
            f'AND {" AND ".join(f"{name} IS NULL" for name in LOAD_COLUMNS)}',
            (line_id, key),
        )
    else:
        db.execute(
            f"""INSERT INTO project_loads (line_id, {', '.join(LOAD_COLUMNS)})
            VALUES (?, {', '.join('?' for _ in LOAD_COLUMNS)})
            ON CONFLICT (line_id) DO UPDATE SET {', '.join(f'{name} = excluded.{name}' for name in LOAD_COLUMNS)}""",
            (line_id, *(load[column] for column in LOAD_COLUMNS)),
        )
    db.execute(
        f'DELETE FROM project_loads WHERE line_id = ? AND no_rail = 0 '
        f'AND {" AND ".join(f"{name} IS NULL" for name in LOAD_COLUMNS)}',
        (line_id,),
    )


@bp.post('/connect')
def connect_everything(project_id):
    return connect_inputs(project_id)


def connect_inputs(project_id):
    """Put every input that is on no rail yet on the one whose voltage suits it, where exactly one does.

    Regulators go first, one by one, because the rails they make can suit others, or leave them with a choice.
    """
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    require_project(project_id)
    connected = []
    # Each round connects at least one input, so there cannot be more rounds than inputs.
    inputs = sum(len(profile_of(line)['profile']['inputs']) for line in list_lines(project_id))
    for _round in range(inputs + 1):
        sync_rails(db, project_id)
        power = evaluate_project(project_id)
        connections = load_connections(project_id)
        makers, others = [], []
        for line_id, state in power['lines'].items():
            for row in state['profile']['inputs']:
                key = connection_key(state['profile'], row['key'])
                connection = connections.get((line_id, key)) or {}
                rails = fitting_rails(state, row['key'], power) if connection.get('rail_id') is None else []
                if len(rails) == 1:
                    group = makers if outputs_from(state['profile'], row['key']) else others
                    group.append((state['line'], row, key, connection, rails[0]))
        for line, row, key, connection, rail in makers[:1] or others:
            load = {**{column: connection.get(column) for column in LOAD_COLUMNS}, 'rail_id': rail['id']}
            save_input(db, line['id'], key, load)
            name = line['component_id'] or line['part_number']
            connected.append({'line_id': line['id'], 'part': name, 'input': row['label'], 'rail': rail['name']})
        if not makers:
            break
    else:
        db.rollback()
        raise RuntimeError('Connecting the inputs did not come to an end.')
    if not connected:
        db.rollback()
        return {
            'message': 'Nothing was connected. An input needs a voltage range that exactly one rail suits.',
            'connected': [],
        }
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    count = len(connected)
    return {'message': f'Connected {count} input{"" if count == 1 else "s"}.', 'connected': connected}


def get_input(line_id, key):
    row = (
        get_db().execute('SELECT * FROM project_inputs WHERE line_id = ? AND input_key = ?', (line_id, key)).fetchone()
    )
    return {column: row[column] for column in LOAD_COLUMNS} if row else None


def check_feeding(rails, line, profile, input_key, rail_id):
    """Refuse to put a part on a rail that its own outputs feed, since the rails would then feed each other."""
    if rail_id is None:
        return
    first = profile['inputs'][0]['key'] if profile['inputs'] else ''
    changed = {}
    for index, row in enumerate(profile['outputs']):
        if row['kind'] == 'source' or (row['from'] or first) != input_key:
            continue
        key = stored_key(index, row['key'])
        made = next((rail for rail in rails if rail['line_id'] == line['id'] and rail['output_key'] == key), None)
        if made and made['kind'] != 'source':
            changed[made['id']] = rail_id
    if not profile['outputs']:
        # Without values, a rail it made still moves with it.
        made = next((rail for rail in rails if rail['line_id'] == line['id'] and not rail['output_key']), None)
        if made and made['kind'] != 'source':
            changed[made['id']] = rail_id
    if not changed:
        return
    try:
        feeding_order([{**rail, 'fed_by': changed[rail['id']]} if rail['id'] in changed else rail for rail in rails])
    except ValueError as error:
        raise ApiError(str(error)) from None
