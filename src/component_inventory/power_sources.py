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
    REGULATOR_TYPES,
    check_order,
    read_field,
    read_values,
)
from .power import list_rails
from .profiles import PASSTHROUGH, number_text
from .project_power import (
    FOLLOWING,
    MAX_RAIL_NAME,
    describe_supplies,
    evaluate_project,
    feeding_rail,
    find_output,
    load_connections,
    output_columns,
    stored_key,
    unchosen_outputs,
    unused_outputs,
)
from .units import decimal_text

# The kinds of parts that make rails, with what matters for that.
SUPPLY_FIELDS = {
    'source': tuple(KINDS['source'][1]),
    'regulator': ('regulator_type', 'input_min_v', 'input_max_v', 'output_max_a')
    + ('output_v', 'efficiency_percent', 'own_current_a'),
}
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


def list_supplies(project_id, power=None):
    """Return what the first output of each part of a project gives, by the ID of its line. kind is source or
    regulator, or what the part seems to be when it has no values yet."""
    return describe_supplies(power or evaluate_project(project_id))


def find_made_rail(line_id, output_key=''):
    row = (
        get_db()
        .execute('SELECT * FROM project_rails WHERE line_id = ? AND output_key = ?', (line_id, output_key))
        .fetchone()
    )
    return dict(row) if row else None


def sync_rails(db, project_id):
    """Make the rails that the outputs of the parts of a project give, and update those that they made before."""
    power = evaluate_project(project_id)
    everything = list_rails(project_id)
    made = {(rail['line_id'], rail['output_key']): rail for rail in everything if rail['line_id']}
    effective = {rail['id']: rail for rail in power['rails']}
    names = [rail['name'] for rail in everything]
    off = unused_outputs(project_id, power['lines'])
    unchosen = unchosen_outputs(project_id, power['lines'])
    connections = load_connections(project_id)
    for line_id, state in power['lines'].items():
        outputs = state['profile']['outputs']
        if not outputs:
            rail = made.get((line_id, ''))
            if rail and effective[rail['id']]['fed_by'] != rail['fed_by']:
                db.execute(
                    'UPDATE project_rails SET fed_by = ? WHERE id = ?', (effective[rail['id']]['fed_by'], rail['id'])
                )
            continue
        keys = {stored_key(index, row['key']) for index, row in enumerate(outputs)}
        for (maker, key), rail in made.items():
            if maker == line_id and key and key not in keys:
                # Its output was renamed or removed from the profile: the rail stays, but as one of its own.
                db.execute("UPDATE project_rails SET line_id = NULL, output_key = '' WHERE id = ?", (rail['id'],))
        for index, row in enumerate(outputs):
            key = stored_key(index, row['key'])
            rail = made.get((line_id, key))
            if rail and (line_id, key) in unchosen:
                # Made before there was a choice. One that is in use, or that the user changed, counts as chosen.
                if not rail['typed'] and release_rail(db, rail):
                    names.remove(rail['name'])
                    continue
                set_opted_out(db, line_id, False, key)
            columns, missing = output_columns(state, index)
            is_source = (columns['kind'] or (rail and rail['kind'])) == 'source'
            fed_by = None if is_source else feeding_rail(state, row, connections)
            if rail:
                changes = {'fed_by': fed_by}
                typed = rail['typed'].split()
                if columns['voltage_v'] == rail['voltage_v']:
                    # Its name can be longer than that, to tell it from another one.
                    typed.append('name')
                changes |= {name: columns[name] for name in FOLLOWING if name not in typed}
                for name in ('name', 'kind', 'voltage_v'):
                    if name in changes and not changes[name]:
                        # A rail needs these, so the last ones stay.
                        del changes[name]
                db.execute(
                    f'UPDATE project_rails SET {", ".join(f"{name} = ?" for name in changes)} WHERE id = ?',
                    (*changes.values(), rail['id']),
                )
                continue
            if missing or (line_id, key) in off or len(names) >= MAX_RAILS:
                continue
            if not is_source and fed_by is None:
                continue
            name = columns['name']
            if name in names:
                part = state['line']['component_id'] or state['line']['part_number']
                name = f'{name[: max(10, MAX_RAIL_NAME - 1 - len(part))]} {part}'[:MAX_RAIL_NAME]
            if name in names and key:
                name = f'{columns["voltage_v"]} V {row["label"]}'[:MAX_RAIL_NAME]
            base, number = name, 2
            while name in names:
                # A third line with the same regulator.
                name = f'{base[: MAX_RAIL_NAME - 1 - len(str(number))]} {number}'
                number += 1
            names.append(name)
            db.execute(
                f"""INSERT INTO project_rails (project_id, line_id, output_key, fed_by, {', '.join(FOLLOWING)})
                VALUES (?, ?, ?, ?, {', '.join('?' for _ in FOLLOWING)})""",
                (project_id, line_id, key, fed_by, *({**columns, 'name': name}[column] for column in FOLLOWING)),
            )


def set_opted_out(db, line_id, is_out, output_key=''):
    """Remember whether the user wants the rail that an output of a part makes."""
    if is_out:
        db.execute('DELETE FROM project_rails_on WHERE line_id = ? AND output_key = ?', (line_id, output_key))
    else:
        db.execute('INSERT OR IGNORE INTO project_rails_on (line_id, output_key) VALUES (?, ?)', (line_id, output_key))
    if output_key:
        if is_out:
            db.execute(
                'INSERT OR IGNORE INTO project_rails_off (line_id, output_key) VALUES (?, ?)', (line_id, output_key)
            )
        else:
            db.execute('DELETE FROM project_rails_off WHERE line_id = ? AND output_key = ?', (line_id, output_key))
        return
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
    row = db.execute(
        'SELECT output_key FROM project_rails WHERE id = ? AND project_id = ? AND line_id IS NULL',
        (rail_id, project_id),
    ).fetchone()
    if row and find_made_rail(line_id, row['output_key']) is None:
        db.execute('UPDATE project_rails SET line_id = ? WHERE id = ?', (line_id, rail_id))


def release_rail(db, rail):
    """Delete the rail of a part that is removed, unless something is on it. Return whether it is gone."""
    in_use = db.execute(
        """SELECT 1 FROM project_rails WHERE fed_by = ? UNION SELECT 1 FROM project_loads WHERE rail_id = ?
        UNION SELECT 1 FROM project_inputs WHERE rail_id = ?""",
        (rail['id'], rail['id'], rail['id']),
    ).fetchone()
    if not in_use:
        db.execute('DELETE FROM project_rails WHERE id = ?', (rail['id'],))
    return not in_use


def list_warnings(rails, power, of_its_part=True):
    """Return what cannot work about each rail, by its ID. Without of_its_part, leave out what the warnings of the part
    that makes it say too."""
    by_id = {rail['id']: rail for rail in rails}
    warnings = {}
    for rail in rails:
        found = warnings[rail['id']] = []
        if rail['kind'] == 'source':
            continue
        feeder = by_id.get(rail['fed_by'])
        is_told = rail['line_id'] is not None and not of_its_part
        if feeder is None and is_told:
            continue
        if feeder is None:
            found.append('Nothing feeds it. Choose the rail that its regulator is on.')
            continue
        volts = Decimal(feeder['voltage_v'])
        if rail['kind'] == 'linear' and Decimal(rail['voltage_v']) >= volts:
            hint = (
                ' If it only passes its input on, like a pin or a load switch, choose that as its kind.'
                if Decimal(rail['voltage_v']) == volts
                else ''
            )
            found.append(f'A linear regulator cannot make {rail["voltage_v"]} V from {feeder["voltage_v"]} V.{hint}')
        if rail['kind'] == PASSTHROUGH and Decimal(rail['voltage_v']) > volts:
            found.append(
                f'It passes on the {feeder["voltage_v"]} V of {feeder["name"]}, so it cannot give '
                f'{rail["voltage_v"]} V.'
            )
        if is_told:
            continue
        lowest, highest = input_range(power, rail)
        if lowest and volts < Decimal(lowest):
            found.append(f'It needs at least {lowest} V, and {feeder["name"]} has {feeder["voltage_v"]} V.')
        if highest and volts > Decimal(highest):
            found.append(f'It takes at most {highest} V, and {feeder["name"]} has {feeder["voltage_v"]} V.')
    return warnings


def input_range(power, rail):
    """Return the lowest and the highest voltage that the regulator of a rail takes, as texts, or None."""
    state = power['lines'].get(rail['line_id'])
    index = find_output(state, rail['output_key']) if state else None
    if index is None:
        return None, None
    row = state['profile']['outputs'][index]
    key = row['from'] or (state['profile']['inputs'][0]['key'] if state['profile']['inputs'] else '')
    found = state['result']['inputs'].get(key, {})
    return number_text(found.get('min_v')), number_text(found.get('max_v'))


def suggest_project_values(project_id):
    """Return what the power budget of a project says about what it gives, as {name: value}.

    That is the rail behind all others, if there is only one such rail.
    """
    rails = list_rails(project_id)
    by_id = {rail['id']: rail for rail in rails}

    def behind(rail_id):
        # A pin or a load switch only passes on what the rail before it gives.
        for _step in rails:
            if rail_id is None or by_id[rail_id]['kind'] != PASSTHROUGH:
                break
            rail_id = by_id[rail_id]['fed_by']
        return rail_id

    others = [rail for rail in rails if rail['kind'] != PASSTHROUGH]
    feeding = {behind(rail['fed_by']) for rail in others}
    last = [rail for rail in others if rail['id'] not in feeding]
    if len(last) != 1:
        return {}
    [rail] = last
    root, steps = rail, 0
    while behind(root['fed_by']) is not None:
        root = by_id[behind(root['fed_by'])]
        steps += 1
    if root['battery_mah'] or root is rail:
        # With its battery inside, it needs nothing from the outside.
        found = {'source_v': rail['voltage_v'], 'source_max_a': rail['max_current_a']}
        if root is rail and rail['battery_mah']:
            found['battery_ah'] = decimal_text(Decimal(rail['battery_mah']) / 1000)
    else:
        found = {'output_v': rail['voltage_v'], 'output_max_a': rail['max_current_a']}
        if steps == 1 and rail['kind'] in REGULATOR_TYPES:
            names = ('own_current_a', 'efficiency_percent')
            found |= {'regulator_type': rail['kind'], **{name: rail[name] for name in names}}
    return {name: value for name, value in found.items() if value}


def module_currents(project_id):
    """Return what a project that is used as a part draws, from its own power budget, or None.

    The time that it is active is chosen so that the average is right.
    """
    power = evaluate_project(project_id)
    sources = [rail for rail in power['rails'] if rail['kind'] == 'source']
    if len(sources) != 1 or sources[0]['battery_mah'] or not power['figures']:
        return None
    most, average = (power['figures'][sources[0]['id']][name] for name in ('current_a', 'average_a'))
    if not most:
        return None
    return {
        'current_a': decimal_text(most.quantize(Decimal('1e-9'))),
        'sleep_current_a': None,
        'active_percent': None if average == most else decimal_text((average / most * 100).quantize(Decimal('1e-6'))),
        'project': 'its own power budget',
    }
