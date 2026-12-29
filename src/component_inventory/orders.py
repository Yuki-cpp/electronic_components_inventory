"""Reading order lines from a DigiKey PDF and adding the details of each part."""

import io
import re
from concurrent.futures import ThreadPoolExecutor

from pypdf import PdfReader

from .part_specs import infer_component_type, mapped_attribute_values, parse_description
from .suppliers import SUPPLIERS, search_url
from .web import SupplierError

ORDER_LINE_RE = re.compile(
    r'^\s*(\d+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+PART\s*:\s*(\S+)\s*$',
    re.MULTILINE | re.IGNORECASE,
)
ORDER_NUMBER_RE = re.compile(r'\bAcknowledgement\s*#?\s*(\d+)\b', re.IGNORECASE)
SPEC_KEYS = (
    'resistance_ohm',
    'tolerance_percent',
    'power_w',
    'capacitance',
    'capacitor_type',
    'voltage_v',
    'size_code',
    'inductance',
    'inductance_unit',
    'current_a',
    'led_color',
    'diode_type',
)


def parse_sales_order_pdf(file_data):
    reader = PdfReader(io.BytesIO(file_data), strict=False)
    if len(reader.pages) > 10:
        raise ValueError('The PDF has too many pages to import.')
    text = '\n'.join(page.extract_text() or '' for page in reader.pages)
    return parse_sales_order_text(text)


def parse_sales_order_text(text):
    matches = list(ORDER_LINE_RE.finditer(text))
    part_markers = re.findall(r'\bPART\s*:', text, re.IGNORECASE)
    if len(part_markers) != len(matches):
        raise ValueError('Some DigiKey order lines could not be parsed.')
    order_number = ORDER_NUMBER_RE.search(text)
    items = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section = text[match.end() : end]
        manufacturer_line = re.search(r'^\s*MFG\s*:\s*(.*?)\s*$', section, re.IGNORECASE | re.MULTILINE)
        description_line = re.search(r'^\s*DESC\s*:\s*(.*?)\s*$', section, re.IGNORECASE | re.MULTILINE)
        if not manufacturer_line or not description_line:
            raise ValueError(f'Order line {match.group(1)} is missing its manufacturer or description.')
        manufacturer_text = manufacturer_line.group(1).strip()
        if ' / ' in manufacturer_text:
            manufacturer, manufacturer_part_number = manufacturer_text.rsplit(' / ', 1)
        else:
            manufacturer, manufacturer_part_number = '', manufacturer_text
        description = re.sub(r'\s+[\d,]+(?:\.\d+)?\s+[\d,]+\s*$', '', description_line.group(1)).strip()
        items.append(
            {
                'order_number': order_number.group(1) if order_number else '',
                'line_number': int(match.group(1)),
                'ordered_quantity': int(match.group(2).replace(',', '')),
                'available_quantity': int(match.group(3).replace(',', '')),
                'backordered_quantity': int(match.group(4).replace(',', '')),
                'supplier': 'digikey',
                'supplier_part_number': match.group(5),
                'manufacturer': manufacturer,
                'manufacturer_part_number': manufacturer_part_number.strip(),
                'description': description,
            }
        )
    if not items:
        raise ValueError('No DigiKey order lines were found in this PDF.')
    if any(item['ordered_quantity'] <= 0 for item in items):
        raise ValueError('The PDF contains an invalid ordered quantity.')
    return items


def merge_orders(orders):
    """Put the lines of (name, lines) orders together, with one line for each part.

    Each line tells in "sources" what it is made of, unless there is only one order without repeated parts.
    "orders" always tells it, for the history of imports.
    """
    merged = {}
    for name, items in orders:
        for item in items:
            number = item['manufacturer_part_number'] or item['supplier_part_number']
            key = (number.casefold(), item.get('manufacturer', '').casefold())
            line = merged.setdefault(key, {**item, 'ordered_quantity': 0, 'sources': [], 'orders': []})
            line['ordered_quantity'] += item['ordered_quantity']
            line['sources'].append({'order': name, 'line': item['line_number'], 'quantity': item['ordered_quantity']})
            line['orders'].append(
                {
                    'order_number': item.get('order_number', ''),
                    'other_number': item.get('other_number', ''),
                    'quantity': item['ordered_quantity'],
                    'is_bag': item.get('is_bag', False),
                }
            )
    lines = list(merged.values())
    if len(orders) == 1 and len(lines) == len(orders[0][1]):
        return [{**line, 'sources': []} for line in lines]
    # The orders each have a line 1, so the lines get new numbers.
    return [{**line, 'line_number': number} for number, line in enumerate(lines, 1)]


def enrich_order_items(items, find_product=None):
    """Add each part's details to the order lines. Return the lines, and the error that stopped the lookups, if any.

    find_product takes an order line and returns the supplier's details, or None if it does not know the part.
    Lines without those details keep what the order says.
    """
    products, error = look_up_products(items, find_product) if find_product else ({}, None)
    return [enrich_order_item(item, products.get(part_key(item))) for item in items], error


def part_key(item):
    # The labels of Mouser do not have its own part number.
    return item['supplier_part_number'], item['manufacturer_part_number']


def look_up_products(items, find_product):
    errors = []

    def look_up(item):
        # After one failure the rest would most likely fail too, each after a long wait.
        if errors:
            return None
        try:
            return find_product(item)
        except SupplierError as error:
            errors.append(error)
            return None

    unique = {part_key(item): item for item in items}
    with ThreadPoolExecutor(max_workers=5) as pool:
        products = dict(zip(unique, pool.map(look_up, unique.values()), strict=True))
    return products, errors[0] if errors else None


def enrich_order_item(item, product=None):
    description = item['description']
    supplier = SUPPLIERS[item.get('supplier') or 'digikey']
    if product:
        attributes = product['attributes']
        category = product['category']
        description = product['description'] or description
        component_type = product['component_type']
        attribute_source = f'Details from {product.get("source") or supplier.name}'
    else:
        attributes = {}
        category = ''
        component_type = infer_component_type(description)
        attribute_source = 'Details from the order only'

    specs = dict.fromkeys(SPEC_KEYS, '')
    specs.update(parse_description(description, component_type))
    mapped = mapped_attribute_values({**attributes, 'Category': category}, component_type)
    specs.update({key: value for key, value in mapped.items() if value})
    number = item['manufacturer_part_number']
    if product and number == item['supplier_part_number']:
        # Some labels only have the supplier's number.
        number = product['part_number']
    manufacturer = (product or {}).get('manufacturer') or item.get('manufacturer', '')
    fields = [
        ('Manufacturer', manufacturer),
        ('Manufacturer Part Number', number),
        (f'{supplier.name} Part Number', item['supplier_part_number']),
        (f'{supplier.name} Description', description),
    ]
    fields.extend(attributes.items())
    fields = [(name, value) for name, value in fields if value]
    return {
        **item,
        'supplier': supplier.key,
        'supplier_name': supplier.name,
        **specs,
        'description': description,
        'manufacturer': manufacturer,
        'manufacturer_part_number': number,
        'component_type': component_type,
        'category': category,
        'datasheet_url': (product or {}).get('datasheet_url', ''),
        'product_url': (product or {}).get('url')
        or search_url(
            supplier.key, item['supplier_part_number' if supplier.key == 'lcsc' else 'manufacturer_part_number']
        ),
        'attribute_source': attribute_source,
        'attributes': attributes,
        'custom_fields': fields,
    }
