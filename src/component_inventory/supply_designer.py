"""The supply designer: ways to make the voltages of a project from its power source.

Every voltage that is needed is made by one regulator, which takes its power from the source or from another voltage.
The designer tries which regulator to use for each and what to feed it from, and keeps the design that is best by each
of a few goals, such as the least heat or the fewest parts to buy. The user's own regulators come from the inventory,
others from regulator_catalog.py.

The search adds up the currents with plain numbers. The figures that are shown come from power.py, so that they are the
same as in the power budget of the project.
"""

import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from typing import NamedTuple

from .part_data import kind_of, load_values
from .part_profiles import part_profile, project_profile
from .parts import find_by_part_number, find_components
from .power import power_budget
from .profiles import evaluate, is_formula, number_text
from .project_power import USUAL_DROPOUT
from .regulator_catalog import BOOST, BUCK, BUCK_BOOST, KNOWN

SOURCE = -1
MAX_NEEDS = 8
# A linear regulator in a small package gets too hot with much more than this, without a lot of copper around it.
HOT_W = 1.0
NEARLY_FULL = 80
# Voltages that are worth making only to feed other regulators.
STEPS_BETWEEN = (3.3, 5.0, 12.0)
# How many regulators of each group are tried for a voltage, by each of the ways to rank them.
TRIED = 2
SWEEPS = 12
# The part of the switch current of a boost converter that counts on average. The rest is ripple.
USABLE_SWITCH = 0.8
CLOSE = 1e-6
# A regulator that gives more than this share of what it can leaves no room.
TIGHT = 0.9
GOALS = {
    'balanced': ('Recommended', 'Weighs losses against parts to buy, and avoids regulators that get hot.'),
    'cool': ('Least heat', 'Loses the least with everything active.'),
    'battery': ('Longest battery life', 'Loses the least on average.'),
    'own': ('Your own parts first', 'Buys as few regulators as possible.'),
    'linear': ('Simplest circuit', 'Uses linear regulators where it can, which need no inductor.'),
    'quiet': ('Least noise', 'Each voltage comes from a linear regulator where it can, for audio, sensors and radio.'),
}


class Need(NamedTuple):
    """A voltage that the project needs."""

    voltage: float
    current: float
    average: float
    name: str = ''


class Source(NamedTuple):
    voltage: float
    min_v: float
    max_v: float
    max_a: float | None = None
    battery_mah: float | None = None
    usable_percent: float = 100


class Regulator(NamedTuple):
    """A regulator that makes one voltage from one other here."""

    part_number: str
    description: str
    topology: str
    # The lowest input it works with here.
    needs_v: float
    max_a: float | None
    efficiency: float
    own_a: float
    own_average_a: float
    component_id: str | None = None
    module_id: int | None = None
    # None for one that has to be bought.
    stock: int | None = None
    location: str | None = None
    notes: tuple = ()
    # Its parameter that sets the output voltage.
    param: str = ''
    # Whether its efficiency is a guess.
    is_guess: bool = False
    # Whether its own values make the rail in a project.
    makes_rail: bool = False

    @property
    def kind(self):
        return 'linear' if self.topology == 'linear' else 'switching'

    @property
    def key(self):
        return self.component_id or self.module_id or self.part_number


class Own(NamedTuple):
    """A regulator of the user, before it is known what it makes here."""

    component: dict | None
    module: dict | None
    found: dict


def own_regulators(module_ids=()):
    """Return the regulators in stock and the projects that can be one, and those that lack values for that."""
    values = load_values()
    usable, incomplete = [], []
    components = find_components({})[0]
    for component in components:
        rows = values.get(component['id'], {})
        if component['component_type'] != 'Others':
            continue
        found = part_profile(component, rows)
        if regulator_output(found['profile']):
            usable.append(Own(component, None, found))
        elif kind_of(component, rows) == 'regulator' and component['quantity'] and not known_as(component):
            incomplete.append(component['id'])
    for module in module_ids:
        found = project_profile(module['id'])
        if regulator_output(found['profile']):
            usable.append(Own(None, module, found))
    return usable, incomplete, components


def known_as(component):
    """Return what the catalog knows about a part of the inventory, or None."""
    return next((known for known in KNOWN if find_by_part_number([component], known.part_number)), None)


def regulator_output(profile):
    """Return the output of a part that is nothing but a regulator with one input and one output, or None."""
    if len(profile['outputs']) != 1 or len(profile['inputs']) != 1:
        return None
    [output] = profile['outputs']
    is_known = output['kind'] in ('linear', 'switching') and output['voltage']
    return output if is_known else None


def voltage_param(output, profile):
    """Return the parameter that is the output voltage of an adjustable regulator, or None."""
    match = re.fullmatch(r'=\s*params\.(\w+)\s*', output['voltage'])
    return next(
        (row for row in profile['params'] if match and row['key'] == match[1] and row['kind'] == 'number'), None
    )


def read_topology(words, output_v, input_min_v, input_max_v):
    """Return what kind of switching regulator this is by its description or its voltages, or nothing."""
    words = words.casefold()
    if re.search(r'buck[ /-]?boost|step-?up/(step-?)?down|sepic', words):
        return BUCK_BOOST
    if re.search(r'\bbuck\b|step-?down', words):
        return BUCK
    if re.search(r'\bboost\b|step-?up', words):
        return BOOST
    if input_min_v and input_min_v > output_v:
        return BUCK
    return BOOST if input_max_v and input_max_v < output_v else ''


class Designer:
    def __init__(self, source, needs, usable, components):
        self.source = source
        self.needs = needs
        self.usable = usable
        in_use = {own.component['id'] for own in usable if own.component}
        self.known = []
        for known in KNOWN:
            [same, *_others] = find_by_part_number(components, known.part_number) or [None]
            if same is None or same['id'] not in in_use:
                self.known.append((known, same))
        self.cache = {}

    def range_of(self, nodes, index):
        if index == SOURCE:
            return self.source.voltage, self.source.min_v, self.source.max_v
        volts = nodes[index].voltage
        return volts, volts, volts

    # Which regulators can make a voltage from another one.

    def options(self, need, feed):
        """Return the regulators worth trying, the best first. feed has the usual, lowest and highest input voltage."""
        key = need, feed
        if key not in self.cache:
            found = [self.fit_own(own, need, feed) for own in self.usable]
            found += [self.fit_known(known, same, need, feed) for known, same in self.known]
            self.cache[key] = shortlist([row for row in found if row], need, feed[0])
        return self.cache[key]

    def is_range_fine(self, needs_v, max_v, feed):
        """Tell whether a regulator works with what feeds it. One on a battery may stop before it is empty."""
        usual, lowest, highest = feed
        is_battery = feed == self.range_of((), SOURCE) and self.source.battery_mah
        return needs_v <= (usual if is_battery else lowest) + CLOSE and (max_v is None or highest <= max_v + CLOSE)

    def fit_known(self, known, same, need, feed):
        volts = need.voltage
        if not known.output_min_v - CLOSE <= volts <= known.output_max_v + CLOSE:
            return None
        needs_v = known.input_min_v
        if known.topology in ('linear', BUCK):
            needs_v = max(needs_v, volts + known.headroom_v)
        if known.topology == BOOST and feed[2] >= volts:
            return None
        if not self.is_range_fine(needs_v, known.input_max_v, feed):
            return None
        most = known.max_a
        if known.max_switch_a:
            lowest = max(feed[1], needs_v)
            most = min(most, known.max_switch_a * USABLE_SWITCH * lowest * known.efficiency / 100 / volts)
        stock = same['quantity'] if same else 0
        return Regulator(
            known.part_number,
            known.description,
            known.topology,
            needs_v,
            most,
            known.efficiency,
            known.own_a,
            known.own_a,
            component_id=same['id'] if same else None,
            stock=stock or None,
            location=same['location'] if same else None,
            is_guess=known.topology != 'linear',
        )

    def fit_own(self, own, need, feed):
        profile, values = own.found['profile'], own.found['values']
        volts = need.voltage
        output = regulator_output(profile)
        param = voltage_param(output, profile)
        if param is None and is_formula(output['voltage']):
            # Its voltage depends on something that only the project can tell.
            return None
        if param and not values.get('output_min_v', 0) - CLOSE <= volts <= values.get('output_max_v', 1e9) + CLOSE:
            return None
        [row] = profile['inputs']
        name = own.component['id'] if own.component else own.module['name']
        words = own.component['description'] or '' if own.component else own.module['description']
        result = evaluate(
            profile,
            {
                'params': {param['key']: f'{number_text(volts)} V'} if param else {},
                'inputs': {row['key']: {'voltage': feed[0], 'rail': 'input'}},
                'outputs': {
                    output['key']: {'current': need.current, 'average': need.average, 'voltage': volts, 'rail': ''}
                },
                'values': values,
                'pieces': 1,
                'part': {'id': name, 'description': words},
            },
        )
        taken, given = result['inputs'][row['key']], result['outputs'][output['key']]
        if result['problems'] or given['voltage'] is None or abs(given['voltage'] - volts) > CLOSE:
            return None
        notes = []
        lowest, highest = taken['min_v'] or 0, taken['max_v']
        topology = 'linear'
        if output['kind'] == 'switching':
            category = (own.component['category'] or '') if own.component else ''
            topology = read_topology(f'{words} {category}', volts, lowest, highest)
        if not topology:
            topology = BUCK if feed[1] > volts else BOOST
            way = 'down' if topology == BUCK else 'up'
            notes.append(f'Check that it can step {way}, which its details do not say.')
        if topology == BOOST and feed[2] >= volts:
            return None
        if topology in ('linear', BUCK):
            # The lowest input voltage of a fixed linear regulator has its dropout in it already.
            has_dropout = topology == 'linear' and not param and lowest > volts
            lowest = max(lowest, volts + (0 if has_dropout else USUAL_DROPOUT))
        if not self.is_range_fine(lowest, highest, feed):
            return None
        if highest is None:
            notes.append('Its highest input voltage is not filled in, so check it.')
        if given['max_current'] is None:
            notes.append('Its highest output current is not filled in, so check it.')
        active = taken['current'] or 0
        share = 1 if taken['active_percent'] is None else taken['active_percent'] / 100
        own_a = given['own_current'] or 0
        if not own_a and not active:
            notes.append('The current it uses itself is not filled in, so it may lose more than shown.')
        return Regulator(
            name,
            words,
            topology,
            lowest,
            given['max_current'],
            given['efficiency'] or 100 if topology != 'linear' else 100,
            own_a + active,
            own_a + active * share + (taken['sleep_current'] or 0) * (1 - share),
            component_id=own.component['id'] if own.component else None,
            module_id=own.module['id'] if own.module else None,
            stock=(own.component['quantity'] or None) if own.component else 1000,
            location=own.component['location'] if own.component else None,
            notes=tuple(notes),
            param=param['key'] if param else '',
            is_guess=topology != 'linear' and not own.found['is_own'] and 'efficiency_percent' not in values,
            makes_rail=True,
        )

    # Trying what feeds what.

    def choices(self, nodes, index):
        """Return every way to make a voltage, as (what feeds it, regulator). None is a direct connection."""
        need = nodes[index]
        found = []
        if abs(need.voltage - self.source.voltage) < CLOSE and need.name != 'between':
            return [(SOURCE, None)]
        for feeder in (SOURCE, *range(len(nodes))):
            # Stepping up from a voltage that was stepped down before only loses power.
            is_detour = feeder != SOURCE and nodes[feeder].voltage < need.voltage <= self.source.voltage
            if feeder != index and not is_detour:
                found += [(feeder, option) for option in self.options(need, self.range_of(nodes, feeder))]
        return found

    def measure(self, nodes, design):
        """Return the figures of a design that the goals compare."""
        source = self.source
        missing = sum(1 for index, row in enumerate(design) if row is None and nodes[index].name != 'between')
        used = [index for index, row in enumerate(design) if row is not None]
        children = {}
        for index in used:
            children.setdefault(design[index][0], []).append(index)
        used = [index for index in used if nodes[index].name != 'between' or index in children]
        order, waiting = [], [index for index in children.get(SOURCE, ()) if index in used]
        while waiting:
            index = waiting.pop()
            order.append(index)
            waiting += children.get(index, ())
        if len(order) != len(used):
            # Some feed each other in a circle, or are fed by a voltage that nothing makes.
            return None
        fed = [design[index][1] for index in children.get(SOURCE, ()) if index in used and design[index][1]]
        lowest = max([source.min_v, *(regulator.needs_v for regulator in fed)])
        worst, _drawn = self.add_up(nodes, design, order, min(lowest, source.voltage), 'current', 'own_a')
        active, drawn = self.add_up(nodes, design, order, source.voltage, 'current', 'own_a')
        average, _drawn = self.add_up(nodes, design, order, source.voltage, 'average', 'own_average_a')
        over = max(worst / source.max_a - 1, 0) if source.max_a else 0
        hot = noisy = tight = 0
        regulators = []
        for index in order:
            feeder, regulator = design[index]
            if regulator is None:
                continue
            regulators.append(regulator)
            if regulator.max_a:
                over += max(drawn[index] / regulator.max_a - 1, 0)
                tight += drawn[index] / regulator.max_a > TIGHT
            if regulator.kind == 'switching':
                noisy += nodes[index].name != 'between' and index not in children
            else:
                hot += max((self.range_of(nodes, feeder)[0] - nodes[index].voltage) * drawn[index] - HOT_W, 0)
        used_pieces = Counter(regulator.key for regulator in regulators)
        stock = {regulator.key: regulator.stock or 0 for regulator in regulators}
        buys = sum(max(count - stock[key], 0) for key, count in used_pieces.items())
        delivered = sum(node.voltage * node.current for node in nodes)
        useful = sum(node.voltage * node.average for node in nodes)
        spent = average * source.voltage
        return {
            'order': order,
            'missing': missing,
            # Without the last digits, so that a full regulator does not count as an overloaded one.
            'over': over if over > CLOSE else 0,
            'tight': tight,
            'heat': active * source.voltage - delivered,
            'spent': spent / self.charge_used(lowest),
            'lost': 1 - useful / spent if spent else 0,
            'buys': buys,
            'hot': hot,
            'switching': sum(regulator.kind == 'switching' for regulator in regulators),
            'noisy': noisy,
            'regulators': len(regulators),
            'lowest': lowest,
            'average': average,
            'worst': worst,
        }

    def add_up(self, nodes, design, order, source_v, name, own):
        """Return what the source gives with this voltage, and what is drawn from each of the voltages."""
        drawn = [getattr(node, name) for node in nodes]
        total = 0
        for index in reversed(order):
            feeder, regulator = design[index]
            taken = drawn[index]
            if regulator is not None:
                if regulator.kind == 'switching':
                    volts = source_v if feeder == SOURCE else nodes[feeder].voltage
                    taken = nodes[index].voltage * taken / (volts * regulator.efficiency / 100)
                taken += getattr(regulator, own)
            if feeder == SOURCE:
                total += taken
            else:
                drawn[feeder] += taken
        return total, drawn

    def charge_used(self, lowest):
        """Return the share of a battery that is used until its voltage is too low, if it falls evenly."""
        source = self.source
        if not source.battery_mah or lowest <= source.min_v or source.max_v <= source.min_v:
            return 1
        return max((source.max_v - lowest) / (source.max_v - source.min_v), 0.01)

    def score(self, goal, nodes, design):
        found = self.measure(nodes, design)
        if found is None:
            return (float('inf'),)
        heat, buys, regulators = round(found['heat'], 7), found['buys'], found['regulators']
        hot, spent = round(found['hot'], 6), round(found['spent'], 10)
        first = found['missing'], round(found['over'], 6)
        if goal == 'own':
            return *first, buys, found['tight'], hot, heat, regulators
        first = *first, found['tight']
        if goal == 'cool':
            return *first, heat, buys, regulators
        if goal == 'battery':
            return *first, spent, buys, regulators
        if goal == 'linear':
            return *first, hot, found['switching'], buys, heat, regulators
        if goal == 'quiet':
            return *first, hot, found['noisy'], buys, heat, regulators
        # Losing a tenth of the power is worth about as much as buying one regulator, and a watt as much as ten.
        unused = 1 - 1 / max(found['spent'] / (found['average'] * self.source.voltage), 1) if found['average'] else 0
        return *first, hot, round(found['lost'] + unused + found['heat'] + 0.1 * buys + 0.02 * regulators, 6)

    def improve(self, goal, nodes, design, choices):
        """Change one voltage at a time to what is best for the goal, until nothing gets better."""
        best = self.score(goal, nodes, design)
        for _sweep in range(SWEEPS):
            before = best
            for index in range(len(nodes)):
                kept = design[index]
                for choice in choices[index]:
                    design[index] = choice
                    score = self.score(goal, nodes, design)
                    if score < best:
                        best, kept = score, choice
                design[index] = kept
            if best == before:
                break
        return best, design

    def search(self, goal):
        """Return the best design for a goal, as its score, the voltages and how each is made."""
        lowest = min(need.voltage for need in self.needs)
        highest = max(self.source.voltage, *(need.voltage for need in self.needs))
        taken = {self.source.voltage, *(need.voltage for need in self.needs)}
        between = [volts for volts in STEPS_BETWEEN if lowest < volts < highest and volts not in taken]
        found = []
        for extra in (None, *between):
            nodes = [*self.needs, *([Need(extra, 0, 0, 'between')] if extra else [])]
            choices = [self.choices(nodes, index) for index in range(len(nodes))]
            for start in ('source', 'chain'):
                design = [self.first_choice(nodes, index, choices[index], start) for index in range(len(nodes))]
                if self.measure(nodes, design) is None:
                    design = [next((row for row in rows if row[0] == SOURCE), None) for rows in choices]
                found.append((*self.improve(goal, nodes, design, choices), nodes))
        score, design, nodes = min(found, key=lambda row: row[0])
        return score, nodes, design

    def first_choice(self, nodes, index, choices, start):
        if start == 'source':
            return next((row for row in choices if row[0] == SOURCE), None)
        # Each from the next higher voltage, so that every step is small.
        above = [row for row in choices if self.range_of(nodes, row[0])[0] > nodes[index].voltage]
        return min(above, key=lambda row: self.range_of(nodes, row[0])[0], default=choices[0] if choices else None)


def shortlist(options, need, volts):
    """Return the regulators that can be best for some goal: a few of each kind, owned or not."""

    def loss(option):
        if option.kind == 'switching':
            return need.voltage * need.current * (100 / option.efficiency - 1) + option.own_a * volts
        return (volts - need.voltage) * need.current + option.own_a * volts

    rankings = (
        loss,
        lambda option: option.own_average_a,
        lambda option: -(option.max_a if option.max_a is not None else 0.1),
        lambda option: (option.needs_v, loss(option)),
        lambda option: (len(option.notes), loss(option)),
    )
    # One that is too small for its own voltage alone never helps.
    options = [row for row in options if row.max_a is None or row.max_a >= need.current * (1 - CLOSE)]
    chosen = {}
    for is_owned in (True, False):
        for kind in ('linear', 'switching'):
            group = [option for option in options if bool(option.stock) == is_owned and option.kind == kind]
            for rank in rankings:
                for option in sorted(group, key=rank)[:TRIED]:
                    chosen.setdefault(option.key, option)
    return sorted(chosen.values(), key=lambda option: (not option.stock, loss(option)))


def design_supply(source, needs, modules=()):
    """Return the designs for a source and the voltages it must make, the recommended one first, and what stands in the
    way of others."""
    usable, incomplete, components = own_regulators(modules)
    designer = Designer(source, needs, usable, components)
    problems = []
    nothing = [
        need
        for index, need in enumerate(needs)
        if not designer.choices(list(needs), index) and not can_step(designer, need)
    ]
    for need in nothing:
        problems.append(
            f'No regulator here makes {show_volts(need.voltage)} with {need.current:g} A from this source. '
            'Try more than one voltage, less current or another source.'
        )
    designs = []
    if not nothing:
        has_own = any(own.component is None or own.component['quantity'] for own in usable) or any(
            same and same['quantity'] for _known, same in designer.known
        )
        for goal in GOALS:
            if (goal == 'battery' and not source.battery_mah) or (goal == 'own' and not has_own):
                continue
            score, nodes, design = designer.search(goal)
            if score[0]:
                continue
            shown = describe(designer, nodes, design)
            if goal == 'own' and not shown['own']:
                continue
            same = next((row for row in designs if row['key'] == shown['key']), None)
            if same:
                same['goals'].append(goal)
            elif not (score[1] and designs):
                # One that asks for too much is only shown when there is no other.
                designs.append({**shown, 'goals': [goal]})
        if not designs:
            problems.append('No combination of regulators makes all of these voltages from this source.')
    designs = [row for row in designs if not row['is_over']] or designs[:1]
    return {'designs': designs, 'problems': problems, 'incomplete': incomplete}


def can_step(designer, need):
    """Tell whether a voltage can be made from one in between."""
    steps = [Need(volts, 0, 0, 'between') for volts in STEPS_BETWEEN if abs(volts - need.voltage) > CLOSE]
    return any(
        designer.options(need, designer.range_of([step], 0)) and designer.options(step, designer.range_of([], SOURCE))
        for step in steps
    )


def show_volts(volts):
    return f'{number_text(volts)} V'


def describe(designer, nodes, design):
    """Return a design with the figures of the power budget."""
    source = designer.source
    found = designer.measure(nodes, design)
    text = number_text
    rails = [
        {
            'id': SOURCE,
            'kind': 'source',
            'fed_by': None,
            'voltage_v': text(source.voltage),
            'max_current_a': text(source.max_a),
            'own_current_a': None,
            'efficiency_percent': None,
            'battery_mah': text(source.battery_mah),
            'usable_percent': text(source.usable_percent * designer.charge_used(found['lowest'])),
        }
    ]
    loads = []
    for index in found['order']:
        feeder, regulator = design[index]
        need = nodes[index]
        on = SOURCE if regulator is None else index
        share = need.average / need.current * 100 if need.current else 100
        loads.append(
            {'rail_id': on, 'pieces': 1, 'current_a': text(need.current), 'sleep_current_a': None}
            | {'active_percent': repr(share)}
        )
        if regulator is None:
            continue
        rails.append(
            {
                'id': index,
                'kind': regulator.kind,
                'fed_by': feeder,
                'voltage_v': text(need.voltage),
                'max_current_a': text(regulator.max_a),
                'own_current_a': None,
                'efficiency_percent': text(regulator.efficiency) if regulator.kind == 'switching' else None,
                'battery_mah': None,
                'usable_percent': None,
            }
        )
        if regulator.own_a:
            # As a part on the rail that feeds it, because it can use less while the project sleeps.
            loads.append(
                {'rail_id': feeder, 'pieces': 1, 'current_a': text(regulator.own_a), 'sleep_current_a': None}
                | {'active_percent': repr(regulator.own_average_a / regulator.own_a * 100)}
            )
    figures, hours = power_budget(rails, loads)
    total = figures[SOURCE]['power_w']
    delivered = sum(Decimal(text(node.voltage)) * Decimal(text(node.current)) for node in nodes)
    left = Counter()
    shown = []
    for index in found['order']:
        feeder, regulator = design[index]
        need = nodes[index]
        row = {
            'node': index,
            'need': index if index < len(designer.needs) else None,
            'fed_by': None if feeder == SOURCE else feeder,
            'voltage_v': need.voltage,
            'regulator': None,
        }
        if regulator is None:
            is_varying = source.max_v - source.min_v > 0.1 * source.voltage
            row |= {'current_a': need.current, 'heat_w': 0, 'percent': None, 'limit_a': None}
            row['notes'] = (
                [f'Straight from the source, so it gets {source.min_v:g} to {source.max_v:g} V.'] if is_varying else []
            )
            shown.append(row)
            continue
        figure = figures[index]
        volts = source.voltage if feeder == SOURCE else nodes[feeder].voltage
        heat = float(figure['heat_w']) + regulator.own_a * volts
        left[regulator.key] += 1
        is_own = left[regulator.key] <= (regulator.stock or 0)
        notes = list(regulator.notes)
        is_hot = regulator.kind == 'linear' and heat > HOT_W
        if is_hot:
            notes.insert(0, f'{heat:.2g} W is a lot for a linear regulator. It needs plenty of copper or a heat sink.')
        if feeder == SOURCE and source.battery_mah and regulator.needs_v > source.min_v + CLOSE:
            notes.insert(0, f'It stops when the battery is down to {regulator.needs_v:.3g} V, before it is empty.')
        percent = None if figure['percent'] is None else float(figure['percent'])
        # What the regulator can give by itself. The limit of the source is checked for the whole design.
        if regulator.max_a:
            percent = float(figure['current_a']) / regulator.max_a * 100
        if percent is not None and percent >= NEARLY_FULL:
            notes.append(f'It has to give {percent:.0f}% of what it can.')
        row |= {
            'current_a': float(figure['current_a']),
            'limit_a': regulator.max_a,
            'percent': percent,
            'heat_w': heat,
            'is_hot': is_hot,
            'notes': notes,
            'regulator': {
                'part_number': regulator.part_number,
                'description': regulator.description,
                'component_id': regulator.component_id,
                'module_id': regulator.module_id,
                'topology': regulator.topology,
                'efficiency_percent': regulator.efficiency if regulator.kind == 'switching' else None,
                'is_guess': regulator.is_guess,
                'own_current_a': regulator.own_a,
                'is_own': is_own,
                'stock': None if regulator.module_id else regulator.stock or 0,
                'location': regulator.location,
                'param': regulator.param,
                'makes_rail': regulator.makes_rail,
            },
        }
        shown.append(row)
    is_source_over = source.max_a is not None and found['worst'] > source.max_a * (1 + CLOSE)
    notes = []
    if is_source_over:
        notes.append(f'The source has to give up to {found["worst"]:.3g} A, and it can give {source.max_a:g} A.')
    buy = Counter(
        row['regulator']['part_number'] for row in shown if row['regulator'] and not row['regulator']['is_own']
    )
    names = '|'.join(
        f'{row["node"]}:{row["fed_by"]}:{row["voltage_v"]}:{(row["regulator"] or {}).get("part_number")}'
        for row in sorted(shown, key=lambda row: row['node'])
    )
    return {
        'key': sha256(names.encode()).hexdigest()[:16],
        'rails': shown,
        'source_current_a': float(figures[SOURCE]['current_a']),
        'source_average_a': float(figures[SOURCE]['average_a']),
        'source_power_w': float(total),
        'heat_w': float(total - delivered),
        'efficiency_percent': float(delivered / total * 100) if total else None,
        'battery_hours': None if hours is None else float(hours),
        'to_buy': [{'part_number': name, 'quantity': count} for name, count in buy.items()],
        'own': sum(1 for row in shown if row['regulator'] and row['regulator']['is_own']),
        'is_over': bool(found['over']),
        'notes': notes,
    }
