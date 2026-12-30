"""The power of a project worked out from the profiles of its parts.

Each part has a profile: its own, or the one that its datasheet values stand for. Its inputs are on rails of the
project, and its outputs make rails. What a formula gives can depend on the voltage of the rails that a part is on, and
on what is drawn from the rails it makes, so the budget is worked out a few times, until nothing changes any more.
"""

import json
import math
from decimal import Decimal

from .database import get_db
from .part_data import guess_kind, guess_regulator, load_values
from .part_profiles import line_params, part_profile, project_profile
from .power import LOAD_COLUMNS, list_rails, power_budget
from .profiles import PASSTHROUGH, evaluate, number_text
from .units import decimal_text

PASSES = 12
MAX_RAIL_NAME = 40
# How far the input of a linear regulator must be above its output, unless its lowest voltage is known.
USUAL_DROPOUT = 0.3
# The columns of a rail that follow the output of a part, unless the user typed them.
FOLLOWING = ('name', 'kind', 'voltage_v', 'max_current_a', 'efficiency_percent', 'own_current_a', 'battery_mah')
OUTPUT_COLUMNS = {
    'voltage': 'voltage_v',
    'max_current': 'max_current_a',
    'efficiency': 'efficiency_percent',
    'own_current': 'own_current_a',
    'battery_mah': 'battery_mah',
}
INPUT_COLUMNS = {'current': 'current_a', 'sleep_current': 'sleep_current_a', 'active_percent': 'active_percent'}
SUPPLY_KINDS = ('source', 'regulator')


def list_lines(project_id):
    rows = get_db().execute(
        """SELECT project_parts.*, components.component_type, components.category,
            COALESCE(components.description, projects.description, project_parts.description) AS full_description
        FROM project_parts LEFT JOIN components ON components.id = component_id
        LEFT JOIN projects ON projects.id = module_id
        WHERE project_id = ? ORDER BY project_parts.id""",
        (project_id,),
    )
    return [dict(row) for row in rows]


def load_connections(project_id):
    """Return the rails and typed currents of the inputs of each part, by (line ID, input key).

    The first input of a part has the key '' here, since older versions knew only that one.
    """
    db = get_db()
    found = {}
    for row in db.execute(
        """SELECT project_loads.* FROM project_loads JOIN project_parts ON project_parts.id = line_id
        WHERE project_id = ?""",
        (project_id,),
    ):
        found[(row['line_id'], '')] = dict(row)
    for row in db.execute(
        """SELECT project_inputs.* FROM project_inputs JOIN project_parts ON project_parts.id = line_id
        WHERE project_id = ?""",
        (project_id,),
    ):
        found[(row['line_id'], row['input_key'])] = dict(row)
    return found


def opted_out(project_id):
    """Return the outputs whose rails the user deleted, as (line ID, output key)."""
    db = get_db()
    found = {
        (row['line_id'], '')
        for row in db.execute(
            """SELECT line_id FROM project_loads JOIN project_parts ON project_parts.id = line_id
            WHERE project_id = ? AND no_rail = 1""",
            (project_id,),
        )
    }
    found |= {
        (row['line_id'], row['output_key'])
        for row in db.execute(
            """SELECT project_rails_off.* FROM project_rails_off JOIN project_parts ON project_parts.id = line_id
            WHERE project_id = ?""",
            (project_id,),
        )
    }
    return found


def unused_outputs(project_id, states):
    """Return the outputs that make no rail here, as (line ID, output key): those that the user turned off, and of a
    part that makes several rails from its inputs, those that the user did not choose."""
    return opted_out(project_id) | unchosen_outputs(project_id, states)


def unchosen_outputs(project_id, states):
    """Return the outputs that wait for the user to choose them. The only one of a part, such as that of a regulator,
    needs no choice, nor does a source such as a battery."""
    chosen = {
        (row['line_id'], row['output_key'])
        for row in get_db().execute(
            """SELECT project_rails_on.* FROM project_rails_on JOIN project_parts ON project_parts.id = line_id
            WHERE project_id = ?""",
            (project_id,),
        )
    }
    optional = set()
    for line_id, state in states.items():
        outputs = state['profile']['outputs']
        made = [stored_key(index, row['key']) for index, row in enumerate(outputs) if row['kind'] != 'source']
        if len(made) > 1:
            optional |= {(line_id, key) for key in made}
    return optional - chosen


def profile_of(line):
    """Return the profile of a part or of another project on a line, with what it seems to be."""
    if line['module_id']:
        found = project_profile(line['module_id'])
        return found | {'guess': '', 'regulator_type': ''}
    if line['component_id'] and line['component_type'] is not None:
        component = {
            'id': line['component_id'],
            'component_type': line['component_type'],
            'category': line['category'],
            'description': line['full_description'] or '',
        }
        values = load_values(line['component_id'])
        found = part_profile(component, values)
        # What is filled in tells more than the description.
        guess = '' if (found['has_values'] or found['is_own']) else guess_kind(component)
        return found | {'guess': guess, 'regulator_type': guess_regulator(component)}
    return {
        'profile': {'params': [], 'inputs': [], 'outputs': [], 'script': ''},
        'is_own': False,
        'agent': '',
        'is_checked': True,
        'values': {},
        'has_values': False,
        'guess': '',
        'regulator_type': '',
    }


def input_keys(profile):
    """Return the keys of a part's inputs. One without inputs has one with no name, which older versions knew."""
    return [row['key'] for row in profile['inputs']] or ['']


def stored_key(index, key):
    return '' if index == 0 else key


def connection_key(profile, key):
    """Return the key under which the connection of an input is kept: none for the first one."""
    keys = input_keys(profile)
    return '' if keys and keys[0] == key else key


def output_kind(output):
    """Return whether an output is a source or a regulator, for what older versions called the kind of a supply."""
    return 'source' if output['kind'] == 'source' else 'regulator'


def evaluate_project(project_id):
    """Return everything about the power of a project: its parts with their inputs and outputs, the rails as they are
    with what the parts make them, and the figures of the budget."""
    lines = list_lines(project_id)
    stored = list_rails(project_id)
    connections = load_connections(project_id)
    states = {line['id']: {'line': line, **profile_of(line)} for line in lines}
    rails = [dict(rail) for rail in stored]
    figures, hours, circle, is_steady = {}, None, False, False
    # A part whose place did not change since the pass before gives the same, so its script does not run again.
    known = {}
    for _attempt in range(PASSES):
        by_id = {rail['id']: rail for rail in rails}
        for state in states.values():
            place = place_of(state, connections, by_id, figures)
            key = (state['line']['id'], json.dumps(place, sort_keys=True, default=str))
            if key not in known:
                known[key] = evaluate(state['profile'], place)
            state['result'] = known[key]
        new_rails = merge_rails(stored, states, connections)
        loads = list_loads(states, connections)
        try:
            new_figures, hours = power_budget(new_rails, loads)
            circle = False
        except ValueError:
            new_figures, hours, circle = {}, None, True
        is_steady = same_rails(rails, new_rails) and same_figures(figures, new_figures)
        rails, figures = new_rails, new_figures
        if is_steady:
            break
    return {
        'lines': states,
        'rails': rails,
        'figures': figures,
        'hours': hours,
        'circle': circle,
        'loads': loads,
        # Formulas can depend on each other without an end, such as a load that is only there while it is not.
        'is_steady': is_steady,
    }


def place_of(state, connections, rails, figures):
    """Return what the project knows about one place of a part, for its formulas."""
    line, profile = state['line'], state['profile']
    inputs = {}
    for key in [row['key'] for row in profile['inputs']]:
        connection = connections.get((line['id'], connection_key(profile, key)))
        rail = rails.get(connection['rail_id']) if connection and connection['rail_id'] else None
        inputs[key] = {'voltage': float(rail['voltage_v']) if rail else None, 'rail': rail['name'] if rail else None}
    outputs = {}
    for index, row in enumerate(profile['outputs']):
        rail = next(
            (
                rail
                for rail in rails.values()
                if rail['line_id'] == line['id'] and rail['output_key'] == stored_key(index, row['key'])
            ),
            None,
        )
        figure = figures.get(rail['id'], {}) if rail else {}
        outputs[row['key']] = {
            'current': float(figure.get('current_a', 0)),
            'average': float(figure.get('average_a', 0)),
            'voltage': float(rail['voltage_v']) if rail else None,
            'rail': rail['name'] if rail else None,
        }
    return {
        'params': line_params(line),
        'inputs': inputs,
        'outputs': outputs,
        'values': state['values'],
        'pieces': line['quantity'],
        'part': {'id': line['component_id'] or line['part_number'], 'description': line['full_description'] or ''},
    }


def output_columns(state, index):
    """Return the columns of the rail that one output makes, and the labels of what it still needs for that."""
    row = state['profile']['outputs'][index]
    found = state['result']['outputs'][row['key']]
    kind = row['kind']
    columns = dict.fromkeys(FOLLOWING)
    columns['kind'] = kind or None
    for name, column in OUTPUT_COLUMNS.items():
        columns[column] = number_text(found[name])
    if kind != 'switching':
        columns['efficiency_percent'] = None
    if kind == 'source':
        columns['own_current_a'] = None
    else:
        columns['battery_mah'] = None
    if columns['battery_mah']:
        columns['battery_mah'] = decimal_text(Decimal(columns['battery_mah']).quantize(Decimal('1e-3')))
    columns['name'] = f'{columns["voltage_v"]} V' if columns['voltage_v'] else None
    if columns['name'] and kind == PASSTHROUGH and len(state['profile']['outputs']) > 1:
        # All of them have the same voltage, so that would not tell them apart.
        columns['name'] = row['label'][:MAX_RAIL_NAME].strip()
    derived = not state['is_own']
    missing = []
    if not kind:
        missing.append('Type' if derived else f'{row["label"]}: kind')
    if not columns['voltage_v']:
        if derived and kind == 'source':
            missing.append('Voltage it gives')
        elif derived and row['voltage'].startswith('='):
            missing.append('Output voltage, which this project sets')
        elif derived:
            missing.append('Fixed output voltage')
        else:
            missing.append(f'{row["label"]}: voltage')
    return columns, missing


def merge_rails(stored, states, connections):
    """Return the rails with what the outputs of the parts make them, except what the user typed."""
    rails = []
    for rail in stored:
        rail = dict(rail)
        state = states.get(rail['line_id'])
        index = find_output(state, rail['output_key']) if state else None
        if state and index is None and not rail['output_key'] and rail['kind'] != 'source':
            # Its part no longer says what it gives, but it is still on the rail that feeds it.
            connection = connections.get((state['line']['id'], ''))
            rail['fed_by'] = connection['rail_id'] if connection else None
        if index is not None:
            row = state['profile']['outputs'][index]
            columns, _missing = output_columns(state, index)
            typed = rail['typed'].split()
            for name in FOLLOWING:
                # A rail needs a kind and a voltage, so the last ones stay. Only the user names it.
                if name == 'name' or name in typed or (name in ('kind', 'voltage_v') and not columns[name]):
                    continue
                rail[name] = columns[name]
            rail['fed_by'] = (
                None if (columns['kind'] or rail['kind']) == 'source' else feeding_rail(state, row, connections)
            )
        rails.append(rail)
    return rails


def find_output(state, key):
    outputs = state['profile']['outputs']
    for index, row in enumerate(outputs):
        if stored_key(index, row['key']) == key:
            return index
    return None


def feeding_rail(state, row, connections):
    """Return the rail that an output is made from: the one its input is on, or the first input's."""
    profile = state['profile']
    key = row['from'] or (profile['inputs'][0]['key'] if profile['inputs'] else '')
    connection = connections.get((state['line']['id'], connection_key(profile, key) if key else ''))
    return connection['rail_id'] if connection else None


def input_state(state, key, connections):
    """Return the rail of one input, what the user typed for it, and what one piece draws there."""
    profile = state['profile']
    connection = connections.get((state['line']['id'], connection_key(profile, key))) or {}
    found = state['result']['inputs'].get(key, {})
    from_profile = {column: number_text(found.get(name)) for name, column in INPUT_COLUMNS.items()}
    typed = {column: connection.get(column) for column in LOAD_COLUMNS[1:]}
    is_typed = typed['current_a'] is not None
    return {
        'rail_id': connection.get('rail_id'),
        'typed': typed,
        'profile': from_profile,
        'effective': typed if is_typed else from_profile,
        'is_typed': is_typed,
        'min_v': found.get('min_v'),
        'max_v': found.get('max_v'),
    }


def outputs_from(profile, key):
    """Return the outputs that are made from an input, each with its index."""
    first = profile['inputs'][0]['key'] if profile['inputs'] else ''
    return [
        (index, row)
        for index, row in enumerate(profile['outputs'])
        if row['kind'] != 'source' and (row['from'] or first) == key
    ]


def fitting_rails(state, key, power):
    """Return the rails whose voltage suits an input, and that it can be on without feeding itself.

    An input without a voltage range suits none, since nothing is known about it.
    """
    found = state['result']['inputs'].get(key, {})
    lowest, highest = found.get('min_v'), found.get('max_v')
    if lowest is None and highest is None:
        return []
    above_output = 0
    for index, row in outputs_from(state['profile'], key):
        volts = output_columns(state, index)[0]['voltage_v']
        if row['kind'] == 'linear' and volts:
            # A linear regulator only takes voltage off, and needs some to work with.
            least = float(volts) + (USUAL_DROPOUT if found.get('min_v') is None else 0)
            above_output = max(above_output, float(volts))
            lowest = max(lowest or 0, least)
    own = {rail['id'] for rail in power['rails'] if rail['line_id'] == state['line']['id']}
    feeds = {rail['id']: rail['fed_by'] for rail in power['rails']}

    def is_behind(rail_id):
        for _step in feeds:
            if rail_id in own:
                return True
            rail_id = feeds.get(rail_id)
        return False

    return [
        rail
        for rail in power['rails']
        if float(rail['voltage_v']) > above_output
        and (lowest is None or float(rail['voltage_v']) >= lowest * (1 - 1e-9))
        and (highest is None or float(rail['voltage_v']) <= highest * (1 + 1e-9))
        and not is_behind(rail['id'])
    ]


def list_loads(states, connections):
    """Return what every input of every part draws, for the budget."""
    loads = []
    for state in states.values():
        for key in input_keys(state['profile']):
            found = input_state(state, key, connections)
            loads.append(
                {
                    'line_id': state['line']['id'],
                    'input_key': key,
                    'pieces': state['line']['quantity'],
                    'rail_id': found['rail_id'],
                    **found['effective'],
                }
            )
    return loads


def same_rails(old, new):
    numbers = ('voltage_v', 'max_current_a', 'efficiency_percent', 'own_current_a')
    return all(
        before['fed_by'] == after['fed_by']
        and before['kind'] == after['kind']
        and all(same_number(before[key], after[key]) for key in numbers)
        for before, after in zip(old, new, strict=True)
    )


def same_number(old, new):
    """Tell whether two texts of a rail are the same number, apart from digits that nobody can measure."""
    if old is None or new is None:
        return old == new
    return math.isclose(float(old), float(new), rel_tol=1e-6)


def same_figures(old, new):
    if old.keys() != new.keys():
        return False
    return all(
        abs(old[key]['current_a'] - new[key]['current_a']) <= Decimal('1e-9') * max(1, abs(new[key]['current_a']))
        for key in new
    )


def describe_supplies(power):
    """Return what the first output of each part gives, the way older versions described a supply, by line ID."""
    supplies = {}
    for line_id, state in power['lines'].items():
        outputs = state['profile']['outputs']
        has_values = bool(outputs)
        if outputs:
            columns, missing = output_columns(state, 0)
            kind = output_kind(outputs[0])
        else:
            columns, missing, kind = (
                dict.fromkeys(FOLLOWING),
                [],
                state['guess'] if state['guess'] in SUPPLY_KINDS else '',
            )
        keys = input_keys(state['profile'])
        first = state['result']['inputs'].get(keys[0], {}) if keys and keys[0] else {}
        supplies[line_id] = {
            'kind': kind,
            'has_values': has_values,
            'columns': columns,
            'missing': missing,
            'input': (number_text(first.get('min_v')), number_text(first.get('max_v'))),
        }
    return supplies


def describe_line(state, power, connections, unused=()):
    """Return the power of one part of a project as the API shows it: its parameters, inputs and outputs, with what
    cannot work."""
    profile, line = state['profile'], state['line']
    rails = {rail['id']: rail for rail in power['rails']}
    result = state['result']
    warnings = list(result['warnings'])
    typed = line_params(line)
    inputs = []
    for row in profile['inputs'] or [{'key': '', 'label': 'Supply'}]:
        found = input_state(state, row['key'], connections)
        rail = rails.get(found['rail_id'])
        voltage = float(rail['voltage_v']) if rail else None
        if rail and found['min_v'] is not None and voltage < found['min_v'] * (1 - 1e-9):
            warnings.append(
                f'{row["label"]} needs at least {number_text(found["min_v"])} V, and {rail["name"]} has '
                f'{rail["voltage_v"]} V.'
            )
        if rail and found['max_v'] is not None and voltage > found['max_v'] * (1 + 1e-9):
            warnings.append(
                f'{row["label"]} takes at most {number_text(found["max_v"])} V, and {rail["name"]} has '
                f'{rail["voltage_v"]} V.'
            )
        inputs.append(
            {
                'key': row['key'],
                'label': row['label'],
                'rail_id': found['rail_id'],
                'typed': found['typed'],
                'profile': found['profile'],
                'effective': found['effective'],
                'is_typed': found['is_typed'],
                'min_v': number_text(found['min_v']),
                'max_v': number_text(found['max_v']),
                'fitting': [rail['id'] for rail in fitting_rails(state, row['key'], power)],
            }
        )
    outputs = []
    for index, row in enumerate(profile['outputs']):
        columns, missing = output_columns(state, index)
        key = stored_key(index, row['key'])
        made = next(
            (rail for rail in power['rails'] if rail['line_id'] == line['id'] and rail['output_key'] == key), None
        )
        outputs.append(
            {
                'key': row['key'],
                'stored_key': key,
                'label': row['label'],
                'kind': row['kind'],
                'from': row['from'] or (profile['inputs'][0]['key'] if profile['inputs'] else ''),
                'rail': columns,
                'missing': missing,
                'rail_id': made['id'] if made else None,
                # Whether this project wants its rail.
                'is_used': made is not None or (line['id'], key) not in unused,
            }
        )
    return {
        'profile': {
            'is_own': state['is_own'],
            'has_values': state['has_values'],
            'agent': state['agent'],
            'is_checked': state['is_checked'],
            'has_script': bool(profile['script'].strip()),
        },
        'params': [{**param, 'value': typed.get(param['key'], '')} for param in profile['params']],
        'inputs': inputs,
        'outputs': outputs,
        'warnings': warnings,
        'problems': result['problems'],
    }
