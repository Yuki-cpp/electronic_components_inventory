"""Reading, storing and showing the values of specifications.

Values are stored as decimal text in one unit each: ohms, picofarads, nanohenries, volts, amperes and watts.
"""

from decimal import Decimal

RESISTANCE_SUFFIXES = {'k': Decimal('1000'), 'K': Decimal('1000'), 'M': Decimal('1000000')}
CURRENT_SUFFIXES = {'m': Decimal('0.001')}
CAPACITANCE_UNITS = {
    'pF': Decimal('1'),
    'nF': Decimal('1000'),
    'uF': Decimal('1000000'),
    'mF': Decimal('1000000000'),
    'F': Decimal('1000000000000'),
}
INDUCTANCE_UNITS = {'nH': Decimal('1'), 'uH': Decimal('1000'), 'mH': Decimal('1000000'), 'H': Decimal('1000000000')}
# The smallest value shown in each unit, from large to small. 0.1 μF is more usual than 100 nF.
RESISTANCE_STEPS = (('MΩ', '1000000', '1000000'), ('kΩ', '1000', '1000'), ('Ω', '1', '0'))
CAPACITANCE_STEPS = (
    ('mF', '1000000000', '1000000000'),
    ('μF', '1000000', '100000'),
    ('nF', '1000', '1000'),
    ('pF', '1', '0'),
)
INDUCTANCE_STEPS = (
    ('H', '1000000000', '1000000000'),
    ('mH', '1000000', '1000000'),
    ('μH', '1000', '1000'),
    ('nH', '1', '0'),
)


def decimal_text(value):
    text = format(value.normalize(), 'f')
    return text if text != '-0' else '0'


def scale(value, steps):
    """Return a stored value as a number and the unit that suits its size."""
    number = Decimal(value)
    for unit, factor, smallest in steps:
        if number >= Decimal(smallest):
            return decimal_text(number / Decimal(factor)), unit
    return decimal_text(number), steps[-1][0]


def capacitance_input(capacitance_pf):
    """Return the number and unit to show in the form for a stored capacitance."""
    number, unit = scale(capacitance_pf, CAPACITANCE_STEPS)
    return number, unit.replace('μ', 'u')


def inductance_input(inductance_nh):
    """Return the number and unit to show in the form for a stored inductance."""
    number, unit = scale(inductance_nh, INDUCTANCE_STEPS)
    return number, unit.replace('μ', 'u')


def format_value(field, value):
    """Return a stored specification as text with its unit."""
    text = (value or '').strip()
    if not text:
        return 'Not set'
    steps = {
        'resistance_ohm': RESISTANCE_STEPS,
        'capacitance_pf': CAPACITANCE_STEPS,
        'inductance_nh': INDUCTANCE_STEPS,
    }.get(field)
    if steps:
        return ' '.join(scale(text, steps))
    if field == 'tolerance_percent':
        return f'±{text}%'
    return text + {'power_w': ' W', 'voltage_v': ' V', 'current_a': ' A'}.get(field, '')
