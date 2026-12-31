"""Calculators for voltage dividers, LED resistors, RC filters, regulator feedback and the capacitors of a crystal.

They choose from the values in stock."""

import re
from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations_with_replacement, product
from math import log, pi, sqrt

from .parts import find_components
from .units import capacitance_input, decimal_text, format_value
from .values import PREFIXES

CALCULATORS = ('divider', 'led', 'filter', 'feedback', 'crystal')
MAX_RESULTS = 8
MAX_LEDS = 100
MAX_ERROR = 50
# The rating of the smallest common resistors, in watts.
NOTABLE_POWER = 0.05
# How many values on each side of the exact one are tried.
NEIGHBORS = 3
# An LED may get this much more than the wanted current. More would shorten its life.
LED_MARGIN = 1.02
E24 = (10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82, 91)
E12 = (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)
E6 = (10, 15, 22, 33, 47, 68)
NUMBER = r'\d+(?:[.,]\d+)?|[.,]\d+'
AMOUNT = re.compile(rf'({NUMBER})([a-z]?)', re.IGNORECASE)
# The letter takes the place of the decimal point, as in 4k7, 3V3 or 2R2.
INNER_LETTER = re.compile(r'(\d+)([a-z])(\d+)', re.IGNORECASE)
UNIT_NAMES = {'Ω': 'ohms?|r', 'V': 'v', 'A': 'a', 'Hz': 'hz', 'F': 'f', 'Ah': 'ah', '%': '%'}
SHOWN_PREFIXES = ((1e6, 'M'), (1e3, 'k'), (1, ''), (1e-3, 'm'), (1e-6, 'μ'), (1e-9, 'n'), (1e-12, 'p'))


@dataclass(frozen=True)
class Branch:
    """One place in the circuit: a single part, or two resistors that take its place."""

    values: tuple
    join: str = ''

    @property
    def total(self):
        return combine(self.values, self.join)


def combine(values, join):
    return 1 / sum(1 / value for value in values) if join == 'parallel' else sum(values)


class Choices:
    """The values to choose from, sorted, and the parts that have them. Without parts, there is no limit."""

    def __init__(self, parts_by_value, with_pairs=False):
        self.parts = parts_by_value
        self.singles = sort_branches(Branch((value,)) for value in parts_by_value)
        pairs = []
        if with_pairs:
            for values in combinations_with_replacement(sorted(parts_by_value), 2):
                if values[0] != values[1] or sum(part['quantity'] for part in parts_by_value[values[0]]) > 1:
                    pairs += [Branch(values, 'series'), Branch(values, 'parallel')]
        self.pairs = sort_branches(pairs)

    def near(self, ideal, singles_only=False):
        for keys, branches in (self.singles,) if singles_only else (self.singles, self.pairs):
            place = bisect_left(keys, ideal)
            yield from branches[max(0, place - NEIGHBORS) : place + NEIGHBORS]


def sort_branches(branches):
    branches = sorted(((branch.total, branch) for branch in branches), key=lambda item: (item[0], item[1].values))
    return [total for total, _branch in branches], [branch for _total, branch in branches]


def standard_values(series, first, last):
    """Return the values of an E series, from one power of ten to another, as if there were a part for each."""
    return {float(f'{digits}e{power - 1}'): None for power in range(first, last) for digits in series}


STANDARD_RESISTORS = Choices(standard_values(E24, 0, 7))
STANDARD_CAPACITORS = Choices(standard_values(E6, -11, -5))
CRYSTAL_CAPACITORS = Choices(standard_values(E12, -12, -9))


def stock_values(component_type, field, factor=1, size=''):
    """Return the parts in stock by their value. The size must be the same, if one was chosen."""
    found = {}
    for component in find_components({'component_type': component_type})[0]:
        if not component['quantity'] or not component[field] or Decimal(component[field]) <= 0:
            continue
        if size and (component['size_code'] or '').casefold() != size.casefold():
            continue
        found.setdefault(float(Decimal(component[field]) * Decimal(factor)), []).append(component)
    return found


@dataclass
class Circuit:
    """What a calculator looks for, and how to tell what a choice of parts gives."""

    # The names of the places in the circuit, such as R1.
    names: tuple
    unit: str
    target: float
    # Returns the output for the total value of each place.
    output: object
    # Returns the voltage across each place, or nothing where the power does not matter.
    voltages: object
    # Returns what else to show, as (label, text).
    details: object
    # Returns the possible choices from resistors and capacitors.
    candidates: object
    # Tells whether a choice is allowed, by its total values.
    fits: object
    # The value in the middle of what is allowed, to choose between equally exact ones.
    middle: float
    # The most the output may be.
    highest: float = float('inf')
    # The capacitors that can be bought for it.
    standard_capacitors: Choices = STANDARD_CAPACITORS

    def search(self, resistors, capacitors):
        """Return the best choices as (error in percent, branches), without looking at the ratings."""
        ranked = {}
        for branches in self.candidates(resistors, capacitors):
            totals = [branch.total for branch in branches]
            if branches in ranked or not self.fits(*totals):
                continue
            output = self.output(*totals)
            if output > self.highest:
                continue
            error = (output / self.target - 1) * 100
            pieces = sum(len(branch.values) for branch in branches)
            # Differences below 0.1% mean nothing with real parts, so fewer pieces come first.
            distance = abs(log(totals[0] / self.middle))
            ranked[branches] = (round(abs(error), 1), pieces, round(abs(error), 3), distance), error
        return [(error, branches) for branches, (_key, error) in sorted(ranked.items(), key=lambda item: item[1][0])]


def calculate(kind, form):
    """Return the best choices from the stock for what was entered, and what is wrong with it.

    With `solve`, it works out that value from the others instead, as solvers.solve does.
    """
    if form.get('solve', 'parts') not in ('', 'parts'):
        from .solvers import solve

        return {'target': None, 'results': [], 'better': None, **solve(kind, form)}
    errors = []
    size = form.get('size', '').strip()
    is_crystal = kind == 'crystal'
    circuit = READERS[kind](form, errors)
    sizes = list_stock_sizes('Capacitors' if is_crystal else 'Resistors')
    if errors:
        return {'errors': errors, 'target': None, 'results': [], 'problem': '', 'better': None, 'sizes': sizes}
    resistors = Choices(
        {} if is_crystal else stock_values('Resistors', 'resistance_ohm', size=size), form.get('pairs') == '1'
    )
    capacitors = Choices(
        stock_values('Capacitors', 'capacitance_pf', '1e-12', size if is_crystal else '')
        if kind in ('filter', 'crystal')
        else {}
    )
    results = []
    for error, branches in circuit.search(resistors, capacitors):
        places = choose_parts(circuit, branches, resistors, capacitors)
        # Something far off only helps if there is nothing better.
        if places and (abs(error) <= MAX_ERROR or not results):
            results.append(describe(circuit, error, branches, places))
            if len(results) == MAX_RESULTS:
                break
    problem = ''
    of_size = f' of size {size}' if size else ''
    if not (resistors.parts or is_crystal):
        problem = f'You have no resistors{of_size} in stock.'
    elif kind in ('filter', 'crystal') and not capacitors.parts:
        problem = f'You have no capacitors{of_size if is_crystal else ""} in stock.'
    elif not results and is_crystal:
        problem = 'You do not have two capacitors in stock with a value that suits this crystal.'
    elif not results:
        problem = 'Nothing in stock fits. Allow other resistances, sizes or two resistors in place of one.'
        if kind == 'led':
            problem = 'No resistor in stock keeps the current low enough and can take the power.'
    return {
        'errors': [],
        'target': circuit.target,
        'results': results,
        'problem': problem,
        'better': find_better(circuit, results, resistors.parts, capacitors.parts),
        'sizes': sizes,
    }


def list_stock_sizes(component_type):
    """Return the sizes of the parts of a type in stock."""
    parts = find_components({'component_type': component_type})[0]
    return sorted({part['size_code'] for part in parts if part['quantity'] and part['size_code']})


def is_capacitor(name):
    return name.startswith('C')


def find_better(circuit, results, resistors, capacitors):
    """Return the best choice from all E24 values, if it is clearly closer than what is in stock."""
    found = circuit.search(STANDARD_RESISTORS, circuit.standard_capacitors)
    if not found or (results and round(abs(found[0][0]), 1) >= round(abs(results[0]['error']), 1)):
        return None
    error, branches = found[0]
    totals = [branch.total for branch in branches]
    values = []
    for name, total, voltage in zip(circuit.names, totals, circuit.voltages(*totals), strict=True):
        is_known = total in (capacitors if is_capacitor(name) else resistors)
        power = 0 if is_capacitor(name) else voltage**2 / total
        values.append(
            {
                'name': name,
                'text': value_text(name, total),
                # Only worth a word if small resistors cannot take it.
                'power': show(power, 'W') if power >= NOTABLE_POWER else None,
                # What to look for at a supplier, for a value that is not in stock.
                'search': None if is_known else search_values(name, total),
            }
        )
    return {'error': error, 'output': show(circuit.output(*totals), circuit.unit), 'values': values}


def search_values(name, value):
    if is_capacitor(name):
        number, unit = capacitance_input(decimal_text(Decimal(repr(value)) * Decimal('1e12')))
        return {'component_type': 'Capacitors', 'capacitance': number, 'capacitance_unit': unit}
    return {'component_type': 'Resistors', 'resistance_ohm': decimal_text(Decimal(repr(value)))}


def choose_parts(circuit, branches, resistors, capacitors):
    """Return for each piece its power and the parts that can be used, or None if the stock has not enough."""
    voltages = circuit.voltages(*(branch.total for branch in branches))
    places = []
    by_value = {}
    for name, branch, voltage in zip(circuit.names, branches, voltages, strict=True):
        pieces = []
        for value in branch.values:
            if is_capacitor(name):
                power, usable = None, capacitors.parts[value]
                by_value.setdefault((name[0], value), []).append((0, sum(part['quantity'] for part in usable)))
            else:
                share = voltage if branch.join == 'parallel' else voltage * value / branch.total
                power = share**2 / value
                usable = [
                    part for part in resistors.parts[value] if not part['power_w'] or float(part['power_w']) >= power
                ]
                by_value.setdefault((name[0], value), []).append((power, sum(part['quantity'] for part in usable)))
            if not usable:
                return None
            # A part with a known rating first, and then the one with the most pieces.
            field = 'voltage_v' if is_capacitor(name) else 'power_w'
            pieces.append((power, sorted(usable, key=lambda part: (not part[field], -part['quantity']))))
        places.append(pieces)
    # What can take more power can also take less, so it is enough to count from the highest power down.
    for uses in by_value.values():
        uses.sort(reverse=True)
        if any(available < number for number, (_power, available) in enumerate(uses, 1)):
            return None
    return places


def describe(circuit, error, branches, places):
    totals = [branch.total for branch in branches]
    output = circuit.output(*totals)
    limits = find_range(circuit, branches, places)
    return {
        'output': show(output, circuit.unit),
        'value': output,
        'error': error,
        'range': limits and [show(limit, circuit.unit) for limit in limits],
        'value_range': limits,
        'details': circuit.details(*totals),
        'branches': [
            {
                'name': name,
                'text': branch_text(name, branch),
                'join': branch.join,
                'pieces': [
                    {
                        'text': value_text(name, value),
                        'power': None if power is None else show(power, 'W'),
                        'is_unchecked': power is not None and not parts[0]['power_w'],
                        'parts': parts,
                    }
                    for value, (power, parts) in zip(branch.values, pieces, strict=True)
                ],
            }
            for name, branch, pieces in zip(circuit.names, branches, places, strict=True)
        ],
    }


def find_range(circuit, branches, places):
    """Return the lowest and highest output with the tolerances of the parts, or None if one is not known."""
    tolerances = [parts[0]['tolerance_percent'] for pieces in places for _power, parts in pieces]
    if not all(tolerances):
        return None
    outputs = []
    for signs in product((-1, 1), repeat=len(tolerances)):
        # A tolerance of 100% or more would make a part vanish.
        factors = iter([max(0.01, 1 + s * float(t) / 100) for s, t in zip(signs, tolerances, strict=True)])
        outputs.append(
            circuit.output(*(combine([value * next(factors) for value in b.values], b.join) for b in branches))
        )
    return [min(outputs), max(outputs)]


def branch_text(name, branch):
    return (' ∥ ' if branch.join == 'parallel' else ' + ').join(value_text(name, value) for value in branch.values)


def value_text(name, value):
    if is_capacitor(name):
        return format_value('capacitance_pf', decimal_text(Decimal(repr(value)) * Decimal('1e12')))
    return format_value('resistance_ohm', decimal_text(Decimal(repr(value))))


def show(value, unit, digits=4):
    """Return a result with a few digits and a suitable prefix, such as 16.42 mA."""
    if not value:
        return f'0 {unit}'
    # Rounded first, so that 999.99 mA becomes 1 A.
    value = float(f'{value:.{digits}g}')
    factor, prefix = next((step for step in SHOWN_PREFIXES if abs(value) >= step[0]), SHOWN_PREFIXES[-1])
    return f'{decimal_text(Decimal(f"{value / factor:.{digits}g}"))} {prefix}{unit}'.replace(' %', '%')


def read_amount(text, unit, lowest=1e-9):
    """Read a number such as 3.3, 3V3, 4k7 or 20 mA, or return None."""
    text = re.sub(r'\s', '', text).replace('Ω', 'ohm').replace('Ω', 'ohm').replace('µ', 'u').replace('μ', 'u')
    if match := INNER_LETTER.fullmatch(text):
        number, letter = f'{match[1]}.{match[3]}', match[2]
    else:
        match = AMOUNT.fullmatch(re.sub(rf'(?:{UNIT_NAMES[unit]})$', '', text, flags=re.IGNORECASE))
        if not match:
            return None
        number, letter = match[1].replace(',', '.'), match[2]
    if letter.lower() == {'Ω': 'r', 'V': 'v', 'A': 'a'}.get(unit):
        letter = ''
    # Only for resistance does the size of the letter matter. Nobody means megavolts or millihertz.
    if letter in ('m', 'M') and unit != 'Ω':
        letter = 'M' if unit == 'Hz' else 'm'
    elif letter != 'M':
        letter = letter.lower()
    if letter not in PREFIXES:
        return None
    value = float(Decimal(number) * PREFIXES[letter])
    return value if lowest <= value <= 1e9 else None


def amount_field(form, name, label, unit, errors):
    value = read_amount(form.get(name, ''), unit)
    if value is None:
        errors.append(f'Enter the {label}, such as {({"V": "3.3", "A": "20m", "Hz": "1k", "Ω": "4.7k"})[unit]}.')
    return value


def resistance_range(form, errors):
    lowest = amount_field(form, 'min', 'lowest resistance', 'Ω', errors)
    highest = amount_field(form, 'max', 'highest resistance', 'Ω', errors)
    if lowest and highest and lowest > highest:
        errors.append('The lowest resistance must not be above the highest one.')
    # Just inside the limits despite rounding.
    return (lowest or 1) * (1 - 1e-9), (highest or 1) * (1 + 1e-9)


def find_ratios(ratio, turned=False):
    """Return a search for two resistors of which the first is this many times the second."""

    def candidates(resistors, _capacitors):
        for branches, singles_only in ((resistors.singles[1], False), (resistors.pairs[1], True)):
            for second in branches:
                for first in resistors.near(second.total * ratio, singles_only):
                    yield (second, first) if turned else (first, second)

    return candidates


def read_divider(form, errors):
    supply = amount_field(form, 'vin', 'input voltage', 'V', errors)
    wanted = amount_field(form, 'vout', 'output voltage', 'V', errors)
    lowest, highest = resistance_range(form, errors)
    if supply and wanted and wanted >= supply:
        errors.append('The output voltage must be below the input voltage.')
    if errors:
        return None

    def output(upper, lower):
        return supply * lower / (upper + lower)

    return Circuit(
        names=('R1', 'R2'),
        unit='V',
        target=wanted,
        output=output,
        voltages=lambda upper, lower: (supply - output(upper, lower), output(upper, lower)),
        details=lambda upper, lower: [
            ('Current through both', show(supply / (upper + lower), 'A')),
            ('Output resistance', show(upper * lower / (upper + lower), 'Ω')),
        ],
        candidates=find_ratios(supply / wanted - 1),
        fits=lambda upper, lower: lowest <= upper + lower <= highest,
        middle=sqrt(lowest * highest) * (1 - wanted / supply),
    )


def read_feedback(form, errors):
    reference = amount_field(form, 'vref', 'reference voltage', 'V', errors)
    wanted = amount_field(form, 'vout', 'output voltage', 'V', errors)
    lowest, highest = resistance_range(form, errors)
    if reference and wanted and wanted <= reference:
        errors.append('The output voltage must be above the reference voltage.')
    if errors:
        return None
    # Regulators such as the LM317 keep their reference voltage across the upper resistor, others across the lower one.
    on_top = form.get('reference') == 'output'

    def output(upper, lower):
        return reference * (1 + (lower / upper if on_top else upper / lower))

    def voltages(upper, lower):
        other = output(upper, lower) - reference
        return (reference, other) if on_top else (other, reference)

    return Circuit(
        names=('R1', 'R2'),
        unit='V',
        target=wanted,
        output=output,
        voltages=voltages,
        details=lambda upper, lower: [
            ('Current through both', show(reference / (upper if on_top else lower), 'A')),
        ],
        candidates=find_ratios(wanted / reference - 1, turned=on_top),
        fits=lambda upper, lower: lowest <= (upper if on_top else lower) <= highest,
        middle=sqrt(lowest * highest) * (1 if on_top else wanted / reference - 1),
    )


def read_led(form, errors):
    supply = amount_field(form, 'supply', 'supply voltage', 'V', errors)
    forward = amount_field(form, 'forward', 'forward voltage', 'V', errors)
    wanted = amount_field(form, 'current', 'current', 'A', errors)
    count = form.get('count', '1').strip()
    if not (count.isascii() and count.isdecimal() and 1 <= int(count[:9]) <= MAX_LEDS):
        errors.append(f'Enter how many LEDs are in a row, from 1 to {MAX_LEDS}.')
    elif supply and forward and forward * int(count) >= supply:
        errors.append('The supply voltage must be above the forward voltage of all LEDs in a row.')
    if errors:
        return None
    rest = supply - forward * int(count)
    ideal = rest / wanted
    return Circuit(
        names=('R',),
        unit='A',
        target=wanted,
        output=lambda resistance: rest / resistance,
        voltages=lambda _resistance: (rest,),
        details=lambda resistance: [
            ('Exact resistance', show(ideal, 'Ω')),
            ('Voltage across the resistor', show(rest, 'V')),
            ('Power in the resistor', show(rest**2 / resistance, 'W')),
        ],
        # The values just above count, so look from the lowest allowed one.
        candidates=lambda resistors, _capacitors: ((branch,) for branch in branches_above(resistors, ideal)),
        fits=lambda _resistance: True,
        middle=ideal,
        highest=wanted * LED_MARGIN,
    )


def branches_above(resistors, ideal):
    """Return the resistances from about the exact one upwards. The first ones may not be able to take the power."""
    for keys, branches in (resistors.singles, resistors.pairs):
        yield from branches[bisect_left(keys, ideal / LED_MARGIN) :]


def read_filter(form, errors):
    wanted = amount_field(form, 'frequency', 'cutoff frequency', 'Hz', errors)
    lowest, highest = resistance_range(form, errors)
    if errors:
        return None

    def candidates(resistors, capacitors):
        for capacitor in capacitors.singles[1]:
            for resistor in resistors.near(1 / (2 * pi * wanted * capacitor.total)):
                yield resistor, capacitor

    return Circuit(
        names=('R', 'C'),
        unit='Hz',
        target=wanted,
        output=lambda resistance, capacitance: 1 / (2 * pi * resistance * capacitance),
        voltages=lambda _resistance, _capacitance: (0, 0),
        details=lambda resistance, capacitance: [('Time constant', show(resistance * capacitance, 's'))],
        candidates=candidates,
        fits=lambda resistance, _capacitance: lowest <= resistance <= highest,
        middle=sqrt(lowest * highest),
    )


def farads_field(form, name, label, errors):
    """Read a small capacitance. A number without a unit is in picofarads."""
    text = form.get(name, '').strip()
    value = read_amount(f'{text}p' if re.fullmatch(NUMBER, text) else text, 'F', 1e-13)
    if value is None or value > 1e-9:
        errors.append(f'Enter the {label} in pF, such as 18.')
        return None
    return value


def read_crystal(form, errors):
    wanted = farads_field(form, 'load', 'load capacitance', errors)
    stray = farads_field(form, 'stray', 'stray capacitance', errors)
    if wanted and stray and stray >= wanted:
        errors.append('The stray capacitance must be below the load capacitance.')
    if errors:
        return None
    # The crystal sees both capacitors in series, beside what the board and the pins of the chip have.
    ideal = 2 * (wanted - stray)
    return Circuit(
        names=('C1', 'C2'),
        unit='F',
        target=wanted,
        output=lambda first, second: first * second / (first + second) + stray,
        voltages=lambda _first, _second: (0, 0),
        details=lambda _first, _second: [('Exact capacitance of each', show(ideal, 'F'))],
        candidates=lambda _resistors, capacitors: ((branch, branch) for branch in capacitors.near(ideal)),
        # Far from this the crystal may not even start.
        fits=lambda first, _second: ideal / 2 <= first <= ideal * 2,
        middle=ideal,
        standard_capacitors=CRYSTAL_CAPACITORS,
    )


READERS = {
    'divider': read_divider,
    'led': read_led,
    'filter': read_filter,
    'feedback': read_feedback,
    'crystal': read_crystal,
}
