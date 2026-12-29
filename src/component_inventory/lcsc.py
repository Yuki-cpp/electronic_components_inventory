"""LCSC, without its API, for which LCSC has to approve each user.

What its parts are comes from JLCSearch, by tscircuit, which describes most parts of LCSC and JLCPCB. It has no
datasheets, and its prices and stock are those of JLCPCB, so they are left out. EasyEDA knows who makes a part.
"""

import csv
import re
from urllib.parse import quote, urlencode

from . import easyeda
from .categories import SEPARATOR, normalize_category
from .forms import MAX_STOCK
from .part_specs import LED_COLOR_PATTERN, parse_capacitor_type_from_text
from .web import SupplierError, fetch_json

SEARCH_URL = 'https://jlcsearch.tscircuit.com/components/list.json?'
NUMBER_RE = re.compile(r'C\d{1,12}', re.IGNORECASE)
MAX_DESCRIPTION = 200
# The first pattern that is found in the kind of part decides.
TYPE_PATTERNS = (
    (
        'Others',
        r'\b(Networks?|Arrays?|Thermistors?|Varistors?|Photoresistors?|Bridge|TVS|ESD|Ferrite|Drivers?|Modules?'
        r'|Receivers?|Built-in|Potentiometers?|Kits?)\b',
    ),
    ('Resistors', r'\bResistors?\b'),
    ('Capacitors', r'\bCapacitors?\b'),
    ('Inductors', r'\bInductors?\b'),
    ('LEDs', r'\bLEDs?\b'),
    ('Diodes', r'\b(Schottky|Zener|Switching|General Purpose|Rectifiers?|Fast Recovery)\b.*\bDiodes?\b|^Diodes\b'),
)
DIODE_KINDS = (
    ('Zener', 'Zener'),
    ('Schottky', 'Schottky'),
    *((name, 'Standard') for name in ('General Purpose', 'Rectifier', 'Switching', 'Fast Recovery')),
)
# How the leads leave the usual parts with leads.
LEADS = {'Resistors': 'Axial', 'Capacitors': 'Radial'}
# What the columns of an order are called in the files that LCSC's website gives out, without spaces and signs.
ORDER_COLUMNS = {
    'supplier_part_number': ('lcscpartnumber', 'lcscpart'),
    'manufacturer_part_number': (
        'manufacturepartnumber',
        'manufacturerpartnumber',
        'mfrpartnumber',
        'mfrpart',
        'mpn',
    ),
    'manufacturer': ('manufacturer', 'brand'),
    'description': ('description',),
    'quantity': ('orderqty', 'orderquantity', 'quantity', 'qty'),
}


def search_url(number):
    if NUMBER_RE.fullmatch(number):
        return easyeda.PAGE_URL.format(number.upper())
    return f'https://www.lcsc.com/search?q={quote(number, safe="")}'


class Finder:
    """Looks up parts by LCSC's number or the manufacturer's."""

    def __init__(self):
        self.knows_makers = True

    def __call__(self, numbers):
        for number in filter(None, numbers):
            part = find_part(number)
            if part:
                return read_part(part, self.find_maker(f'C{part["lcsc"]}'))
        return None

    def find_maker(self, number):
        """Return the manufacturer, or nothing if EasyEDA cannot tell. That is no reason to go without the rest."""
        if not self.knows_makers:
            return ''
        try:
            component = easyeda.load_component(number)
        except SupplierError:
            # It would most likely fail for the other parts of an order too, each after a long wait.
            self.knows_makers = False
            return ''
        return easyeda.maker_of(component) if component else ''


def find_part(number):
    """Return JLCSearch's part with exactly this number, or None."""
    reply = fetch_json(SEARCH_URL + urlencode({'search': number}), easyeda.SEARCH_NAME)
    parts = reply.get('components') if reply else None
    if not isinstance(parts, list):
        raise SupplierError(f'{easyeda.SEARCH_NAME} sent an unexpected reply.')
    parts = [part for part in parts if isinstance(part, dict) and re.fullmatch(r'\d+', str(part.get('lcsc', '')))]
    if NUMBER_RE.fullmatch(number):
        own = [part for part in parts if str(part['lcsc']) == number[1:]]
        if own:
            return own[0]
    same = [part for part in parts if text_of(part, 'mfr').casefold() == number.casefold()]
    # Several makers can use one number. Prefer a part that is described, and then the most common one.
    return max(same, key=lambda part: (bool(text_of(part, 'description')), stock_of(part)), default=None)


def text_of(part, name):
    value = part.get(name)
    return ' '.join(value.split()) if isinstance(value, str) else ''


def stock_of(part):
    return part['stock'] if isinstance(part.get('stock'), int) else 0


def read_part(part, manufacturer=''):
    number = f'C{part["lcsc"]}'
    package = text_of(part, 'package')
    # "插件" means that it has leads.
    shown_package = package.replace('插件', 'Through hole')
    kind, values = split_description(text_of(part, 'description'), package)
    kind = text_of(part, 'subcategory') or kind
    component_type = type_from_kind(kind)
    if package.startswith('插件') and component_type in LEADS:
        shown_package = shown_package.replace('Through hole', LEADS[component_type])
    attributes = {'Package / Case': shown_package} if package else {}
    attributes |= read_specs(component_type, kind, values, shown_package)
    if values:
        attributes['Characteristics'] = values
    return {
        'supplier': 'lcsc',
        'source': easyeda.SEARCH_NAME,
        'part_number': text_of(part, 'mfr') or number,
        'manufacturer': manufacturer,
        'description': describe(component_type, kind, values, shown_package, attributes),
        'component_type': component_type,
        'category': normalize_category(
            SEPARATOR.join(filter(None, (text_of(part, 'category'), kind))).replace(' / ', '/')
        ),
        'attributes': attributes,
        'datasheet_url': '',
        'url': search_url(number),
        'available': 0,
        'currency': '',
        'offers': [{'number': number, 'prices': []}],
    }


def split_description(text, package):
    """Split a description such as "100nF 16V X7R ±10% 0402 Ceramic Capacitors ROHS" at the package.

    Return the kind of part and its characteristics.
    """
    text = re.sub(r'\s*\b(Non-)?ROHS$', '', text, flags=re.IGNORECASE)
    if not package:
        return text, ''
    values, found, kind = f' {text} '.rpartition(f' {package} ')
    return (kind.strip(), values.strip()) if found else (text, '')


def type_from_kind(kind):
    return next((name for name, pattern in TYPE_PATTERNS if re.search(pattern, kind, re.IGNORECASE)), 'Others')


def read_specs(component_type, kind, values, package):
    """Return the specifications under the names that DigiKey gives them, which part_specs understands.

    JLCSearch gives only the values, sorted as text, and not what they mean. One that could mean two things is left out,
    so that the user fills it in, rather than saving a wrong one.
    """
    words = values.split()

    def amounts(unit):
        """Return the values with this unit, but not a range or one that holds only under some condition."""
        return [word for word in dict.fromkeys(words) if re.fullmatch(rf'\d+(\.\d+)?{unit}', word)]

    def only(found):
        return found[0] if len(found) == 1 else ''

    tolerance = only([word for word in words if re.fullmatch(r'±\d+(\.\d+)?%', word)])
    voltage, power = only(amounts('k?V')), only(amounts('m?W'))
    # Where a part has a current for all the time and one for a moment, the lower one is safe.
    currents = amounts('m?A')
    current = min(currents, key=amperes, default='')
    specs = {}
    if component_type == 'Resistors':
        resistance = only(amounts('[mkM]?[\u03a9\u2126]'))
        specs = {
            'Resistance': re.sub(r'([mkM]?)[\u03a9\u2126]$', r' \1Ohms', resistance),
            'Tolerance': tolerance,
            'Power (Watts)': power,
        }
    elif component_type == 'Capacitors':
        dielectric = parse_capacitor_type_from_text(f'{values} {kind}'.upper())
        specs = {
            'Capacitance': only(amounts(r'[pnu\u00b5\u03bcm]?F')).replace('\u03bc', 'u').replace('\u00b5', 'u'),
            'Tolerance': tolerance,
            'Voltage - Rated': voltage,
            'Dielectric': dielectric,
        }
    elif component_type == 'Inductors':
        size = re.search(r'([\d.]+)x([\d.]+)mm', package)
        specs = {
            'Inductance': only(amounts(r'[nu\u00b5\u03bcm]?H')),
            'Tolerance': tolerance,
            'Current Rating (Amps)': current,
            'Size / Dimension': f'{size.group(1)}mm x {size.group(2)}mm' if size else '',
        }
    elif component_type == 'LEDs':
        specs = {'Color': 'Infrared' if 'infrared' in kind.casefold() else led_color(values)}
    elif component_type == 'Diodes':
        technology = next((name for word, name in DIODE_KINDS if word in kind), '')
        specs = {'Technology': '' if technology == 'Zener' else technology, 'Power - Max': power}
        if technology == 'Zener':
            specs['Voltage - Zener (Nom) (Vz)'] = voltage
        else:
            specs |= {
                'Voltage - DC Reverse (Vr) (Max)': voltage,
                'Current - Average Rectified (Io)': current,
            }
    if component_type in ('LEDs', 'Diodes'):
        specs['Supplier Device Package'] = package
    return {name: value for name, value in specs.items() if value}


def amperes(text):
    return float(text[:-2]) / 1000 if text.endswith('mA') else float(text[:-1])


def led_color(values):
    # The color of the lens is not that of the light.
    text = re.sub(r'\bWater Clear\b|\b\w+ Lens\b', '', values)
    colors = {color.title() for color in re.findall(LED_COLOR_PATTERN, text, re.IGNORECASE)}
    return {'Rgb': 'RGB', 'Ir': 'Infrared'}.get(color := colors.pop(), color) if len(colors) == 1 else ''


def describe(component_type, kind, values, package, attributes):
    """Return a short description.

    For the types with specifications it has only those that are certain, because it is searched for the others.
    """
    if component_type == 'Others':
        # Every part has a range of temperatures, which says little about it.
        shown = [word for word in values.split() if not re.match(r'-?\d+℃~', word)]
    else:
        names = ('Resistance', 'Capacitance', 'Inductance', 'Color', 'Dielectric', 'Tolerance', 'Voltage - Rated')
        names += ('Voltage - Zener (Nom) (Vz)', 'Voltage - DC Reverse (Vr) (Max)', 'Current Rating (Amps)')
        names += ('Current - Average Rectified (Io)', 'Power (Watts)', 'Power - Max')
        shown = [re.sub(' ([mkM]?)Ohms$', r'\1Ω', attributes[name]) for name in names if name in attributes]
    end = ' '.join(filter(None, (package, kind)))
    space = MAX_DESCRIPTION - len(end) - 1
    start = ' '.join(shown)
    if len(start) > space:
        start = start[: max(0, space)].rpartition(' ')[0]
    return f'{start} {end}'.strip()[:MAX_DESCRIPTION]


def parse_order_file(file_data, order_number=''):
    """Return the order lines in a CSV file from LCSC's website. A ValueError says why there are none.

    The file does not have the number of the order.
    """
    if file_data.startswith((b'PK\x03\x04', b'\xd0\xcf\x11\xe0')):
        raise ValueError('This is an Excel file. Save it as CSV first, and choose that one.')
    for encoding in ('utf-8-sig', 'gb18030', 'latin-1'):
        try:
            text = file_data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        rows = list(csv.reader(text.splitlines()))
    except csv.Error:
        rows = []
    # There may be lines about the order above the table.
    headers = [read_header(row) for row in rows]
    start = next(
        (index for index, found in enumerate(headers) if {'supplier_part_number', 'quantity'} <= found.keys()), None
    )
    if start is None:
        raise ValueError('This file has no columns “LCSC Part Number” and “Order Qty.”, so it is not an LCSC order.')
    columns = headers[start]
    items = []
    for row in rows[start + 1 :]:
        cells = {name: row[index].strip() if index < len(row) else '' for name, index in columns.items()}
        number = cells['supplier_part_number'].upper()
        if not NUMBER_RE.fullmatch(number):
            # Such as the total below the table.
            continue
        quantity = re.fullmatch(r'(\d+)(\.0+)?', cells['quantity'].replace(',', ''))
        if not quantity or not 0 < int(quantity.group(1)) <= MAX_STOCK:
            raise ValueError(f'The quantity of {number} is not a whole number.')
        items.append(
            {
                'order_number': order_number,
                'line_number': len(items) + 1,
                'ordered_quantity': int(quantity.group(1)),
                'available_quantity': int(quantity.group(1)),
                'backordered_quantity': 0,
                'supplier': 'lcsc',
                'supplier_part_number': number,
                'manufacturer_part_number': cells.get('manufacturer_part_number') or number,
                'manufacturer': cells.get('manufacturer', ''),
                'description': (cells.get('description') or cells.get('manufacturer_part_number') or number)[
                    :MAX_DESCRIPTION
                ],
            }
        )
    if not items:
        raise ValueError('No LCSC order lines were found in this file.')
    return items


def read_header(row):
    """Return {what it is: place} for the columns that are known."""
    names = [re.sub(r'[\W_]', '', cell).casefold() for cell in row]
    found = {}
    for column, known in ORDER_COLUMNS.items():
        place = next((names.index(name) for name in known if name in names), None)
        if place is not None:
            found[column] = place
    return found
