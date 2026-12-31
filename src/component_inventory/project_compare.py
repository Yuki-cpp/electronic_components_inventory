"""Comparing two projects, such as two versions of a board: their parts, their power and what they cost.

Nothing says which project was copied from which, so everything is matched by what it is: a part by its number, a rail
by its name, and a part that took the place of another by its designators, or because it is the only new one of its
type.
"""

import math
import re
from collections import Counter, defaultdict

from .parts import find_components
from .plan import items_to_price, plan_projects
from .projects import list_projects, load_lines
from .refill import choose_suppliers, format_money, format_unit_price, round_money

# How a designator such as R4 is written, or a range such as R1–R4 or R1-4.
DESIGNATOR = re.compile(r'([A-Z]{1,4})(\d{1,4})(?:\s*(?:[-–—]|\.\.|to)\s*(?:\1)?(\d{1,4}))?(?![\w])', re.ASCII)
MAX_RANGE = 1000
# What tells the versions of a project apart at the end of its name: "(copy)", "v2", "rev B" or "1.1".
VERSION = re.compile(
    r'(?:\s*\(copy\)|[\s_.-]+(?:v|ver|version|rev|revision)?[\s.]*\d+(?:\.\d+)*|[\s_.-]+(?:rev|revision|version)[\s.]*[a-z])$'
)
# How much of their parts two projects share at least, for one to be suggested as a version of the other.
SHARED_AT_LEAST = 0.25
CHANGES = ('replaced', 'added', 'removed', 'quantity', 'same')


def compare_parts(first_id, second_id):
    """Return one row for each part that a unit of either project needs, with those that differ first.

    The parts of projects inside them count too, since a project can also take over the parts of another.
    """
    first, second = (list_parts(project_id) for project_id in (first_id, second_id))
    return pair_up(first, second)


def list_parts(project_id):
    """Return what one unit of a project needs, by what tells the parts apart."""
    types = {part['id']: type_of(part) for part in find_components({})[0]}
    notes = defaultdict(list)
    for line in load_lines().get(project_id, ()):
        if not line['module_id'] and line['note']:
            notes[part_key(line['component_id'], line['part_number'])].append(line['note'])
    return {
        (key := part_key(part['component_id'], part['part_number'])): {
            'component_id': part['component_id'],
            'part_number': part['part_number'],
            'description': part['description'] or '',
            'quantity': part['needed'],
            'missing': part['missing'],
            'note': ', '.join(notes[key]),
            'type': types.get(part['component_id'], ''),
        }
        for part in plan_projects([{'id': project_id}])['parts']
    }


def part_key(component_id, part_number):
    return component_id or f'#{part_number.casefold()}'


def type_of(component):
    """Return the type of a part, or nothing where it says too little to tell what replaces what."""
    kind = component['component_type']
    return (component['category'] or '') if kind == 'Others' else kind


def list_modules(project_id):
    """Return the projects that a project uses as parts."""
    found = {}
    for line in load_lines().get(project_id, ()):
        if line['module_id']:
            known = found.setdefault(
                f'project:{line["module_id"]}',
                {
                    'project_id': line['module_id'],
                    'part_number': line['module_name'],
                    'description': line['module_description'] or '',
                    'quantity': 0,
                    'note': '',
                    # One project that is used instead of another is most likely its next version.
                    'type': 'project',
                },
            )
            known['quantity'] += line['quantity']
            known['note'] = ', '.join(filter(None, (known['note'], line['note'])))
    return found


def compare_modules(first_id, second_id):
    return pair_up(list_modules(first_id), list_modules(second_id))


def pair_up(first, second):
    """Return the rows of a comparison: what is in both, what took the place of what, and what is only in one."""
    replaced = find_replaced(
        {key: part for key, part in first.items() if key not in second},
        {key: part for key, part in second.items() if key not in first},
    )
    rows = []
    for key, part in first.items():
        other = second.get(key) or second.get(replaced.get(key))
        if key in replaced:
            change = 'replaced'
        elif other is None:
            change = 'removed'
        else:
            change = 'same' if part['quantity'] == other['quantity'] else 'quantity'
        rows.append({'change': change, 'first': part, 'second': other})
    taken = set(replaced.values())
    rows += [
        {'change': 'added', 'first': None, 'second': part}
        for key, part in second.items()
        if key not in first and key not in taken
    ]
    rows.sort(key=lambda row: (CHANGES.index(row['change']), (row['first'] or row['second'])['part_number'].casefold()))
    return [{**row, **{side: without_type(row[side]) for side in ('first', 'second')}} for row in rows]


def without_type(part):
    return part and {key: value for key, value in part.items() if key != 'type'}


def find_replaced(removed, added):
    """Return which added part took the place of which removed one, as {removed key: added key}."""
    replaced = {}
    left = {key: designators(part['note']) for key, part in added.items()}
    for key, part in removed.items():
        own = designators(part['note'])
        shared = {other: len(own & theirs) for other, theirs in left.items() if own & theirs}
        if shared:
            replaced[key] = max(shared, key=shared.get)
            del left[replaced[key]]
    removed_types, added_types = defaultdict(list), defaultdict(list)
    for key, part in removed.items():
        if key not in replaced:
            removed_types[part['type']].append(key)
    for key in left:
        added_types[added[key]['type']].append(key)
    for name, keys in removed_types.items():
        others = added_types[name]
        if not name or len(keys) != 1 or len(others) != 1:
            continue
        # Two places on the board that both have their names are not the same place.
        if not (designators(removed[keys[0]]['note']) and designators(added[others[0]]['note'])):
            replaced[keys[0]] = others[0]
    return replaced


def designators(note):
    """Return the designators in a note, such as {'R1', 'R2', 'R3'} for "R1–R3"."""
    found = set()
    for letters, start, end in DESIGNATOR.findall(note):
        start, end = int(start), int(end or start)
        if start <= end < start + MAX_RANGE:
            found |= {f'{letters}{number}' for number in range(start, end + 1)}
    return found


def sum_up_power(power):
    """Return the figures of a whole power budget, as the API shows it. They are None where nothing is known."""
    rails, is_known = power['rails'], not power['problems']
    sources = [rail for rail in rails if rail['fed_by'] is None]
    figures = {
        'power_w': sum(rail['power_w'] for rail in sources),
        'average_w': sum(rail['average_a'] * float(rail['voltage_v']) for rail in sources),
        # Only a regulator that has a load turns power into heat.
        'heat_w': sum(max(rail['heat_w'] or 0, 0) for rail in rails),
    }
    return {
        **(figures if rails and is_known else dict.fromkeys(figures)),
        'battery_hours': power['battery_hours'] if is_known else None,
        'overloaded': [rail['name'] for rail in rails if rail['state'] == 'over'],
        'open_checks': len(power['checks']),
        'problems': power['problems'],
    }


def compare_rails(first, second):
    """Return the rails of two power budgets beside each other, in the order of the first."""
    left, pairs = list(second), []
    # The surest matches come first: a rail named "3.3 V" is that of the same name, not another one with 3.3 V.
    for same in (
        lambda one, other: one['name'].casefold() == other['name'].casefold(),
        lambda one, other: (
            (one['fed_by'] is None) == (other['fed_by'] is None)
            and float(one['voltage_v']) == float(other['voltage_v'])
        ),
    ):
        for one in first:
            if any(one is pair[0] for pair in pairs):
                continue
            if other := next((other for other in left if same(one, other)), None):
                pairs.append((one, other))
                left.remove(other)
    # The only source of each is its supply, even when a battery took the place of a USB socket.
    paired = [id(one) for one, _other in pairs]
    old = [rail for rail in first if id(rail) not in paired and rail['fed_by'] is None]
    new = [rail for rail in left if rail['fed_by'] is None]
    if len(old) == len(new) == 1:
        pairs.append((old[0], new[0]))
        left.remove(new[0])
    by_first = {id(one): other for one, other in pairs}
    rows = [(rail, by_first.get(id(rail))) for rail in first] + [(None, rail) for rail in left]
    described = [(describe_rail(one), describe_rail(other)) for one, other in rows]
    return [{'first': one, 'second': other, 'is_same': alike(one, other)} for one, other in described]


RAIL_FIGURES = ('current_a', 'average_a', 'limit_a', 'percent', 'heat_w', 'battery_hours')


def describe_rail(rail):
    if rail is None:
        return None
    return {key: rail[key] for key in ('name', 'kind', 'voltage_v', 'made_by', 'state', *RAIL_FIGURES)}


def alike(one, other):
    if one is None or other is None:
        return one is other
    return all(same_value(one[key], other[key]) for key in one)


def same_value(one, other):
    if isinstance(one, int | float) and isinstance(other, int | float):
        return math.isclose(one, other, rel_tol=1e-6)
    return one == other


def compare_draws(first, second, parts):
    """Return what the parts draw in two power budgets, with everything active and on average, in amperes.

    A part that took the place of another is beside it. Only what is on a rail counts, as in the budget.
    """
    place = {side_key(row['first']): side_key(row['second']) for row in parts if row['change'] == 'replaced'}
    one, other = add_up_draws(first), add_up_draws(second)
    rows, seen = [], set()
    for key, draw in one.items():
        match = key if key in other else place.get(key)
        seen.add(match)
        rows.append((draw, other.get(match)))
    rows += [(None, draw) for key, draw in other.items() if key not in seen]
    rows.sort(key=lambda row: -max(draw['active_a'] for draw in row if draw))
    return [{'first': one, 'second': other, 'is_same': alike(one, other)} for one, other in rows]


def side_key(side):
    if 'project_id' in side:
        return f'project:{side["project_id"]}'
    return part_key(side['component_id'], side['part_number'])


def add_up_draws(loads):
    found = {}
    for load in loads:
        active = average = 0
        for row in load['inputs']:
            if row['rail_id'] is None:
                continue
            draws = {name: float(value or 0) for name, value in row['effective'].items() if name != 'active_percent'}
            percent = row['effective']['active_percent']
            share = 1 if percent in (None, '') else float(percent) / 100
            active += draws['current_a'] * load['pieces']
            average += (draws['current_a'] * share + draws['sleep_current_a'] * (1 - share)) * load['pieces']
        if not active and not average:
            continue
        module = load['module_id']
        key = f'project:{module}' if module else part_key(load['component_id'], load['part_number'])
        draw = found.setdefault(key, {'part_number': load['part_number'], 'active_a': 0, 'average_a': 0})
        draw['active_a'] += active
        draw['average_a'] += average
    return found


def stem(name):
    """Return the name of a project without what tells its versions apart."""
    name = name.casefold().strip()
    while (shorter := VERSION.sub('', name).strip()) and shorter != name:
        name = shorter
    return name


def find_other_version(project_id):
    """Return the ID of the project that is most likely another version of this one, or None if none looks like it."""
    lines = load_lines()

    def parts_of(found):
        return {
            line['module_id'] or part_key(line['component_id'], line['part_number']) for line in lines.get(found, ())
        }

    projects = {row['id']: row['name'] for row in list_projects()}
    own, scores = parts_of(project_id), {}
    for other, name in projects.items():
        theirs = parts_of(other)
        shared = len(own & theirs) / len(own | theirs) if own | theirs else 0
        is_named_alike = stem(name) == stem(projects[project_id])
        if other != project_id and (is_named_alike or shared >= SHARED_AT_LEAST):
            scores[other] = shared + is_named_alike
    return max(scores, key=scores.get, default=None)


def items_of_both(first_id, second_id, units):
    """Return all parts of both projects to look up their prices, as if nothing were in stock, and how many of these
    belong to the first."""
    first, second = (
        items_to_price([{'id': project_id, 'units': units}], everything=True) for project_id in (first_id, second_id)
    )
    return first + second, len(first)


def compare_costs(items, count, prices):
    """Return what each of the two projects costs, with the price of each part where it is cheapest."""
    chosen, can_compare = choose_suppliers(items, prices)
    sides = []
    for start, end in ((0, count), (count, len(items))):
        totals, parts, unpriced = Counter(), {}, []
        for index in range(start, end):
            item, supplier = items[index], chosen[index]
            row = prices[supplier]['rows'][index] if supplier else None
            if not row or not row['offer']:
                unpriced.append(item['part_number'])
                continue
            currency, offer = prices[supplier]['currency'], row['offer']
            total = round_money(offer['total'], currency)
            totals[currency] += total
            component = item['component']
            parts[part_key(component and component['id'], item['part_number'])] = {
                'supplier': supplier,
                'total': format_money(total, currency),
                'unit': format_unit_price(offer['unit'], currency),
                'note': row['note'],
            }
        sides.append(
            {
                'total': ' + '.join(format_money(amount, currency) for currency, amount in totals.items()),
                'amount': float(next(iter(totals.values()))) if len(totals) == 1 else None,
                'priced': len(parts),
                'unpriced': unpriced,
                'parts': parts,
                'totals': totals,
            }
        )
    amounts = [side.pop('totals') for side in sides]
    currencies = {currency for totals in amounts for currency in totals}
    difference = None
    # Amounts in two currencies cannot be taken from each other, nor does a project without a price have a cost.
    if len(currencies) == 1 and all(amounts):
        [currency] = currencies
        amount = amounts[1][currency] - amounts[0][currency]
        difference = {'text': format_money(abs(amount), currency), 'amount': float(amount)}
    return {'first': sides[0], 'second': sides[1], 'difference': difference, 'can_compare': can_compare}
