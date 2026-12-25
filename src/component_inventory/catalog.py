"""Searching the suppliers for parts with given specifications."""

from time import time

from flask import current_app

from .digikey import search_category
from .forms import capacitance_field, decimal_input, inductance_field
from .mouser import search_keyword
from .part_specs import mapped_attribute_values, parse_description
from .units import CURRENT_SUFFIXES, RESISTANCE_SUFFIXES, format_value

FILTER_LIFETIME = 60 * 60
MAX_RESULTS = 25
SORTS = {'stock': ('Most in stock', 'QuantityAvailable', 'Descending'), 'price': ('Lowest price', 'Price', 'Ascending')}
# What Mouser calls each kind of part. It has no filters, only a search for words.
MOUSER_WORDS = {
    'Resistors': 'resistor',
    'Capacitors': 'capacitor',
    'Inductors': 'inductor',
    'LEDs': 'LED',
    'Schottky': 'schottky diode',
    'Zener': 'zener diode',
    'Rectifier': 'rectifier',
}
MAIN_FIELDS = ('resistance_ohm', 'capacitance_pf', 'inductance_nh', 'led_color', 'size_code')
PACKAGES = ('Package / Case', 'Supplier Device Package')
# For each kind of part: DigiKey's category numbers, and the names DigiKey gives to our specifications.
CATALOG = {
    'Resistors': {
        'categories': {'52': 'Surface mount', '53': 'Through hole'},
        'parameters': {'resistance_ohm': ('Resistance',), 'power_w': ('Power (Watts)',), 'size_code': PACKAGES},
    },
    'Capacitors': {
        'categories': {
            '60': 'Ceramic',
            '58': 'Aluminum electrolytic',
            '69': 'Aluminum polymer',
            '59': 'Tantalum',
            '70': 'Tantalum polymer',
            '62': 'Film',
        },
        'parameters': {'capacitance_pf': ('Capacitance',), 'voltage_v': ('Voltage - Rated',), 'size_code': PACKAGES},
    },
    'Inductors': {
        'categories': {'71': 'Fixed inductors'},
        'parameters': {
            'inductance_nh': ('Inductance',),
            'current_a': ('Current Rating (Amps)',),
            'size_code': (*PACKAGES, 'Size / Dimension'),
        },
    },
    'LEDs': {
        'categories': {'105': 'LEDs'},
        'parameters': {'led_color': ('Color',), 'size_code': PACKAGES},
    },
    'Diodes': {
        'categories': {'280': 'Single diodes'},
        'parameters': {
            'diode_type': ('Technology',),
            'voltage_v': ('Voltage - DC Reverse (Vr) (Max)',),
            'current_a': ('Current - Average Rectified (Io)',),
            'size_code': tuple(reversed(PACKAGES)),
        },
    },
    'Zener diodes': {
        'categories': {'287': 'Single Zener diodes'},
        'parameters': {
            'voltage_v': ('Voltage - Zener (Nom) (Vz)',),
            'power_w': ('Power - Max',),
            'size_code': tuple(reversed(PACKAGES)),
        },
    },
}


def catalog_for(form):
    """Return the part of DigiKey's catalog that fits the component type in a form, or None."""
    is_zener = form.get('component_type') == 'Diodes' and form.get('diode_type') == 'Zener'
    return CATALOG.get('Zener diodes' if is_zener else form.get('component_type'))


def default_category(catalog, specs):
    if specs.get('size_code') == 'axial' and '53' in catalog['categories']:
        return '53'
    return next(iter(catalog['categories']))


def comparable_specs(values):
    """Return specifications in the form they are stored in, so that "10k" and "10000" are the same."""
    ignored = []
    specs = {
        'resistance_ohm': decimal_input(values, 'resistance_ohm', '', ignored, suffixes=RESISTANCE_SUFFIXES),
        'capacitance_pf': capacitance_field(values, ignored),
        'inductance_nh': inductance_field(values, ignored),
        'current_a': decimal_input(values, 'current_a', '', ignored, suffixes=CURRENT_SUFFIXES),
        'voltage_v': decimal_input(values, 'voltage_v', '', ignored),
        'power_w': decimal_input(values, 'power_w', '', ignored),
        **{field: values.get(field, '').strip().casefold() for field in ('size_code', 'led_color', 'diode_type')},
    }
    return {field: value for field, value in specs.items() if value}


def describe_specs(form, catalog):
    """Return the specifications as text, such as "10 kΩ · 0603"."""
    specs = comparable_specs(form)
    texts = []
    for field in catalog['parameters']:
        if field in specs:
            is_text = field in ('size_code', 'led_color', 'diode_type')
            texts.append(form[field].strip() if is_text else format_value(field, specs[field]))
    return ' · '.join(texts)


def find_filters(specs, parameters, component_type, available):
    """Find DigiKey's own values for the specifications. Return them, and the fields without any."""
    filters = {}
    missing = []
    for field, names in parameters.items():
        if field not in specs:
            continue
        for name in names:
            parameter = available.get(name)
            values = [
                value_id
                for value_id, text in (parameter['values'] if parameter else ())
                if comparable_specs(mapped_attribute_values({name: text}, component_type)).get(field) == specs[field]
            ]
            if values:
                filters[parameter['id']] = values
                break
        else:
            missing.append(field)
    return filters, missing


def search_digikey(form, category, sort, connection):
    """Return the parts in stock at DigiKey that match, how many there are, and the fields it has no match for."""
    catalog = catalog_for(form)
    specs = comparable_specs(form)
    cache = current_app.extensions['digikey_filters']
    key = (connection[2], category)
    expires, available = cache.get(key, (0, None))
    if expires <= time():
        # The values DigiKey can filter by come with the results of any search in the category.
        available = search_category(category, {}, SORTS['stock'][1:], 1, *connection)['filters']
        cache[key] = (time() + FILTER_LIFETIME, available)
    filters, missing = find_filters(specs, catalog['parameters'], form['component_type'], available)
    if missing:
        return [], 0, missing
    found = search_category(category, filters, SORTS[sort][1:], MAX_RESULTS, *connection)
    return found['products'], found['count'], []


def search_mouser(form, sort, key):
    """Like search_digikey, but Mouser only searches for words, so the descriptions it finds are checked here.

    A description need not mention everything, so each part has the fields that are left to check in "unconfirmed".
    """
    fields = catalog_for(form)['parameters']
    specs = {field: value for field, value in comparable_specs(form).items() if field in fields}
    words = [MOUSER_WORDS.get(form.get('diode_type')) or MOUSER_WORDS.get(form['component_type'], 'diode')]
    texts = {field: mouser_text(field, form.get(field, ''), specs[field]) for field in specs if field != 'diode_type'}
    # A search for every word can find nothing where one for fewer words does.
    searches = [words + list(texts.values()), words + [text for field, text in texts.items() if field in MAIN_FIELDS]]
    products = []
    for search in dict.fromkeys(' '.join(search) for search in searches):
        found, _count = search_keyword(search, key)
        products = [
            product for product in found if product['available'] > 0 and fits(product, specs, form['component_type'])
        ]
        if products:
            break

    def price(product):
        return min((prices[0][1] for offer in product['offers'] if (prices := offer['prices'])), default=float('inf'))

    order = price if sort == 'price' else lambda product: -product['available']
    products.sort(key=lambda product: (len(product['unconfirmed']), order(product)))
    return products[:MAX_RESULTS], len(products), []


def mouser_text(field, text, value):
    """Write a specification the way Mouser's descriptions do, such as "10Kohms" or "0.1uF"."""
    if field in ('size_code', 'led_color'):
        return text.strip()
    text = format_value(field, value).replace('μ', 'u').replace(' ', '')
    return text.replace('kΩ', 'Kohms').replace('MΩ', 'Mohms').replace('Ω', 'ohms')


def fits(product, specs, component_type):
    """Tell whether nothing known about a part contradicts the specifications, and note what is not known."""
    if product['component_type'] != component_type:
        return False
    read = parse_description(f'{product["category"]} {product["description"]}', component_type)
    read |= {
        field: value for field, value in mapped_attribute_values(product['attributes'], component_type).items() if value
    }
    known = comparable_specs(read)
    if any(known.get(field, value) != value for field, value in specs.items()):
        return False
    product['unconfirmed'] = [field for field in specs if field not in known]
    # A part whose value is unknown is no match at all.
    return not any(field in MAIN_FIELDS[:3] for field in product['unconfirmed'])
