"""The component types and the specifications each of them has."""

from decimal import Decimal

from .units import INDUCTANCE_UNITS, format_value

COMPONENT_TYPES = ('Resistors', 'Capacitors', 'Inductors', 'LEDs', 'Diodes', 'Others')
DIODE_TYPES = ('Schottky', 'Rectifier', 'Zener')
LED_COLORS = ('Red', 'Orange', 'Amber', 'Yellow', 'Green', 'Blue', 'White', 'Warm White', 'RGB', 'Infrared')
# Fields that hold text. The others hold numbers, stored as text to keep them exact.
TEXT_FIELDS = ('size_code', 'led_color')
# The columns that hold specifications.
SPEC_COLUMNS = (
    'resistance_ohm',
    'tolerance_percent',
    'power_w',
    'capacitance_pf',
    'capacitor_type',
    'voltage_v',
    'size_code',
    'inductance_nh',
    'current_a',
    'led_color',
    'diode_type',
)
SIZE_FIELD = {'name': 'size_code', 'label': 'Size / case code', 'source': 'sizes', 'required': True}
CURRENT_FIELD = {'name': 'current_a', 'label': 'Current rating (A)', 'placeholder': 'e.g. 1.5 or 500m'}
# The form fields of the types that share one template. Resistors and capacitors have their own.
TYPE_FIELDS = {
    'Inductors': (
        'Inductor',
        (
            {
                'name': 'inductance',
                'label': 'Inductance',
                'units': tuple(INDUCTANCE_UNITS),
                'default_unit': 'uH',
                'placeholder': 'e.g. 10',
                'required': True,
            },
            CURRENT_FIELD,
            {'name': 'tolerance_percent', 'label': 'Tolerance (± %)', 'placeholder': 'e.g. 20'},
            {**SIZE_FIELD, 'placeholder': 'e.g. 0805'},
        ),
    ),
    'LEDs': (
        'LED',
        (
            {
                'name': 'led_color',
                'label': 'Color',
                'source': 'led_colors',
                'placeholder': 'e.g. Red',
                'required': True,
            },
            {**SIZE_FIELD, 'placeholder': 'e.g. 0603 or 5 mm'},
        ),
    ),
    'Diodes': (
        'Diode',
        (
            {'name': 'diode_type', 'label': 'Diode type', 'options': DIODE_TYPES, 'required': True},
            {
                'name': 'voltage_v',
                'label': 'Zener or max reverse voltage (V)',
                'placeholder': 'e.g. 5.1',
                'required': True,
            },
            CURRENT_FIELD,
            {'name': 'power_w', 'label': 'Power (W)', 'placeholder': 'e.g. 0.5'},
            {**SIZE_FIELD, 'placeholder': 'e.g. SOD-123'},
        ),
    ),
}


def list_specs(component):
    """Return the part's specifications as (label, field, text), leaving out the ones it does not have."""
    voltage_label = {'Zener': 'Zener voltage', None: 'Voltage'}.get(component['diode_type'], 'Max reverse voltage')
    fields = (
        ('Resistance', 'resistance_ohm'),
        ('Capacitance', 'capacitance_pf'),
        ('Inductance', 'inductance_nh'),
        ('Color', 'led_color'),
        ('Diode type', 'diode_type'),
        (voltage_label, 'voltage_v'),
        ('Current', 'current_a'),
        ('Dielectric', 'capacitor_type'),
        ('Power', 'power_w'),
        ('Tolerance', 'tolerance_percent'),
        ('Size', 'size_code'),
    )
    return [(label, field, format_value(field, component[field])) for label, field in fields if component[field]]


def value_key(component):
    """Return a text that sorts parts by type and then by their value, or by description if they have none."""
    specs = list_specs(component)
    if not specs:
        return component['description']
    _label, field, _text = specs[0]
    value = component[field]
    if field not in (*TEXT_FIELDS, 'diode_type', 'capacitor_type'):
        # With a fixed number of digits, texts are in the order of their numbers.
        value = f'{int(Decimal(value) * 1_000_000):024}'
    return f'{component["component_type"]} {value}'


def describe_specs(component):
    return [(label, text) for label, _field, text in list_specs(component)]
