"""The power budget of a project: its supply rails, and what each part draws from them."""

import re
from decimal import Decimal

from flask import Blueprint

from ..database import get_db
from ..forms import ABOVE_ZERO, decimal_input
from ..power import LOAD_COLUMNS, feeding_order, get_load, known_currents, list_loads, list_rails, power_budget
from ..projects import touch
from ..units import decimal_text
from .common import ApiError, body, text_field
from .projects import require_line, require_project

bp = Blueprint('power', __name__, url_prefix='/api/projects/<int:project_id>/power')

KINDS = ('source', 'linear', 'switching')
MAX_RAILS = 30
MAX_NAME = 40
MAX_VOLTAGE = 1000
MAX_CURRENT = 1000
MAX_BATTERY = 10_000_000
NO_RAIL = 'That rail is no longer in the project.'
# A number without a unit is in milliamperes, as in most datasheets of small parts.
CURRENT = re.compile(r'(\d+\.?\d*|\.\d+)\s*(?:([munµμ]?)A|([munµμ]))?')
PREFIXES = {'': Decimal(1), 'm': Decimal('1e-3'), 'u': Decimal('1e-6'), 'n': Decimal('1e-9')}


@bp.get('')
def show_power(project_id):
    project = require_project(project_id)
    rails, loads = list_rails(project_id), list_loads(project_id)
    figures, hours = power_budget(rails, loads)
    known = known_currents(project_id)
    return {
        'name': project['name'],
        'rails': [{**rail, **as_floats(figures[rail['id']])} for rail in rails],
        'loads': [
            {**load, 'known': known.get(load['component_id']) if load['current_a'] is None else None} for load in loads
        ],
        'battery_hours': None if hours is None else float(hours),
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
    if kind not in KINDS:
        raise ApiError('Choose what kind of rail it is.')
    if not name:
        errors.append('Enter a name for the rail.')
    elif len(name) > MAX_NAME:
        errors.append(f'The name has more than {MAX_NAME} characters.')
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


def check_rails(rails):
    """Refuse rails that cannot work together, whichever of them was changed."""
    by_id = {rail['id']: rail for rail in rails}
    if sum(rail['fed_by'] is None for rail in rails) > 1:
        raise ApiError('A project has one power source. Add the others as regulators that it feeds.')
    try:
        feeding_order(rails)
    except ValueError as error:
        raise ApiError(str(error)) from None
    for rail in rails:
        feeder = by_id.get(rail['fed_by'])
        if rail['kind'] == 'linear' and Decimal(rail['voltage_v']) > Decimal(feeder['voltage_v']):
            raise ApiError(
                f'{rail["name"]} has a linear regulator, which cannot make {rail["voltage_v"]} V '
                f'from the {feeder["voltage_v"]} V of {feeder["name"]}. Use a switching one.'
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
    check_rails([*rails, {'id': 0, **values}])
    db = get_db()
    rail_id = db.execute(
        f"""INSERT INTO project_rails (project_id, {', '.join(values)})
        VALUES (?, {', '.join('?' for _ in values)})""",
        (project_id, *values.values()),
    ).lastrowid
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
    check_rails([{**other, **values} if other is rail else other for other in rails])
    db = get_db()
    db.execute(
        f'UPDATE project_rails SET {", ".join(f"{column} = ?" for column in values)} WHERE id = ?',
        (*values.values(), rail_id),
    )
    touch(db, project_id)
    db.commit()
    return {'message': f'{values["name"]} was changed.'}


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
    touch(db, project_id)
    db.commit()
    return {'message': f'{rail["name"]} was deleted.'}


@bp.patch('/loads/<int:line_id>')
def change_load(project_id, line_id):
    return set_load(project_id, line_id, body())


def set_load(project_id, line_id, form):
    """Set what one piece of a part draws, and from which rail. What the form leaves out stays."""
    require_project(project_id)
    require_line(project_id, line_id)
    rails = list_rails(project_id)
    load = get_load(line_id) or dict.fromkeys(LOAD_COLUMNS)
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
    db = get_db()
    if any(value is not None for value in load.values()):
        db.execute(
            f"""INSERT OR REPLACE INTO project_loads (line_id, {', '.join(LOAD_COLUMNS)})
            VALUES (?, {', '.join('?' for _ in LOAD_COLUMNS)})""",
            (line_id, *(load[column] for column in LOAD_COLUMNS)),
        )
    else:
        db.execute('DELETE FROM project_loads WHERE line_id = ?', (line_id,))
    touch(db, project_id)
    db.commit()
    return {'message': 'The power budget was changed.'}
