"""The stock matrices: one row per value, one column per size or rating."""

from decimal import Decimal

from .specs import TEXT_FIELDS
from .units import capacitance_input, format_value, inductance_input

# Each matrix has one row per value and lets the user choose what the columns are.
SIZE_COLUMN = ('Size', 'size_code')
CURRENT_COLUMN = ('Current rating', 'current_a')
POWER_COLUMN = ('Power rating', 'power_w')
MATRIX_VIEWS = {
    'Resistors': {
        'filters': {'component_type': 'Resistors'},
        'value_field': 'resistance_ohm',
        'value_label': 'Resistance',
        'columns': {'size': SIZE_COLUMN, 'power': POWER_COLUMN},
    },
    'Capacitors': {
        'filters': {'component_type': 'Capacitors'},
        'value_field': 'capacitance_pf',
        'value_label': 'Capacitance',
        'columns': {'size': SIZE_COLUMN, 'voltage': ('Max voltage', 'voltage_v')},
    },
    'Inductors': {
        'filters': {'component_type': 'Inductors'},
        'value_field': 'inductance_nh',
        'value_label': 'Inductance',
        'columns': {'size': SIZE_COLUMN, 'current': CURRENT_COLUMN},
    },
    'LEDs': {
        'filters': {'component_type': 'LEDs'},
        'value_field': 'led_color',
        'value_label': 'Color',
        'columns': {'size': SIZE_COLUMN},
    },
    'Schottky diodes': {
        'filters': {'component_type': 'Diodes', 'diode_type': 'Schottky'},
        'value_field': 'voltage_v',
        'value_label': 'Max reverse voltage',
        'columns': {'size': SIZE_COLUMN, 'current': CURRENT_COLUMN},
    },
    'Rectifier diodes': {
        'filters': {'component_type': 'Diodes', 'diode_type': 'Rectifier'},
        'value_field': 'voltage_v',
        'value_label': 'Max reverse voltage',
        'columns': {'size': SIZE_COLUMN, 'current': CURRENT_COLUMN},
    },
    'Zener diodes': {
        'filters': {'component_type': 'Diodes', 'diode_type': 'Zener'},
        'value_field': 'voltage_v',
        'value_label': 'Zener voltage',
        'columns': {'size': SIZE_COLUMN, 'power': POWER_COLUMN},
    },
}


def build_matrix(components, filters, value_field, column_field, sizes=()):
    """Group components into rows of equal value and columns of equal size or rating.

    Only what a component has gets a column. Sizes are in the order of the given ones.
    """

    def text_of(component, field):
        return (component[field] or '').strip()

    def group_key(component, field):
        text = text_of(component, field)
        return text.casefold() if field in TEXT_FIELDS else text

    def ordered(keys, field):
        # Parts without a value go last. Case codes and colors sort as text: 0402, 0603, 0805.
        return sorted(keys, key=lambda key: (not key, (key if field in TEXT_FIELDS else Decimal(key)) if key else 0))

    cells = {}
    row_values = {}
    column_values = {}
    for component in components:
        row = group_key(component, value_field)
        column = group_key(component, column_field)
        # Values that differ only in upper and lower case share the first one's spelling.
        row_values.setdefault(row, text_of(component, value_field))
        column_values.setdefault(column, text_of(component, column_field))
        cells.setdefault((row, column), []).append(component)

    places = {size.casefold(): place for place, size in enumerate(sizes)}
    if places:
        columns = sorted(column_values, key=lambda key: (not key, places.get(key, len(places)), key))
    else:
        columns = ordered(column_values, column_field)
    return {
        'columns': [format_value(column_field, column_values[column]) for column in columns],
        'rows': [
            {
                'label': format_value(value_field, row_values[row]),
                'cells': [
                    {
                        'parts': cells.get((row, column), []),
                        'total': sum(part['quantity'] for part in cells.get((row, column), [])),
                        'is_low': any(part['is_low'] for part in cells.get((row, column), [])),
                        'new_part': new_part_values(
                            filters, value_field, row_values[row], column_field, column_values[column]
                        ),
                    }
                    for column in columns
                ],
            }
            for row in ordered(row_values, value_field)
        ],
    }


def new_part_values(filters, value_field, value, column_field, column):
    """Return the form fields to fill in when adding a part to an empty matrix cell."""
    fields = {**filters, column_field: column}
    if value_field == 'capacitance_pf':
        fields['capacitance'], fields['capacitance_unit'] = capacitance_input(value)
    elif value_field == 'inductance_nh':
        fields['inductance'], fields['inductance_unit'] = inductance_input(value)
    else:
        fields[value_field] = value
    return fields
