"""Where the power of a project goes, as a flow from its sources through its rails to its parts and to heat.

It is the power budget again, in watts: each rail takes power from the one that feeds it, passes some on to the parts
and rails after it, and loses the rest in its regulator. The figures come from the same functions as the budget, so
they add up to the same currents.
"""

from decimal import Decimal

from .power import ZERO, feeding_order, input_current, list_loads, load_currents, number
from .project_power import evaluate_project

MODES = ('active', 'average')
# What is lost in the regulators. It has no rail of its own.
HEAT = 'heat'


def rail_node(rail_id):
    return f'rail:{rail_id}'


def part_node(line_id):
    return f'part:{line_id}'


def power_flow(project_id, mode='active'):
    """Return the nodes and links of the flow. A link carries watts, and the current that flows in it.

    With mode active, every part draws what it draws while it is active, as for the limits of the rails. With average,
    what it draws on average, as for the battery life.
    """
    if mode not in MODES:
        raise ValueError(f'The mode is {" or ".join(MODES)}.')
    power = evaluate_project(project_id)
    if power['circle']:
        return {'mode': mode, 'nodes': [], 'links': [], 'problem': 'Some rails feed each other in a circle.'}
    rails = power['rails']
    by_id = {rail['id']: rail for rail in rails}
    names = {row['line_id']: describe_part(row) for row in list_loads(project_id)}
    current = {rail['id']: ZERO for rail in rails}
    links = []
    drawn = {}
    for load in power['loads']:
        rail = by_id.get(load['rail_id'])
        if rail is None:
            continue
        most, usual = load_currents(load)
        amps = most if mode == 'active' else usual
        if amps <= 0:
            continue
        current[rail['id']] += amps
        key = (rail['id'], load['line_id'])
        drawn[key] = drawn.get(key, ZERO) + amps
    for (rail_id, line_id), amps in drawn.items():
        volts = number(by_id[rail_id]['voltage_v'])
        links.append(link(rail_node(rail_id), part_node(line_id), amps * volts, amps))
    heat = {}
    for rail in feeding_order(rails):
        if rail['fed_by'] is None or rail['fed_by'] not in by_id:
            continue
        volts_in = number(by_id[rail['fed_by']]['voltage_v'])
        taken = input_current(rail, volts_in, current[rail['id']]) if volts_in else ZERO
        current[rail['fed_by']] += taken
        if taken > 0:
            links.append(link(rail_node(rail['fed_by']), rail_node(rail['id']), taken * volts_in, taken))
        lost = taken * volts_in - current[rail['id']] * number(rail['voltage_v'])
        if lost > 0:
            heat[rail['id']] = lost
            links.append(link(rail_node(rail['id']), HEAT, lost, None))
    makers = {rail['id']: names.get(rail['line_id']) for rail in rails if rail['line_id']}
    nodes = [
        {
            'id': rail_node(rail['id']),
            'kind': 'source' if rail['fed_by'] is None else 'rail',
            'label': rail['name'],
            'detail': makers.get(rail['id']),
            'voltage_v': float(number(rail['voltage_v'])),
            'current_a': float(current[rail['id']]),
            'power_w': float(current[rail['id']] * number(rail['voltage_v']) + heat.get(rail['id'], ZERO)),
            'rail_id': rail['id'],
        }
        for rail in rails
    ]
    for line_id in sorted({line_id for _rail, line_id in drawn}):
        watts = sum(
            (amps * number(by_id[rail_id]['voltage_v']) for (rail_id, line), amps in drawn.items() if line == line_id),
            ZERO,
        )
        nodes.append(
            {
                'id': part_node(line_id),
                'kind': 'part',
                'label': names.get(line_id, ''),
                'detail': None,
                'voltage_v': None,
                'current_a': float(sum((a for (_r, line), a in drawn.items() if line == line_id), ZERO)),
                'power_w': float(watts),
                'line_id': line_id,
            }
        )
    if heat:
        lost = sum(heat.values(), ZERO)
        nodes.append(
            {
                'id': HEAT,
                'kind': 'heat',
                'label': 'Heat in the regulators',
                'detail': None,
                'voltage_v': None,
                'current_a': None,
                'power_w': float(lost),
            }
        )
    # A rail that nothing draws from shows no flow, unless it is a source, which tells where the power starts.
    used = {node for row in links for node in (row['source'], row['target'])}
    nodes = [node for node in nodes if node['id'] in used or node['kind'] == 'source']
    total = sum((Decimal(str(node['power_w'])) for node in nodes if node['kind'] == 'source'), ZERO)
    delivered = sum((Decimal(str(node['power_w'])) for node in nodes if node['kind'] == 'part'), ZERO)
    return {
        'mode': mode,
        'nodes': nodes,
        'links': links,
        'total_w': float(total),
        'delivered_w': float(delivered),
        'heat_w': float(sum(heat.values(), ZERO)),
        # Below 100 % where power is lost on the way.
        'efficiency_percent': float(delivered / total * 100) if total else None,
        'problem': None if power['is_steady'] else 'Some formulas never settle, so these numbers are not right.',
    }


def describe_part(row):
    """Return the name of a line of a project, with its number of pieces."""
    return f'{row["part_number"]} × {row["pieces"]}' if row['pieces'] > 1 else row['part_number']


def link(source, target, watts, amps):
    return {
        'source': source,
        'target': target,
        'power_w': float(watts),
        'current_a': None if amps is None else float(amps),
    }
