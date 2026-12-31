"""The calculators the other way round: enter the parts, or all but one value, and get what is missing.

The calculators in calculators.py choose parts from the stock for an output. Here any value of a circuit can be the one
that is worked out: the current through an LED from its resistor, the output of a divider from its two resistors, or the
second resistor of a divider from the first. When the missing value is a part, the nearest values in stock are listed.
"""

import re
from dataclasses import dataclass, field
from math import isfinite, pi

from .calculators import (
    CRYSTAL_CAPACITORS,
    MAX_ERROR,
    MAX_LEDS,
    NUMBER,
    STANDARD_CAPACITORS,
    STANDARD_RESISTORS,
    Choices,
    amount_field,
    farads_field,
    list_stock_sizes,
    read_amount,
    search_values,
    show,
    stock_values,
    value_text,
)

PARTS = 'parts'
# How many values in stock are shown on each side of the exact one.
CHOICES_EACH_SIDE = 3


@dataclass
class Variable:
    label: str
    # V, A, Hz, Ω, F (any capacitance), pF (a small one, typed in picofarads without a unit) or count. Values are
    # always in volts, amperes, hertz, ohms and farads.
    unit: str
    # The place in the drawing for a part, such as R1.
    place: str = ''
    # How an error message names it, if not by its label.
    ask: str = ''

    @property
    def asked(self):
        return self.ask or self.label.lower()


@dataclass
class Model:
    variables: dict
    # The value the circuit is for, such as the output voltage of a divider.
    goal: str
    # Works out one value from the others. Returns None if they cannot give one.
    solve: object
    # What else is worth knowing about the whole circuit, as (label, text).
    details: object
    # The power in each resistor, by its variable.
    powers: object = field(default=lambda values: {})
    # Checks the values that were entered. Returns what is wrong, if anything.
    check: object = field(default=lambda target, values: '')
    standard_capacitors: Choices = STANDARD_CAPACITORS


def divider_solve(target, v):
    vin, vout, r1, r2 = (v.get(name) for name in ('vin', 'vout', 'r1', 'r2'))
    if target == 'vout':
        return vin * r2 / (r1 + r2)
    if target == 'vin':
        return vout * (r1 + r2) / r2
    if vout >= vin:
        return None
    if target == 'r1':
        return r2 * (vin - vout) / vout
    return r1 * vout / (vin - vout)


def divider_details(v):
    vin, r1, r2 = v['vin'], v['r1'], v['r2']
    return [
        ('Current through both', show(vin / (r1 + r2), 'A')),
        ('Output resistance', show(r1 * r2 / (r1 + r2), 'Ω')),
        *((f'Power in {name}', show(watts, 'W')) for name, watts in divider_powers(v).items()),
    ]


def divider_powers(v):
    current = v['vin'] / (v['r1'] + v['r2'])
    return {'R1': current**2 * v['r1'], 'R2': current**2 * v['r2']}


def divider_check(target, v):
    if target in ('r1', 'r2') and v['vout'] >= v['vin']:
        return 'The output voltage must be below the input voltage.'
    return ''


def led_rest(v):
    return v['supply'] - v['forward'] * v['count']


def led_solve(target, v):
    if target == 'current':
        return led_rest(v) / v['r'] if led_rest(v) > 0 else None
    if target == 'supply':
        return v['forward'] * v['count'] + v['current'] * v['r']
    return led_rest(v) / v['current'] if led_rest(v) > 0 else None


def led_details(v):
    current = v['current']
    rest = v['supply'] - v['forward'] * v['count']
    return [
        ('Voltage across the resistor', show(rest, 'V')),
        ('Power in the resistor', show(current**2 * v['r'], 'W')),
        ('Power in the LEDs', show(v['forward'] * v['count'] * current, 'W')),
    ]


def led_check(target, v):
    if target != 'supply' and led_rest(v) <= 0:
        return 'The supply voltage must be above the forward voltage of all LEDs in a row.'
    return ''


def filter_solve(target, v):
    if target == 'frequency':
        return 1 / (2 * pi * v['r'] * v['c'])
    if target == 'r':
        return 1 / (2 * pi * v['frequency'] * v['c'])
    return 1 / (2 * pi * v['frequency'] * v['r'])


def filter_details(v):
    return [('Time constant', show(v['r'] * v['c'], 's'))]


def feedback_parts(v):
    """Return the resistor with the reference voltage across it, and the other one."""
    return ('r1', 'r2') if v['on_top'] else ('r2', 'r1')


def feedback_solve(target, v):
    across, other = feedback_parts(v)
    vref, vout = v['vref'], v.get('vout')
    if target == 'vout':
        return vref * (1 + v[other] / v[across])
    if vout <= vref:
        return None
    if target == other:
        return v[across] * (vout / vref - 1)
    return v[other] / (vout / vref - 1)


def feedback_details(v):
    across, _other = feedback_parts(v)
    return [
        ('Current through both', show(v['vref'] / v[across], 'A')),
        *((f'Power in {name}', show(watts, 'W')) for name, watts in feedback_powers(v).items()),
    ]


def feedback_powers(v):
    current = v['vref'] / v[feedback_parts(v)[0]]
    return {'R1': current**2 * v['r1'], 'R2': current**2 * v['r2']}


def feedback_check(target, v):
    if target != 'vout' and v['vout'] <= v['vref']:
        return 'The output voltage must be above the reference voltage.'
    return ''


def crystal_solve(target, v):
    if target == 'load':
        return v['c1'] * v['c2'] / (v['c1'] + v['c2']) + v['stray']
    # The two capacitors in series must give what the stray capacitance leaves.
    rest = v['load'] - v['stray']
    return 1 / (1 / rest - 1 / v['c1']) if v['c1'] > rest > 0 else None


def crystal_details(v):
    return [('Both capacitors in series', show(v['c1'] * v['c2'] / (v['c1'] + v['c2']), 'F'))]


def crystal_check(target, v):
    if target != 'load':
        if v['stray'] >= v['load']:
            return 'The stray capacitance must be below the load capacitance.'
        if v['c1'] <= v['load'] - v['stray']:
            rest = show(v['load'] - v['stray'], 'F')
            return f'C1 must be above {rest}, or no second capacitor can make up the load.'
    return ''


MODELS = {
    'divider': Model(
        {
            'vin': Variable('Input voltage', 'V'),
            'vout': Variable('Output voltage', 'V'),
            'r1': Variable('R1, the upper resistor', 'Ω', 'R1', 'resistance of R1'),
            'r2': Variable('R2, the lower resistor', 'Ω', 'R2', 'resistance of R2'),
        },
        'vout',
        divider_solve,
        divider_details,
        divider_powers,
        divider_check,
    ),
    'led': Model(
        {
            'supply': Variable('Supply voltage', 'V'),
            'forward': Variable('Forward voltage', 'V'),
            'count': Variable('LEDs in a row', 'count'),
            'current': Variable('Current', 'A'),
            'r': Variable('Resistor', 'Ω', 'R', 'resistance'),
        },
        'current',
        led_solve,
        led_details,
        lambda v: {'R': v['current'] ** 2 * v['r']},
        led_check,
    ),
    'filter': Model(
        {
            'frequency': Variable('Cutoff frequency', 'Hz'),
            'r': Variable('Resistor', 'Ω', 'R', 'resistance'),
            'c': Variable('Capacitor', 'F', 'C', 'capacitance'),
        },
        'frequency',
        filter_solve,
        filter_details,
    ),
    'feedback': Model(
        {
            'vref': Variable('Reference voltage', 'V'),
            'vout': Variable('Output voltage', 'V'),
            'r1': Variable('R1, the upper resistor', 'Ω', 'R1', 'resistance of R1'),
            'r2': Variable('R2, the lower resistor', 'Ω', 'R2', 'resistance of R2'),
        },
        'vout',
        feedback_solve,
        feedback_details,
        feedback_powers,
        feedback_check,
    ),
    'crystal': Model(
        {
            'load': Variable('Load capacitance', 'pF'),
            'stray': Variable('Stray capacitance', 'pF'),
            'c1': Variable('C1', 'pF', 'C1', 'capacitance of C1'),
            'c2': Variable('C2', 'pF', 'C2', 'capacitance of C2'),
        },
        'load',
        crystal_solve,
        crystal_details,
        check=crystal_check,
        standard_capacitors=CRYSTAL_CAPACITORS,
    ),
}
# What each calculator can work out, besides choosing parts from the stock. The stray capacitance and the forward
# voltage are left out: they come from the board and the datasheet, not from a choice.
TARGETS = {
    'divider': ('vout', 'vin', 'r1', 'r2'),
    'led': ('current', 'supply'),
    'filter': ('frequency', 'r', 'c'),
    'feedback': ('vout', 'r1', 'r2'),
    'crystal': ('load', 'c2'),
}


def solve(kind, form):
    """Work out the value `form['solve']` of a calculator from the others.

    Returns the value, the whole circuit with it, and for a part the nearest values in stock and in the standard series.
    """
    model = MODELS[kind]
    target = form.get('solve', '')
    errors = []
    sizes = list_stock_sizes('Capacitors' if kind == 'crystal' else 'Resistors')
    if target not in TARGETS[kind]:
        errors.append(f'Choose what to work out: {", ".join((PARTS, *TARGETS[kind]))}.')
        return failed(errors, sizes)
    values = read_values(model, target, form, errors)
    if kind == 'feedback':
        values['on_top'] = form.get('reference') == 'output'
    problem = '' if errors else model.check(target, values)
    if problem:
        errors.append(problem)
    if errors:
        return failed(errors, sizes)
    solved = model.solve(target, values)
    if solved is None or not isfinite(solved) or solved <= 0:
        return failed(['These values cannot give a working circuit.'], sizes)
    values[target] = solved
    variable = model.variables[target]
    # Entered values are shown as they would be on a part, the worked-out one with a few digits.
    places = {
        item.place: text_of(item, values[name]) if name == target else value_text(item.place, values[name])
        for name, item in model.variables.items()
        if item.place
    }
    choices = find_choices(kind, model, target, values, form) if variable.place else []
    is_capacitor = variable.place.startswith('C')
    # Only crystals choose capacitors by their size, as when choosing parts from the stock.
    size = form.get('size', '').strip() if is_capacitor == (kind == 'crystal') else ''
    of_size = f' of size {size}' if size else ''
    kinds = 'capacitors' if is_capacitor else 'resistors'
    if variable.place and not any(choice['is_stock'] for choice in choices):
        problem = f'You have no {kinds}{of_size} in stock.'
    elif variable.place and not any(choice['parts'] for choice in choices):
        problem = f'Your {kinds}{of_size} near this value cannot take the power.'
    else:
        problem = ''
    return {
        'errors': [],
        'solve': target,
        'solved': {'label': variable.label, 'text': text_of(variable, solved), 'value': solved},
        'outcome': text_of(model.variables[model.goal], values[model.goal]),
        # In volts, amperes, hertz or farads.
        'outcome_value': values[model.goal],
        'places': places,
        'details': model.details(values),
        'choices': choices,
        'problem': problem,
        'sizes': sizes,
    }


def failed(errors, sizes):
    return {
        'errors': errors,
        'solve': '',
        'solved': None,
        'outcome': '',
        'outcome_value': None,
        'places': {},
        'details': [],
        'choices': [],
        'problem': '',
        'sizes': sizes,
    }


def read_values(model, target, form, errors):
    values = {}
    for name, variable in model.variables.items():
        if name == target:
            continue
        label = variable.asked
        if variable.unit == 'count':
            text = form.get(name, '1').strip()
            if text.isascii() and text.isdecimal() and 1 <= int(text[:9]) <= MAX_LEDS:
                values[name] = int(text)
            else:
                errors.append(f'Enter how many LEDs are in a row, from 1 to {MAX_LEDS}.')
        elif variable.unit == 'pF':
            values[name] = farads_field(form, name, label, errors)
        elif variable.unit == 'F':
            values[name] = capacitance_field(form, name, label, errors)
        else:
            values[name] = amount_field(form, name, label, variable.unit, errors)
    return values


def capacitance_field(form, name, label, errors):
    """Read any capacitance, such as 100n or 4.7uF. A number without a unit is in nanofarads."""
    text = form.get(name, '').strip()
    value = read_amount(f'{text}n' if re.fullmatch(NUMBER, text) else text, 'F', 1e-15)
    if value is None or value > 1:
        errors.append(f'Enter the {label}, such as 100n for 100 nF.')
    return value


def text_of(variable, value):
    """Return a worked-out value with a few digits, such as 19.41 kΩ."""
    if variable.unit == 'count':
        return str(value)
    unit = 'Ω' if variable.unit == 'Ω' else 'F' if variable.unit in ('F', 'pF') else variable.unit
    return show(value, unit)


def find_choices(kind, model, target, values, form):
    """Return the values in stock nearest to the exact one, and what the circuit gives with each, best first.

    A standard value that is closer than all of them is added, to buy.
    """
    variable = model.variables[target]
    is_capacitor = variable.place.startswith('C')
    size = form.get('size', '').strip()
    if is_capacitor:
        stock = stock_values('Capacitors', 'capacitance_pf', '1e-12', size if kind == 'crystal' else '')
    else:
        stock = stock_values('Resistors', 'resistance_ohm', size=size)
    exact = values[target]
    wanted = values[model.goal] if target != model.goal else exact
    others = {name: value for name, value in values.items() if name not in (target, model.goal)}
    standard = model.standard_capacitors if is_capacitor else STANDARD_RESISTORS
    choices = []
    for value in nearest(sorted(stock), exact):
        choices.append(describe_choice(model, target, value, others, wanted, stock[value]))
    choices.sort(key=lambda choice: abs(choice['error']))
    best_standard = min(nearest(standard.singles[0], exact), key=lambda value: abs(value / exact - 1), default=None)
    # Stock that cannot take the power is no reason not to buy the value.
    usable = [choice for choice in choices if choice['parts']]
    if best_standard and not any(choice['value'] == best_standard for choice in usable):
        choice = describe_choice(model, target, best_standard, others, wanted, [])
        # Beyond the ends of the series, the nearest standard value is no help.
        is_close = abs(choice['error']) <= MAX_ERROR
        if is_close and (not usable or abs(choice['error']) < abs(usable[0]['error']) - 0.05):
            choices.append(choice)
    return choices


def nearest(sorted_values, exact):
    below = [value for value in sorted_values if value <= exact][-CHOICES_EACH_SIDE:]
    above = [value for value in sorted_values if value > exact][:CHOICES_EACH_SIDE]
    return below + above


def describe_choice(model, target, value, others, wanted, parts):
    variable = model.variables[target]
    circuit = {**others, target: value}
    output = model.solve(model.goal, circuit)
    if output is None or output <= 0:
        output = 0
    circuit[model.goal] = output
    power = model.powers(circuit).get(variable.place) if output else None
    usable = sorted(
        (part for part in parts if power is None or not part['power_w'] or float(part['power_w']) >= power),
        key=lambda part: (not part['power_w'], -part['quantity']),
    )
    return {
        'text': value_text(variable.place, value),
        'value': value,
        'output': text_of(model.variables[model.goal], output),
        'error': (output / wanted - 1) * 100 if wanted else 0,
        'power': None if power is None else show(power, 'W'),
        'is_stock': bool(parts),
        # Pieces whose rating is too low are left out, and the rest says that none can take it.
        'is_too_weak': bool(parts) and not usable,
        'is_unchecked': bool(usable) and not usable[0]['power_w'] and power is not None,
        'parts': usable,
        'search': None if parts else search_values(variable.place, value),
    }
