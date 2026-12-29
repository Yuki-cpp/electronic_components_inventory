"""Finding parts of the inventory that can take the place of one that runs out."""

import re
from decimal import Decimal

from .parts import find_components, is_low
from .specs import list_specs

# What must be the same for each type. The size must be too.
SAME_VALUE = {
    'Resistors': ('resistance_ohm',),
    'Capacitors': ('capacitance_pf',),
    'Inductors': ('inductance_nh',),
    'LEDs': ('led_color',),
    'Diodes': ('diode_type',),
}
# Specifications that may be higher, and those that may be lower.
MAY_BE_HIGHER = ('voltage_v', 'current_a', 'power_w')
MAY_BE_LOWER = ('tolerance_percent',)
# What a part of each type should say. If one of the two parts does not, the user has to check it.
EXPECTED = {
    'Resistors': ('power_w', 'tolerance_percent'),
    'Capacitors': ('voltage_v', 'tolerance_percent'),
    'Inductors': ('current_a', 'tolerance_percent'),
    'Schottky': ('voltage_v', 'current_a'),
    'Rectifier': ('voltage_v', 'current_a'),
    'Zener': ('power_w',),
}
# The letters and digits of ceramic dielectrics such as X7R: the coldest and hottest temperature in °C, and by how many
# percent the capacitance changes in between.
COLDEST = {'X': -55, 'Y': -30, 'Z': 10}
HOTTEST = {'4': 65, '5': 85, '6': 105, '7': 125, '8': 150, '9': 200}
CHANGE = {'P': 10, 'R': 15, 'S': 22, 'T': 33, 'U': 56, 'V': 82}


def find_substitutes(component):
    """Return the parts in stock that can replace one that ran out or is below its minimum, best first.

    Each one lists under 'unchecked' the specifications that could not be compared.
    """
    if component['component_type'] not in SAME_VALUE or not (component['quantity'] == 0 or is_low(component)):
        return []
    return find_replacements(component, find_components({'component_type': component['component_type']})[0])


def find_replacements(component, others):
    """Return those of the other parts that are in stock and can replace a part, best first."""
    if component['component_type'] not in SAME_VALUE:
        return []
    found = []
    for other in others:
        if other['component_type'] != component['component_type']:
            continue
        if other['id'] == component['id'] or other['quantity'] == 0:
            continue
        unchecked = compare(component, other)
        if unchecked is not None:
            found.append({**other, 'unchecked': unchecked})
    return sorted(found, key=lambda other: (len(other['unchecked']), other['is_low'], -other['quantity']))


def compare(component, other):
    """Return the names of the specifications that nobody can compare, or None if the other part does not fit."""
    kind = component['component_type']
    is_zener = component['diode_type'] == 'Zener'
    # The voltage of a Zener diode is its value, not a limit.
    same = (*SAME_VALUE[kind], 'size_code', *(('voltage_v',) if is_zener else ()))
    if any(not component[field] or plain(component[field]) != plain(other[field]) for field in same):
        return None
    if kind == 'Capacitors' and not is_as_stable(component['capacitor_type'], other['capacitor_type']):
        return None
    # The tolerance of a 0 Ω jumper means nothing.
    is_jumper = component['resistance_ohm'] == '0'
    unknown = []
    for field in (*MAY_BE_HIGHER, *MAY_BE_LOWER):
        if field in same or (is_jumper and field == 'tolerance_percent'):
            continue
        wanted, offered = component[field], other[field]
        if wanted and offered:
            difference = Decimal(offered) - Decimal(wanted)
            if difference > 0 if field in MAY_BE_LOWER else difference < 0:
                return None
        elif wanted or offered or field in EXPECTED.get(component['diode_type'] or kind, ()):
            unknown.append(field)
    labels = {field: label for part in (component, other) for label, field, _text in list_specs(part)}
    names = {'current_a': 'Current', 'power_w': 'Power', 'voltage_v': 'Voltage', 'tolerance_percent': 'Tolerance'}
    return [labels.get(field, names[field]) for field in unknown]


def plain(text):
    return (text or '').strip().casefold()


def is_as_stable(wanted, offered):
    """Tell whether a capacitor's dielectric is the same, or a ceramic one that is at least as good."""
    if plain(wanted) == plain(offered):
        return True
    wanted, offered = read_dielectric(wanted), read_dielectric(offered)
    if not (wanted and offered):
        return False
    return offered[0] <= wanted[0] and offered[1] >= wanted[1] and offered[2] <= wanted[2]


def read_dielectric(text):
    """Return the coldest and hottest temperature and the change of a ceramic dielectric, or None for any other."""
    text = (text or '').upper()
    if re.search(r'\b(C0G|COG|NP0|NPO)\b', text):
        return -55, 125, 0
    match = re.search(r'\b([XYZ])([4-9])([PRSTUV])\b', text)
    return (COLDEST[match[1]], HOTTEST[match[2]], CHANGE[match[3]]) if match else None
