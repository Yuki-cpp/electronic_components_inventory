"""What the supply designer takes from a project, and how a design becomes the supply of a project.

A regulator that does nothing else can be replaced. A part that also does something of its own, such as a development
board with a 3.3 V pin, stays with the rails it makes, and what it takes counts as something the project needs.
"""

from decimal import Decimal

from .part_data import load_values
from .part_profiles import part_profile, project_profile, save_line_params
from .parts import find_components, get_component
from .power import input_current, list_rails, load_currents
from .power_sources import MAX_RAILS, find_made_rail, set_opted_out, sync_rails
from .profiles import PASSTHROUGH, evaluate, number_text
from .project_power import (
    FOLLOWING,
    connection_key,
    evaluate_project,
    input_keys,
    input_state,
    list_lines,
    load_connections,
    output_columns,
    output_kind,
    outputs_from,
)
from .projects import insert_line, touch
from .supply_designer import SOURCE

# What a part on no rail yet can be supplied with, the most usual first.
USUAL_VOLTAGES = (3.3, 5.0, 1.8, 2.5, 3.0, 12.0, 9.0, 1.2, 24.0)


class ChangeError(Exception):
    """A design that cannot be put into the project, with a message meant for the user."""


# What the project has now.


def is_only_regulator(state):
    """Tell whether a part does nothing but make rails from one input."""
    outputs = state['profile']['outputs']
    if not outputs:
        # Without values, a part that makes a rail typed by hand is there for that rail.
        return state['guess'] in ('regulator', '')
    if len(state['profile']['inputs']) > 1:
        return False
    # A microcontroller can have a regulator inside, but it draws more than any regulator uses itself.
    drawn = [state['result']['inputs'].get(key, {}).get('current') or 0 for key in input_keys(state['profile'])]
    return all(row['kind'] in ('linear', 'switching') for row in outputs) and max(drawn, default=0) < 0.02


def replaceable_rails(power):
    """Return the IDs of the rails that a new supply takes the place of."""
    found = set()
    for rail in power['rails']:
        if rail['kind'] not in ('linear', 'switching'):
            continue
        state = power['lines'].get(rail['line_id'])
        if state is None or is_only_regulator(state):
            found.add(rail['id'])
    return found


def describe_project(project_id):
    """Return each source of a project with what it has to supply, and the parts on no rail that need a voltage."""
    power = evaluate_project(project_id)
    connections = load_connections(project_id)
    rails = {rail['id']: rail for rail in power['rails']}
    replaceable = replaceable_rails(power)
    names = {line_id: name_of(state['line']) for line_id, state in power['lines'].items()}
    waiting, unknown = find_waiting(power, connections, names)
    sources = []
    for source in (rail for rail in power['rails'] if rail['kind'] == 'source'):
        needs = {}
        behind = [rail for rail in rails.values() if is_behind(rail, source, rails, replaceable)]
        for rail in behind:
            add_users(needs, rail, power, connections, names, replaceable)
        sources.append(
            {
                'rail_id': source['id'],
                'name': source['name'],
                'part': names.get(source['line_id']),
                'voltage_v': source['voltage_v'],
                'max_current_a': source['max_current_a'],
                'battery_mah': source['battery_mah'],
                'usable_percent': source['usable_percent'],
                'replaces': [
                    names.get(rail['line_id']) or rail['name'] for rail in behind if rail['id'] in replaceable
                ],
                'needs': needs,
            }
        )
    first = sources[0]['needs'] if sources else {}
    place_waiting(first, waiting, sources[0]['voltage_v'] if sources else None)
    for row in sources:
        row['needs'] = list_needs(row['needs'])
    return {
        'sources': sources,
        # For a project that has no source yet.
        'needs': [] if sources else list_needs(first),
        'unknown': unknown,
        'problem': 'Some rails of this project feed each other in a circle. Put that right first.'
        if power['circle']
        else None,
    }


def name_of(line):
    return line['component_id'] or line['part_number']


def is_behind(rail, source, rails, replaceable):
    """Tell whether a rail is this source, or made from it by nothing but regulators that can be replaced."""
    for _step in rails:
        if rail['id'] == source['id']:
            return True
        if rail['id'] not in replaceable or rail['fed_by'] is None:
            return False
        rail = rails[rail['fed_by']]
    return False


def add_users(needs, rail, power, connections, names, replaceable):
    """Add what is on a rail, apart from the regulators that are replaced, to the need with its voltage."""
    need = needs.setdefault(Decimal(rail['voltage_v']), {'current': Decimal(0), 'average': Decimal(0), 'uses': []})
    replaced_lines = {row['line_id'] for row in power['rails'] if row['id'] in replaceable}
    rails = {row['id']: row for row in power['rails']}
    for line_id, state in power['lines'].items():
        if line_id in replaced_lines:
            continue
        for key in input_keys(state['profile']):
            found = input_state(state, key, connections)
            if found['rail_id'] != rail['id']:
                continue
            most, usual = load_currents({**found['effective'], 'pieces': state['line']['quantity']})
            for index, output in outputs_from(state['profile'], key):
                # What the rails take that the part makes besides, such as the pins of a microcontroller.
                made = next(
                    (
                        row
                        for row in rails.values()
                        if row['line_id'] == line_id
                        and row['fed_by'] == rail['id']
                        and row['output_key'] == ('' if index == 0 else output['key'])
                    ),
                    None,
                )
                if made:
                    more, more_usual = taken_by(made, rail, power)
                    most, usual = most + more, usual + more_usual
            need['current'] += most
            need['average'] += usual
            need['uses'].append({'line_id': line_id, 'input': key, 'name': names[line_id], 'current_a': float(most)})
    for row in rails.values():
        # A rail that was entered without a part and only passes this one on.
        if row['fed_by'] == rail['id'] and row['kind'] == PASSTHROUGH and row['line_id'] is None:
            most, usual = taken_by(row, rail, power)
            need['current'] += most
            need['average'] += usual
            need['uses'].append({'rail_id': row['id'], 'name': row['name'], 'current_a': float(most)})


def taken_by(rail, feeder, power):
    figures = power['figures'].get(rail['id'])
    if not figures:
        return Decimal(0), Decimal(0)
    volts = Decimal(feeder['voltage_v'])
    return figures['taken_a'], input_current(rail, volts, figures['average_a'])


def find_waiting(power, connections, names):
    """Return the inputs on no rail whose voltage range is known, and the names of parts that draw but have none."""
    waiting, unknown = [], []
    replaced = {rail['line_id'] for rail in power['rails'] if rail['id'] in replaceable_rails(power)}
    for line_id, state in power['lines'].items():
        if line_id in replaced or state['guess'] in ('source', 'regulator'):
            continue
        for key in input_keys(state['profile']):
            found = input_state(state, key, connections)
            if found['rail_id'] is not None or outputs_from(state['profile'], key):
                continue
            most, usual = load_currents({**found['effective'], 'pieces': state['line']['quantity']})
            if found['min_v'] is None and found['max_v'] is None:
                if most:
                    unknown.append(names[line_id])
                continue
            use = {'line_id': line_id, 'input': key, 'name': names[line_id], 'current_a': float(most)}
            waiting.append((found['min_v'] or 0, found['max_v'] or float('inf'), most, usual, use))
    return waiting, unknown


def place_waiting(needs, waiting, source_v):
    """Give each part on no rail the voltage that suits it: one the project has already, or else a usual one."""
    source_v = Decimal(source_v) if source_v else None
    for lowest, highest, most, usual, use in waiting:
        known = [volts for volts in needs if volts != source_v]
        voltages = [*known, *(Decimal(str(volts)) for volts in USUAL_VOLTAGES), *([source_v] if source_v else [])]
        volts = next((volts for volts in voltages if lowest <= volts <= highest), None)
        if volts is None:
            volts = Decimal(number_text(highest if highest != float('inf') else lowest))
        need = needs.setdefault(volts, {'current': Decimal(0), 'average': Decimal(0), 'uses': []})
        need['current'] += most
        need['average'] += usual
        need['uses'].append({**use, 'is_new': True})


def list_needs(needs):
    return [
        {
            'voltage_v': number_text(volts),
            'current_a': float(need['current']),
            'average_a': float(need['average']),
            'uses': need['uses'],
        }
        for volts, need in sorted(needs.items(), reverse=True)
        if need['uses']
    ]


def own_sources():
    """Return the parts of the inventory that give power, with the voltage and current of their first output."""
    values, found = load_values(), []
    for component in find_components({'component_type': 'Others'})[0]:
        profile = part_profile(component, values.get(component['id'], {}))
        outputs = profile['profile']['outputs']
        if len(outputs) != 1 or output_kind(outputs[0]) != 'source':
            continue
        columns = columns_of(component, profile)
        if columns['voltage_v']:
            found.append(
                {
                    'component_id': component['id'],
                    'description': component['description'],
                    'quantity': component['quantity'],
                    **{name: columns[name] for name in ('voltage_v', 'max_current_a', 'battery_mah')},
                }
            )
    return found


def columns_of(component, found):
    """Return the columns of the rail that a part makes when it is on nothing."""
    place = {'params': {}, 'inputs': {}, 'outputs': {}, 'values': found['values'], 'pieces': 1}
    place['part'] = {'id': component['id'], 'description': component['description']}
    state = {**found, 'result': evaluate(found['profile'], place)}
    return output_columns(state, 0)[0]


# Putting a design into the project.


def replaced_by(project_id, source_rail_id, keeps_source):
    """Return the rails and the lines of a project that a new supply replaces."""
    power = evaluate_project(project_id)
    rails = {rail['id']: rail for rail in power['rails']}
    source = rails.get(source_rail_id)
    if source is None:
        return [], []
    replaceable = replaceable_rails(power)
    behind = [rail for rail in rails.values() if is_behind(rail, source, rails, replaceable)]
    maker = power['lines'].get(source['line_id'])
    if keeps_source or (maker and (maker['profile']['inputs'] or len(maker['profile']['outputs']) != 1)):
        behind.remove(source)
    lines = list(dict.fromkeys(rail['line_id'] for rail in behind if rail['line_id']))
    return behind, [power['lines'][line_id]['line'] for line_id in lines]


def apply_design(db, project_id, design, source, needs, old_source=None):
    """Make a design the supply of a project. Runs in a transaction of the caller.

    source has the columns of its rail, with rail_id to keep the one that the project has or component_id for a part
    that makes it. Each of the needs has its uses: the inputs and rails that go on its voltage.
    """
    kept_source = source.get('rail_id')
    old_rails, old_lines = replaced_by(project_id, kept_source or old_source, bool(kept_source))
    gone = {rail['id'] for rail in old_rails}
    regulators = [row for row in design['rails'] if row['regulator']]
    if len(list_rails(project_id)) - len(gone) + len(regulators) + (not kept_source) > MAX_RAILS:
        raise ChangeError(f'A project can have at most {MAX_RAILS} rails.')
    # First, so that deleting a rail does not delete those that stay with it.
    for rail in list_rails(project_id):
        if rail['id'] not in gone and rail['fed_by'] in gone:
            db.execute('UPDATE project_rails SET fed_by = NULL WHERE id = ?', (rail['id'],))
    rows = db.execute('SELECT id, line_id, trace_mm, cable_mm FROM project_rails WHERE project_id = ?', (project_id,))
    old_lengths = {row['line_id']: (row['trace_mm'], row['cable_mm']) for row in rows if row['id'] in gone}
    for rail_id in gone:
        db.execute('DELETE FROM project_rails WHERE id = ?', (rail_id,))
    # A regulator that is in both designs keeps its line, with its note and its companions. The others go before
    # anything new is made, because the parts would make their old rails again.
    reused = choose_lines(regulators, [line for line in old_lines if line['quantity'] == 1])
    for line in old_lines:
        if line['id'] not in reused.values():
            db.execute('DELETE FROM project_parts WHERE id = ?', (line['id'],))
    made = {SOURCE: change_source(db, kept_source, source) if kept_source else add_source(db, project_id, source)}
    kept = set()
    for row in regulators:
        feeder = made[SOURCE if row['fed_by'] is None else row['fed_by']]
        line_id = reused.get(row['node']) or add_regulator(db, project_id, row['regulator'])
        kept.add(line_id)
        rail_id = made[row['node']] = make_rail(db, project_id, line_id, row, feeder)
        if line_id in reused.values() and line_id in old_lengths:
            # Its trace and its cable stay as long as they were.
            db.execute(
                'UPDATE project_rails SET trace_mm = ?, cable_mm = ? WHERE id = ?', (*old_lengths[line_id], rail_id)
            )
    lines = {line['id']: line for line in list_lines(project_id)}
    states = evaluate_project(project_id)['lines']
    rails = {rail['id'] for rail in list_rails(project_id)}
    for index, need in enumerate(needs):
        node = next(row for row in design['rails'] if row['need'] == index)
        rail_id = made[node['node']] if node['regulator'] else made[SOURCE]
        for use in need['uses']:
            if use.get('rail_id') in rails:
                db.execute('UPDATE project_rails SET fed_by = ? WHERE id = ?', (rail_id, use['rail_id']))
            elif use.get('line_id') in lines and use['line_id'] not in kept:
                profile = states[use['line_id']]['profile']
                if use['input'] in input_keys(profile):
                    connect(db, use['line_id'], connection_key(profile, use['input']), rail_id)
    sync_rails(db, project_id)
    touch(db, project_id)
    return made


def connect(db, line_id, key, rail_id):
    """Put an input on a rail. What was typed for it stays."""
    if key:
        db.execute(
            'INSERT INTO project_inputs (line_id, input_key, rail_id) VALUES (?, ?, ?) '
            'ON CONFLICT (line_id, input_key) DO UPDATE SET rail_id = excluded.rail_id',
            (line_id, key, rail_id),
        )
    else:
        db.execute(
            'INSERT INTO project_loads (line_id, rail_id) VALUES (?, ?) '
            'ON CONFLICT (line_id) DO UPDATE SET rail_id = excluded.rail_id',
            (line_id, rail_id),
        )


SOURCE_COLUMNS = ('voltage_v', 'max_current_a', 'battery_mah', 'usable_percent')


def change_source(db, rail_id, source):
    """Give the source that stays the values that the design was made with. Those that changed count as typed."""
    rail = dict(db.execute('SELECT * FROM project_rails WHERE id = ?', (rail_id,)).fetchone())
    changes = {
        name: source[name]
        for name in SOURCE_COLUMNS
        if (source[name] is None) != (rail[name] is None)
        or (source[name] is not None and Decimal(source[name]) != Decimal(rail[name]))
    }
    if changes:
        typed = dict.fromkeys([*rail['typed'].split(), *(name for name in changes if name in FOLLOWING)])
        changes['typed'] = ' '.join(typed) if rail['line_id'] else ''
        if 'voltage_v' in changes and rail['name'] == f'{rail["voltage_v"]} V':
            changes['name'] = f'{source["voltage_v"]} V'
        db.execute(
            f'UPDATE project_rails SET {", ".join(f"{name} = ?" for name in changes)} WHERE id = ?',
            (*changes.values(), rail_id),
        )
    return rail_id


def add_source(db, project_id, source):
    """Add the part that gives the power, or a source without a part, and return its rail."""
    if source.get('component_id'):
        component = get_component(source['component_id'])
        if component is None:
            raise ChangeError(f'{source["component_id"]} is no longer in the inventory.')
        line_id = insert_line(db, project_id, component, '', '')
        sync_rails(db, project_id)
        rail = find_made_rail(line_id)
        if rail:
            return change_source(db, rail['id'], source)
    return db.execute(
        """INSERT INTO project_rails (project_id, name, kind, voltage_v, max_current_a, battery_mah, usable_percent)
        VALUES (?, ?, 'source', ?, ?, ?, ?)""",
        (project_id, source['name'], *(source[name] for name in SOURCE_COLUMNS)),
    ).lastrowid


def choose_lines(regulators, lines):
    """Return the lines of the project that the regulators of a design can keep, by the voltage they make."""
    chosen, lines = {}, list(lines)
    for row in regulators:
        regulator = row['regulator']
        for line in lines:
            same = (line['component_id'], line['module_id']) == (regulator['component_id'], regulator['module_id'])
            if same and (line['component_id'] or line['module_id'] or line['part_number'] == regulator['part_number']):
                lines.remove(line)
                chosen[row['node']] = line['id']
                break
    return chosen


def add_regulator(db, project_id, regulator):
    """Add the line of a regulator to the project, and return its ID."""
    component = module = None
    if regulator['component_id']:
        component = get_component(regulator['component_id'])
    elif regulator['module_id']:
        row = db.execute('SELECT * FROM projects WHERE id = ?', (regulator['module_id'],)).fetchone()
        module = dict(row)
    return insert_line(db, project_id, component, regulator['part_number'], regulator['description'], module=module)


def make_rail(db, project_id, line_id, row, feeder):
    """Return the rail of a regulator, made by its own values or, without them, typed with those of the design."""
    regulator = row['regulator']
    connect(db, line_id, '', feeder)
    set_opted_out(db, line_id, False)
    if regulator['makes_rail']:
        if regulator['param']:
            profile = (
                project_profile(regulator['module_id'])
                if regulator['module_id']
                else part_profile(get_component(regulator['component_id']))
            )['profile']
            save_line_params(db, line_id, profile, {regulator['param']: f'{number_text(row["voltage_v"])} V'})
        sync_rails(db, project_id)
        rail = find_made_rail(line_id)
        if rail:
            return rail['id']
    volts = number_text(row['voltage_v'])
    names = {rail['name'] for rail in list_rails(project_id)}
    name = f'{volts} V'
    if name in names:
        name = f'{name} {regulator["part_number"]}'[:40]
    is_switching = regulator['topology'] != 'linear'
    return db.execute(
        """INSERT INTO project_rails (project_id, name, kind, fed_by, voltage_v, max_current_a, efficiency_percent,
            own_current_a, line_id, typed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            project_id,
            name,
            'switching' if is_switching else 'linear',
            feeder,
            volts,
            number_text(row['limit_a']),
            number_text(regulator['efficiency_percent']),
            number_text(regulator['own_current_a']),
            line_id,
            ' '.join(FOLLOWING),
        ),
    ).lastrowid
