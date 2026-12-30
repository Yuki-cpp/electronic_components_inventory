"""Checking what the user typed in forms.

A form is a dictionary of texts. The custom fields of a part are a list of dictionaries with a name and a value.
"""

import re
from decimal import Decimal, InvalidOperation

from .categories import normalize_category
from .specs import COMPONENT_TYPES, DIODE_TYPES, SPEC_COLUMNS
from .units import (
    CAPACITANCE_UNITS,
    CURRENT_SUFFIXES,
    INDUCTANCE_UNITS,
    RESISTANCE_SUFFIXES,
    capacitance_input,
    decimal_text,
    inductance_input,
)

# Twice this is the most that can be put on the refill list.
MAX_MINIMUM = 500_000
MAX_STOCK = 1_000_000_000
FORM_COLUMNS = (
    'id',
    'description',
    'location',
    'datasheet_url',
    'component_type',
    'category',
    'quantity',
    'minimum_quantity',
    'resistance_ohm',
    'tolerance_percent',
    'power_w',
    'capacitor_type',
    'voltage_v',
    'size_code',
    'current_a',
    'led_color',
    'diode_type',
)
ABOVE_ZERO = {'minimum': Decimal('0'), 'exclusive': True}


def decimal_input(form, field, label, errors, required=False, minimum=None, exclusive=False, suffixes=None):
    """Return a number as decimal text, or None after adding what is wrong with it to errors."""
    raw_value = form.get(field, '').strip()
    if not raw_value:
        if required:
            errors.append(f'{label} is required.')
        return None
    try:
        if suffixes and raw_value[-1] in suffixes:
            value = Decimal(raw_value[:-1]) * suffixes[raw_value[-1]]
        else:
            value = Decimal(raw_value)
        # Far beyond any part, and too long to write out.
        if not value.is_finite() or abs(value) >= Decimal('1e18') or (value and abs(value) < Decimal('1e-18')):
            raise InvalidOperation
    except InvalidOperation:
        errors.append(f'{label} must be a valid number.')
        return None
    if minimum is not None and (value <= minimum if exclusive else value < minimum):
        errors.append(f'{label} must be {"greater than zero" if exclusive else "zero or greater"}.')
        return None
    return decimal_text(value)


def unit_input(form, field, label, units, default_unit, errors, required=False):
    """Return a number and its unit, from the fields NAME and NAME_unit, in the unit used for storing it."""
    number = decimal_input(form, field, label, errors, required=required, **ABOVE_ZERO)
    unit = form.get(f'{field}_unit', default_unit)
    if unit not in units:
        errors.append(f'Choose a valid {label.lower()} unit.')
        return None
    return decimal_text(Decimal(number) * units[unit]) if number else None


def capacitance_field(form, errors, required=False):
    return unit_input(form, 'capacitance', 'Capacitance', CAPACITANCE_UNITS, 'uF', errors, required)


def inductance_field(form, errors, required=False):
    return unit_input(form, 'inductance', 'Inductance', INDUCTANCE_UNITS, 'uH', errors, required)


def required_text(form, field, label, errors):
    value = form.get(field, '').strip()
    if not value:
        errors.append(f'{label} is required.')
        return None
    return value


def validate_component_form(form):
    """Return the part, its custom fields, and the errors found."""
    errors = []

    component_type = form.get('component_type', '')
    if component_type not in COMPONENT_TYPES:
        errors.append('Choose a valid component type.')
    quantity = whole_number(form.get('quantity'))
    if quantity is None or quantity < 0:
        errors.append('Quantity must be a whole number greater than or equal to zero.')
    elif quantity > MAX_STOCK:
        errors.append(f'Quantity can be at most {MAX_STOCK:,}.')
    minimum = read_minimum(form, errors)
    component_id = required_text(form, 'id', 'Part ID / MPN', errors)
    description = required_text(form, 'description', 'Description', errors)
    datasheet_url = form.get('datasheet_url', '').strip() or None
    if datasheet_url and not re.match(r'https?://\S+$', datasheet_url, re.IGNORECASE):
        errors.append('The datasheet link must start with http:// or https://.')

    read_specs = SPEC_READERS.get(component_type)
    component = {
        'id': component_id,
        'description': description,
        'location': form.get('location', '').strip() or None,
        'datasheet_url': datasheet_url,
        'component_type': component_type,
        'category': normalize_category(form.get('category')) or None,
        'quantity': quantity,
        'minimum_quantity': minimum,
        **dict.fromkeys(SPEC_COLUMNS),
        **(read_specs(form, errors) if read_specs else {}),
    }
    return component, read_custom_fields(form.get('custom_fields'), errors), errors


def read_minimum(form, errors):
    """Return the stock below which a part runs low. Nothing and zero both mean that it has none."""
    text = form.get('minimum_quantity', '').strip()
    minimum = whole_number(text) if text else 0
    if minimum is None or not 0 <= minimum <= MAX_MINIMUM:
        errors.append(f'Minimum stock must be a whole number from 0 to {MAX_MINIMUM:,}.')
        return None
    return minimum or None


def read_resistor(form, errors):
    resistance = decimal_input(
        form, 'resistance_ohm', 'Resistance', errors, required=True, minimum=Decimal('0'), suffixes=RESISTANCE_SUFFIXES
    )
    # 0 Ω jumpers are sold without a tolerance, so a blank one is stored as 0.
    is_jumper = resistance == '0'
    tolerance = decimal_input(form, 'tolerance_percent', 'Tolerance', errors, required=not is_jumper)
    return {
        'resistance_ohm': resistance,
        'tolerance_percent': tolerance or ('0' if is_jumper else None),
        'power_w': decimal_input(form, 'power_w', 'Power', errors, required=True, **ABOVE_ZERO),
        'size_code': required_text(form, 'size_code', 'Size', errors),
    }


def read_capacitor(form, errors):
    return {
        'capacitance_pf': capacitance_field(form, errors, required=True),
        'capacitor_type': required_text(form, 'capacitor_type', 'Capacitor type', errors),
        'tolerance_percent': decimal_input(form, 'tolerance_percent', 'Tolerance', errors, required=True),
        'voltage_v': decimal_input(form, 'voltage_v', 'Voltage rating', errors, required=True, **ABOVE_ZERO),
        'size_code': required_text(form, 'size_code', 'Size', errors),
    }


def read_inductor(form, errors):
    return {
        'inductance_nh': inductance_field(form, errors, required=True),
        'current_a': read_current(form, errors),
        'tolerance_percent': decimal_input(form, 'tolerance_percent', 'Tolerance', errors),
        'size_code': required_text(form, 'size_code', 'Size', errors),
    }


def read_led(form, errors):
    return {
        'led_color': required_text(form, 'led_color', 'Color', errors),
        'size_code': required_text(form, 'size_code', 'Size', errors),
    }


def read_diode(form, errors):
    diode_type = form.get('diode_type', '')
    if diode_type not in DIODE_TYPES:
        errors.append('Choose a valid diode type.')
    return {
        'diode_type': diode_type,
        'voltage_v': decimal_input(form, 'voltage_v', 'Voltage', errors, required=True, **ABOVE_ZERO),
        'current_a': read_current(form, errors),
        'power_w': decimal_input(form, 'power_w', 'Power', errors, **ABOVE_ZERO),
        'size_code': required_text(form, 'size_code', 'Size', errors),
    }


def read_current(form, errors):
    return decimal_input(form, 'current_a', 'Current rating', errors, suffixes=CURRENT_SUFFIXES, **ABOVE_ZERO)


SPEC_READERS = {
    'Resistors': read_resistor,
    'Capacitors': read_capacitor,
    'Inductors': read_inductor,
    'LEDs': read_led,
    'Diodes': read_diode,
}


def read_custom_fields(rows, errors):
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    fields = [tuple(str(row.get(key) or '').strip() for key in ('name', 'value')) for row in rows]
    fields = [field for field in fields if any(field)]
    if not all(name and value for name, value in fields):
        errors.append('Each custom field needs both a name and a value.')
    return fields


def component_form_data(component):
    """Turn a stored component into the values used to fill in the component form."""
    form_data = {key: '' if value is None else str(value) for key, value in component.items() if key in FORM_COLUMNS}
    if component['capacitance_pf'] is not None:
        form_data['capacitance'], form_data['capacitance_unit'] = capacitance_input(component['capacitance_pf'])
    if component['inductance_nh'] is not None:
        form_data['inductance'], form_data['inductance_unit'] = inductance_input(component['inductance_nh'])
    form_data['custom_fields'] = component['custom_fields']
    return form_data


def whole_number(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None
