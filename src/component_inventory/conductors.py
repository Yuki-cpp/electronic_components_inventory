"""How wide a copper trace, or how thick a cable, must be for a current.

Two things set the size: how warm the copper gets, and how much voltage is lost on the way. The larger size counts.
Lengths are in millimeters, currents in amperes and temperatures in °C.
"""

import re
from decimal import Decimal
from math import ceil, pi

from .calculators import NUMBER, read_amount
from .units import decimal_text

OUNCE_MM = 0.0348
MIL_MM = 0.0254
COPPER_WEIGHTS = ('0.5', '1', '2', '3')
# The curves of IPC-2221: I = k · ΔT^0.44 · A^0.725, with the cross section A in square mils.
IPC_2221 = {'outer': 0.048, 'inner': 0.024}
# The curves that Brooks and Adam fitted to the data of IPC-2152: ΔT = K · I^a · W^b · Th^c, in mils. Those of an inner
# layer depend on the weight of the copper.
IPC_2152 = {
    'outer': dict.fromkeys(COPPER_WEIGHTS, (215.3, 2, -1.15, -1.0)),
    'inner': {
        '0.5': (120, 2, -1.10, -1.52),
        '1': (200, 1.9, -1.10, -1.52),
        '2': (300, 2, -1.15, -1.52),
        '3': (262.5, 1.9, -1.15, -1.52),
    },
}
STANDARDS = ('ipc-2221', 'ipc-2152')
# Beyond these the curves were not measured.
MAX_CURRENT = 35
MAX_WIDTH = 10
# Every board maker can make this. A thinner trace saves nothing.
THINNEST_TRACE = 0.15
WIDTH_STEP = 0.05
# A trace may miss the width for the heat by this much, which is far less than the curves are exact. So 1 A needs 0.3 mm
# and not 0.35 mm, for the last hundredth of a degree.
HEAT_SLACK = 0.99
# Copper at 20 °C, in Ω·mm, and how much its resistance rises with each degree.
RESISTIVITY = 1.724e-5
PER_DEGREE = 0.00393
ROOM = 25
CABLE_TEMPERATURE = 40
# What a wire can carry on its own in free air, from the Handbook of Electronic Tables and Formulas. In a bundle, or
# where the heat cannot get away, it is far less: the usual rule is 700 circular mils for each ampere.
AIR_CURRENTS = {30: 0.86, 28: 1.4, 26: 2.2, 24: 3.5, 22: 7, 20: 11, 18: 16, 16: 22, 14: 32, 12: 41, 10: 55}
MILS_PER_AMPERE = 700
CABLE_USES = ('bundle', 'air')
DEFAULTS = {
    'rise_c': '10',
    'copper_oz': '1',
    'max_loss_percent': '3',
    'standard': 'ipc-2221',
    'cable_use': 'bundle',
}
CHOICES = {'copper_oz': COPPER_WEIGHTS, 'standard': STANDARDS, 'cable_use': CABLE_USES}
LIMITS = {'rise_c': (1, 100, 'The temperature rise'), 'max_loss_percent': (0.01, 50, 'The voltage loss')}
LENGTH = re.compile(rf'({NUMBER})\s*(mm|cm|m|in|")?', re.IGNORECASE)
UNITS = {'mm': 1, 'cm': 10, 'm': 1000, 'in': Decimal('25.4'), '"': Decimal('25.4')}
MAX_LENGTH = 100_000


def read_length(text, unit, label, errors):
    """Return a length in millimeters as decimal text, or None if there is none. Without a unit, it is in this one."""
    text = text.strip()
    if not text:
        return None
    match = LENGTH.fullmatch(text)
    value = Decimal(match[1].replace(',', '.')) * UNITS[(match[2] or unit).lower()] if match else 0
    if not 0 < value <= MAX_LENGTH:
        errors.append(f'{label} must be a length up to {MAX_LENGTH // 1000} m, such as 50 mm or 1.5 m.')
        return None
    return decimal_text(value)


def read_options(form, errors, saved=DEFAULTS):
    """Return the options as they are saved. Those that the form leaves out stay."""
    options = dict(saved)
    for name in DEFAULTS:
        if name not in form:
            continue
        text = form[name].strip().rstrip('%').replace('°C', '').replace(',', '.').strip()
        if name in CHOICES:
            if text not in CHOICES[name]:
                errors.append(f'{name} must be one of {", ".join(CHOICES[name])}.')
                continue
        else:
            lowest, highest, label = LIMITS[name]
            if not re.fullmatch(NUMBER, text) or not lowest <= float(text) <= highest:
                errors.append(f'{label} must be a number from {lowest} to {highest}.')
                continue
            text = decimal_text(Decimal(text))
        options[name] = text
    return options


def calculate(form):
    """Return the sizes for what was typed into the calculator, and what is wrong with it.

    With `solve` set to current, it works the other way: what current a trace of a width, or a wire, can carry.
    """
    if form.get('solve') == 'current':
        return calculate_currents(form)
    errors = []
    current = read_amount(form.get('current', ''), 'A')
    if current is None:
        errors.append('Enter the current, such as 1.5 or 500m.')
    voltage = read_amount(form.get('voltage', ''), 'V')
    if voltage is None and form.get('voltage', '').strip():
        errors.append('Enter the voltage, such as 3.3, or leave it empty.')
    trace = read_length(form.get('trace', ''), 'mm', 'The length of the trace', errors)
    cable = read_length(form.get('cable', ''), 'cm', 'The length of the cable', errors)
    options = read_options(form, errors)
    if errors:
        return {'errors': errors, 'sizes': None}
    return {'errors': [], 'sizes': find_sizes(current, voltage, trace, cable, options)}


def find_sizes(current, voltage, trace_mm, cable_mm, options):
    """Return the trace on an outer and on an inner layer and the cable for a current. Without a length, only the heat
    counts. Without a voltage, the loss has no limit, because it is a share of the voltage."""
    current = float(current)
    voltage = float(voltage) if voltage else None
    trace_mm, cable_mm = (float(length) if length else None for length in (trace_mm, cable_mm))
    most = voltage * float(options['max_loss_percent']) / 100 if voltage else None
    return {
        'outer': size_trace('outer', current, voltage, trace_mm, most, options),
        'inner': size_trace('inner', current, voltage, trace_mm, most, options),
        # None if even the thickest one is too thin.
        'cable': size_cable(current, voltage, cable_mm, most, options['cable_use']),
    }


def heat_width(layer, current, rise, copper, standard):
    """Return the width at which a trace gets this much warmer."""
    thickness = float(copper) * OUNCE_MM / MIL_MM
    if standard == 'ipc-2152':
        factor, a, b, c = IPC_2152[layer][copper]
        return (rise / (factor * current**a * thickness**c)) ** (1 / b) * MIL_MM
    return (current / (IPC_2221[layer] * rise**0.44)) ** (1 / 0.725) / thickness * MIL_MM


def temperature_rise(layer, current, width_mm, copper, standard):
    """Return how much warmer a trace of this width gets. It is the reverse of heat_width."""
    thickness, width = float(copper) * OUNCE_MM / MIL_MM, width_mm / MIL_MM
    if standard == 'ipc-2152':
        factor, a, b, c = IPC_2152[layer][copper]
        return factor * current**a * width**b * thickness**c
    return (current / (IPC_2221[layer] * (width * thickness) ** 0.725)) ** (1 / 0.44)


def resistance(length_mm, area_mm2, temperature):
    return RESISTIVITY * (1 + PER_DEGREE * (temperature - 20)) * length_mm / area_mm2


def size_trace(layer, current, voltage, length, most, options):
    copper, standard, rise = options['copper_oz'], options['standard'], float(options['rise_c'])
    thickness = float(copper) * OUNCE_MM
    for_heat = heat_width(layer, current, rise, copper, standard)
    for_loss = current * resistance(length, thickness, ROOM + rise) / most if length and most else 0
    width, set_by = max((THINNEST_TRACE, 'board'), (for_heat * HEAT_SLACK, 'heat'), (for_loss, 'loss'))
    # Just below a step, only the rounding of the computer is left.
    width = round(ceil(width / WIDTH_STEP - 1e-9) * WIDTH_STEP, 2)
    warmer = temperature_rise(layer, current, width, copper, standard)
    return {
        'width_mm': width,
        'heat_width_mm': for_heat,
        'loss_width_mm': for_loss or None,
        # What needs the width: the heat, the loss, or only the board maker.
        'set_by': set_by,
        'rise_c': warmer,
        'is_beyond': current > MAX_CURRENT or width > MAX_WIDTH,
        **losses(current, voltage, length and resistance(length, width * thickness, ROOM + warmer)),
    }


def wire_area(gauge):
    """Return the copper of an AWG wire in square millimeters."""
    return pi / 4 * (0.127 * 92 ** ((36 - gauge) / 39)) ** 2


def wire_current(gauge, use):
    if use == 'air':
        return AIR_CURRENTS[gauge]
    circular_mils = wire_area(gauge) * 4 / pi / MIL_MM**2
    return circular_mils / MILS_PER_AMPERE


def size_cable(current, voltage, length, most, use):
    """Return the thinnest wire that can be used. The current goes there and back, so twice the length counts."""
    set_by = 'thinnest'
    for gauge in AIR_CURRENTS:
        rating, area = wire_current(gauge, use), wire_area(gauge)
        # As sharp as the ratings are given, so that 22 AWG carries its 0.92 A.
        if current > float(f'{rating:.2g}'):
            set_by = 'heat'
            continue
        lost = losses(current, voltage, length and resistance(2 * length, area, CABLE_TEMPERATURE))
        if most and length and lost['loss_v'] > most:
            set_by = 'loss'
            continue
        return {'awg': gauge, 'area_mm2': area, 'rated_a': rating, 'set_by': set_by, **lost}
    return None


def losses(current, voltage, ohms):
    lost = current * ohms if ohms else None
    return {
        'resistance_ohm': ohms or None,
        'loss_v': lost,
        'loss_percent': lost / voltage * 100 if lost and voltage else None,
        'loss_w': lost * current if lost else None,
    }


def calculate_currents(form):
    """Return what current a trace of a width can carry on an outer and an inner layer, and a wire of a gauge."""
    errors = []
    width = read_length(form.get('width', ''), 'mm', 'The width of the trace', errors)
    if width is None and not errors:
        errors.append('Enter the width of the trace, such as 0.3 mm.')
    awg = form.get('awg', '').strip().upper().removesuffix('AWG').strip()
    if awg and not (awg.isdecimal() and int(awg) in AIR_CURRENTS):
        errors.append(f'Choose a wire from {max(AIR_CURRENTS)} to {min(AIR_CURRENTS)} AWG, in even steps.')
    voltage = read_amount(form.get('voltage', ''), 'V')
    if voltage is None and form.get('voltage', '').strip():
        errors.append('Enter the voltage, such as 3.3, or leave it empty.')
    trace = read_length(form.get('trace', ''), 'mm', 'The length of the trace', errors)
    cable = read_length(form.get('cable', ''), 'cm', 'The length of the cable', errors)
    # The most voltage loss does not count here, so a wrong one, hidden on the page, must not stop it.
    options = read_options({key: value for key, value in form.items() if key != 'max_loss_percent'}, errors)
    if errors:
        return {'errors': errors, 'sizes': None, 'currents': None}
    return {
        'errors': [],
        'sizes': None,
        'currents': find_currents(width, int(awg or 0), voltage, trace, cable, options),
    }


def find_currents(width_mm, awg, voltage, trace_mm, cable_mm, options):
    width_mm = float(width_mm)
    voltage = float(voltage) if voltage else None
    trace_mm, cable_mm = (float(length) if length else None for length in (trace_mm, cable_mm))
    copper, standard, rise = options['copper_oz'], options['standard'], float(options['rise_c'])
    thickness = float(copper) * OUNCE_MM
    traces = {}
    for layer in ('outer', 'inner'):
        current = heat_current(layer, width_mm, rise, copper, standard)
        ohms = trace_mm and resistance(trace_mm, width_mm * thickness, ROOM + rise)
        traces[layer] = {
            'current_a': current,
            'width_mm': width_mm,
            'rise_c': rise,
            'is_beyond': current > MAX_CURRENT or width_mm > MAX_WIDTH,
            'is_thinner': width_mm < THINNEST_TRACE,
            **losses(current, voltage, ohms),
        }
    cable = None
    if awg:
        rating, area = wire_current(awg, options['cable_use']), wire_area(awg)
        ohms = cable_mm and resistance(2 * cable_mm, area, CABLE_TEMPERATURE)
        cable = {'awg': awg, 'area_mm2': area, 'rated_a': rating, **losses(rating, voltage, ohms)}
    return {**traces, 'cable': cable}


def heat_current(layer, width_mm, rise, copper, standard):
    """Return the current at which a trace of this width gets this much warmer. It is the reverse of
    temperature_rise."""
    thickness, width = float(copper) * OUNCE_MM / MIL_MM, width_mm / MIL_MM
    if standard == 'ipc-2152':
        factor, a, b, c = IPC_2152[layer][copper]
        return (rise / (factor * width**b * thickness**c)) ** (1 / a)
    return IPC_2221[layer] * rise**0.44 * (width * thickness) ** 0.725
