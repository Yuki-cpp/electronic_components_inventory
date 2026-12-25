"""Understanding values typed in the search box, so that "100nF", "0.1uF" and "100 nF" all mean the same."""

import re
from decimal import Decimal

from .units import CAPACITANCE_UNITS, INDUCTANCE_UNITS, decimal_text

PREFIXES = {
    'p': Decimal('1e-12'),
    'n': Decimal('1e-9'),
    'u': Decimal('1e-6'),
    'm': Decimal('1e-3'),
    '': Decimal(1),
    'k': Decimal(1000),
    'M': Decimal(1000000),
}
# For each unit: the column, how many of the column's own units it is, and the prefixes in use.
UNITS = {
    'ohm': ('resistance_ohm', Decimal(1), ('m', '', 'k', 'M')),
    'f': ('capacitance_pf', CAPACITANCE_UNITS['F'], ('p', 'n', 'u', 'm', '')),
    'h': ('inductance_nh', INDUCTANCE_UNITS['H'], ('n', 'u', 'm', '')),
    'v': ('voltage_v', Decimal(1), ('m', '', 'k')),
    'a': ('current_a', Decimal(1), ('u', 'm', '')),
    'w': ('power_w', Decimal(1), ('m', '')),
    '%': ('tolerance_percent', Decimal(1), ('',)),
}
# What a prefix without a unit can mean, such as "4k7", "100n" or "2R2".
SHORT_UNITS = {'k': ('ohm',), 'M': ('ohm',), 'r': ('ohm',), 'p': ('f',), 'n': ('f', 'h'), 'u': ('f', 'h')}
NUMBER = r'\d+(?:[.,]\d+)?|[.,]\d+'
WITH_UNIT = re.compile(rf'(?:±|\+/-)?({NUMBER})([pnumk]?)(ohms?|[fhvaw%])', re.IGNORECASE)
SHORT = re.compile(rf'({NUMBER})([kmrpnu])', re.IGNORECASE)
# The letter takes the place of the decimal point.
INNER_LETTER = re.compile(r'(\d+)([kmrpnuv])(\d+)(ohms?|[fh])?', re.IGNORECASE)
# "100 nF" is one value. Single letters are left alone, because of places such as "drawer 2 A".
SEPARATE_UNIT = re.compile(rf'(?<!\S)({NUMBER})\s+((?:[pnumk]?ohms?|[pnumk][fhvaw]))(?!\S)', re.IGNORECASE)


def split_search(text):
    """Split what was typed into words, keeping a number together with its unit."""
    text = text.replace('Ω', 'ohm').replace('Ω', 'ohm').replace('µ', 'u').replace('μ', 'u')
    return SEPARATE_UNIT.sub(r'\1\2', text).split()


def read_value(word):
    """Return what a word from split_search can mean as {column: stored value}, or {} if it is not a value."""
    if match := WITH_UNIT.fullmatch(word):
        number, prefix, unit = match.groups()
        return convert(number, prefix, [unit])
    if match := INNER_LETTER.fullmatch(word):
        whole, letter, rest, unit = match.groups()
        if letter in 'vV':
            return {} if unit else convert(f'{whole}.{rest}', '', ['v'])
        return convert_short(f'{whole}.{rest}', letter, unit)
    if match := SHORT.fullmatch(word):
        return convert_short(*match.groups())
    return {}


def convert_short(number, letter, unit=None):
    key = letter if letter == 'M' else letter.lower()
    units = [unit] if unit else SHORT_UNITS.get(key, ())
    return convert(number, '' if key == 'r' else letter, units)


def convert(number, prefix, units):
    amount = Decimal(number.replace(',', '.'))
    values = {}
    for name in units:
        unit = name.lower().removesuffix('s')
        column, factor, prefixes = UNITS[unit]
        # Only for resistance is a capital M something else than a small one. "UF" and "MW" are common spellings.
        key = 'M' if prefix == 'M' and unit == 'ohm' else prefix.lower()
        if key in prefixes:
            values[column] = decimal_text(amount * PREFIXES[key] * factor)
    return values
