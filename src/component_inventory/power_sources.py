"""Parts and projects that supply others: the rails that they make in the power budget of a project.

What a part gives is among its datasheet values. A battery or a USB port makes its rail as soon as it is in a project, a
regulator when it is put on the rail that feeds it. The rail then follows the values, except for what the user typed.
"""

from decimal import Decimal

from .database import get_db
from .part_data import (
    FIELDS,
    KIND_OF,
    KINDS,
    check_order,
    guess_kind,
    guess_regulator,
    load_values,
    read_field,
    read_values,
)
from .power import list_loads, list_rails, power_budget
from .units import decimal_text

# The kinds of parts that make rails, with what matters for that.
SUPPLY_FIELDS = {
    'source': tuple(KINDS['source'][1]),
    'regulator': ('regulator_type', 'input_min_v', 'input_max_v', 'output_max_a')
    + ('output_v', 'efficiency_percent', 'own_current_a'),
}
# The columns of a rail that follow the part.
FOLLOWING = ('name', 'kind', 'voltage_v', 'max_current_a', 'efficiency_percent', 'own_current_a', 'battery_mah')
# For a switching regulator whose datasheet values have none.
USUAL_EFFICIENCY = '85'
MAX_RAILS = 30


def load_project_values(project_id):
    rows = get_db().execute('SELECT name, value FROM project_values WHERE project_id = ?', (project_id,))
    values = {row['name']: row['value'] for row in rows}
    return {name: values[name] for name in FIELDS if name in values}


def save_project_values(db, project_id, kind, form):
    """Save what a project gives to others. Without a kind, it is no power source any more."""
    new = read_values(kind, form, load_project_values(project_id)) if kind else {}
    replace_project_values(db, project_id, new)


def change_project_values(db, project_id, rows):
    """Change some of what a project gives, as {name: text}. Those of another kind go away."""
    new = {name: read_field(name, text) for name, text in rows.items()}
    kinds = {KIND_OF[name] for name in new}
    old = {name: value for name, value in load_project_values(project_id).items() if KIND_OF[name] in kinds}
    check_order(old | new)
    replace_project_values(db, project_id, old | new)


def replace_project_values(db, project_id, values):
    db.execute('DELETE FROM project_values WHERE project_id = ?', (project_id,))
    db.executemany(
        'INSERT INTO project_values (project_id, name, value) VALUES (?, ?, ?)',
        [(project_id, name, value) for name, value in values.items()],
    )
    sync_projects_with(db, module_id=project_id)


def describe_supply(values, regulator_type=''):
    """Return what kind of supply these values are for, its columns of a rail, and the names of what is missing."""
    kind = next((KIND_OF[name] for name in values if KIND_OF[name] in SUPPLY_FIELDS), '')
    if kind == 'source':
        voltage = values.get('source_v')
        columns = {
            'kind': 'source',
            'voltage_v': voltage,
            'max_current_a': values.get('source_max_a'),
            'battery_mah': decimal_text(Decimal(values['battery_ah']) * 1000) if 'battery_ah' in values else None,
        }
        missing = [] if voltage else ['source_v']
    elif kind == 'regulator':
        regulator_type = values.get('regulator_type') or regulator_type
        columns = {
            'kind': regulator_type,
            'voltage_v': values.get('output_v'),
            'max_current_a': values.get('output_max_a'),
            'own_current_a': values.get('own_current_a'),
        }
        if regulator_type == 'switching':
            columns['efficiency_percent'] = values.get('efficiency_percent') or USUAL_EFFICIENCY
        missing = [
            name
            for name, value in (('regulator_type', regulator_type), ('output_v', columns['voltage_v']))
            if not value
        ]
    else:
        return '', dict.fromkeys(FOLLOWING), []
    columns['name'] = f'{columns["voltage_v"]} V' if columns['voltage_v'] else None
    return kind, {**dict.fromkeys(FOLLOWING), **columns}, missing


def list_supplies(project_id):
    """Return what each part of a project gives, by the ID of its line. guess is the kind that it seems to be."""
    db = get_db()
    supplies = {}
    for row in db.execute(
        """SELECT project_parts.id, component_id, module_id, component_type, category, components.description
        FROM project_parts LEFT JOIN components ON components.id = component_id WHERE project_id = ?""",
        (project_id,),
    ).fetchall():
        values, guess, regulator_type = {}, '', ''
        if row['module_id']:
            values = load_project_values(row['module_id'])
        elif row['component_id']:
            values = {name: value['value'] for name, value in load_values(row['component_id']).items()}
            # What is filled in tells more than the description.
            guess = '' if values else guess_kind(row)
            regulator_type = guess_regulator(row)
        kind, columns, missing = describe_supply(values, regulator_type)
        supplies[row['id']] = {
            'kind': kind or (guess if guess in SUPPLY_FIELDS else ''),
            'has_values': bool(kind),
            'columns': columns,
            'missing': missing,
            'input': (values.get('input_min_v'), values.get('input_max_v')),
        }
    return supplies


def find_made_rail(line_id):
    row = get_db().execute('SELECT * FROM project_rails WHERE line_id = ?', (line_id,)).fetchone()
    return dict(row) if row else None


def sync_rails(db, project_id):
    """Make the rails that the parts of a project give, and update those that they made before."""
    everything = list_rails(project_id)
    rails = {rail['line_id']: rail for rail in everything if rail['line_id']}
    names = [rail['name'] for rail in everything]
    loads = {load['line_id']: load for load in list_loads(project_id)}
    for line_id, supply in list_supplies(project_id).items():
        rail, load, columns = rails.get(line_id), loads[line_id], supply['columns']
        # What a part draws is on a rail that feeds it. A source has none.
        fed_by = None if (columns['kind'] or (rail and rail['kind'])) == 'source' else load['rail_id']
        if rail:
            changes = {'fed_by': fed_by}
            if supply['has_values']:
                typed = rail['typed'].split()
                if columns['voltage_v'] == rail['voltage_v']:
                    # Its name can be longer than that, to tell it from another one.
                    typed.append('name')
                changes |= {name: columns[name] for name in FOLLOWING if name not in typed}
                for name in ('name', 'kind', 'voltage_v'):
                    if name in changes and not changes[name]:
                        # A rail needs these, so the last ones stay.
                        del changes[name]
        elif supply['has_values'] and not supply['missing'] and not has_opted_out(db, line_id):
            if (supply['kind'] == 'regulator' and fed_by is None) or len(names) >= MAX_RAILS:
                continue
            name = columns['name']
            if name in names:
                name = f'{name} {load["part_number"]}'[:40]
            names.append(name)
            db.execute(
                f"""INSERT INTO project_rails (project_id, line_id, fed_by, {', '.join(FOLLOWING)})
                VALUES (?, ?, ?, {', '.join('?' for _ in FOLLOWING)})""",
                (project_id, line_id, fed_by, *({**columns, 'name': name}[column] for column in FOLLOWING)),
            )
            continue
        else:
            continue
        db.execute(
            f'UPDATE project_rails SET {", ".join(f"{name} = ?" for name in changes)} WHERE id = ?',
            (*changes.values(), rail['id']),
        )


def has_opted_out(db, line_id):
    return bool(db.execute('SELECT 1 FROM project_loads WHERE line_id = ? AND no_rail = 1', (line_id,)).fetchone())


def set_opted_out(db, line_id, is_out):
    """Remember whether the user wants the rail that a part makes."""
    db.execute(
        'INSERT INTO project_loads (line_id, no_rail) VALUES (?, ?) '
        'ON CONFLICT (line_id) DO UPDATE SET no_rail = excluded.no_rail',
        (line_id, is_out),
    )


def sync_projects_with(db, component_id=None, module_id=None):
    """Update the rails in all projects that use a part or another project, after its values changed."""
    rows = db.execute(
        'SELECT DISTINCT project_id FROM project_parts WHERE component_id = ? OR module_id = ?',
        (component_id, module_id),
    ).fetchall()
    for row in rows:
        sync_rails(db, row['project_id'])


def take_over_rail(db, project_id, rail_id, line_id):
    """Connect a rail without a part to the part that made it before."""
    if find_made_rail(line_id) is None:
        db.execute(
            'UPDATE project_rails SET line_id = ? WHERE id = ? AND project_id = ? AND line_id IS NULL',
            (line_id, rail_id, project_id),
        )


def release_rail(db, rail):
    """Delete the rail of a part that is removed, unless something is on it. Return whether it is gone."""
    in_use = db.execute(
        """SELECT 1 FROM project_rails WHERE fed_by = ? UNION SELECT 1 FROM project_loads WHERE rail_id = ?""",
        (rail['id'], rail['id']),
    ).fetchone()
    if not in_use:
        db.execute('DELETE FROM project_rails WHERE id = ?', (rail['id'],))
    return not in_use


def list_warnings(rails, supplies):
    """Return what cannot work about each rail, by its ID."""
    by_id = {rail['id']: rail for rail in rails}
    warnings = {}
    for rail in rails:
        found = warnings[rail['id']] = []
        if rail['kind'] == 'source':
            continue
        feeder = by_id.get(rail['fed_by'])
        if feeder is None:
            found.append('Nothing feeds it. Choose the rail that its regulator is on.')
            continue
        volts = Decimal(feeder['voltage_v'])
        if rail['kind'] == 'linear' and Decimal(rail['voltage_v']) > volts:
            found.append(f'A linear regulator cannot make {rail["voltage_v"]} V from {feeder["voltage_v"]} V.')
        lowest, highest = supplies.get(rail['line_id'], {}).get('input', (None, None))
        if lowest and volts < Decimal(lowest):
            found.append(f'It needs at least {lowest} V, and {feeder["name"]} has {feeder["voltage_v"]} V.')
        if highest and volts > Decimal(highest):
            found.append(f'It takes at most {highest} V, and {feeder["name"]} has {feeder["voltage_v"]} V.')
    return warnings


def suggest_project_values(project_id):
    """Return what the power budget of a project says about what it gives, as {name: value}.

    That is the rail behind all others, if there is only one such rail.
    """
    rails = list_rails(project_id)
    feeding = {rail['fed_by'] for rail in rails}
    last = [rail for rail in rails if rail['id'] not in feeding]
    if len(last) != 1:
        return {}
    [rail] = last
    root, steps = rail, 0
    while root['fed_by'] is not None:
        root = next(other for other in rails if other['id'] == root['fed_by'])
        steps += 1
    if root['battery_mah'] or root is rail:
        # With its battery inside, it needs nothing from the outside.
        found = {'source_v': rail['voltage_v'], 'source_max_a': rail['max_current_a']}
        if root is rail and rail['battery_mah']:
            found['battery_ah'] = decimal_text(Decimal(rail['battery_mah']) / 1000)
    else:
        found = {'output_v': rail['voltage_v'], 'output_max_a': rail['max_current_a']}
        if steps == 1:
            names = ('own_current_a', 'efficiency_percent')
            found |= {'regulator_type': rail['kind'], **{name: rail[name] for name in names}}
    return {name: value for name, value in found.items() if value}


def module_currents(project_id):
    """Return what a project that is used as a part draws, from its own power budget, or None.

    The time that it is active is chosen so that the average is right.
    """
    rails = list_rails(project_id)
    sources = [rail for rail in rails if rail['kind'] == 'source']
    if len(sources) != 1 or sources[0]['battery_mah']:
        return None
    figures, _hours = power_budget(rails, list_loads(project_id))
    most, average = (figures[sources[0]['id']][name] for name in ('current_a', 'average_a'))
    if not most:
        return None
    return {
        'current_a': decimal_text(most.quantize(Decimal('1e-9'))),
        'sleep_current_a': None,
        'active_percent': None if average == most else decimal_text((average / most * 100).quantize(Decimal('1e-6'))),
        'project': 'its own power budget',
    }
