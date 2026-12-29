"""Reading the square barcodes on the labels of DigiKey, Mouser and LCSC.

Those of DigiKey and Mouser follow the ECIA specification EIGP 114: fields between control characters, each starting
with one or two digits and a letter that tell what it is.
https://forum.digikey.com/t/digikey-product-labels-decoding-digikey-barcodes/41097

LCSC has its own form: {pbn:PICK1,on:SO1,pc:C1234,pm:NAME,qty:100,mc:,cc:1}. After the pick list come the order, LCSC's
part number, the manufacturer's, the quantity and the customer's own reference. Older labels leave some out.
"""

import re

from .forms import MAX_STOCK
from .suppliers import SUPPLIERS

# Older Mouser labels have a ">" in front and leave out the first separator.
START_RE = re.compile(r'>?\[\)>\x1e?06\x1d')
FIELD_RE = re.compile(r'(\d{0,2}[A-Z])(.*)', re.DOTALL)
CUSTOMER_REFERENCE, DIGIKEY_NUMBER, MANUFACTURER_NUMBER = 'P', '30P', '1P'
PURCHASE_ORDER, DIGIKEY_ORDER = 'K', '1K'
QUANTITY, MANUFACTURER = 'Q', '1V'
# Only DigiKey writes these. The ones with a Z are for its own use.
DIGIKEY_FIELDS = {DIGIKEY_NUMBER, DIGIKEY_ORDER, '11Z', '12Z', '13Z', '20Z'}
# The line of the order, and the manufacturer's name.
MOUSER_FIELDS = {'14K', MANUFACTURER}
LCSC_RE = re.compile(r'\{(.*)\}', re.DOTALL)
# A value may have commas itself, so the next name tells where it ends.
LCSC_FIELD_RE = re.compile(r'(?:^|,)([a-z]{1,5}):(.*?)(?=,[a-z]{1,5}:|,?$)', re.DOTALL)


def read_label(text):
    """Return what the barcode of a label says, or None if it is none of theirs.

    A label without a part, such as that of a whole box, can still have the number of the order.
    """
    lcsc = LCSC_RE.fullmatch(text.strip())
    if lcsc:
        return read_lcsc_label(dict(LCSC_FIELD_RE.findall(lcsc.group(1))))
    fields = read_fields(text)
    if DIGIKEY_FIELDS & fields.keys():
        supplier, order_number = SUPPLIERS['digikey'], fields.get(DIGIKEY_ORDER, '')
        # The customer's own reference is DigiKey's number again, unless the customer gave one.
        reference = fields.get(CUSTOMER_REFERENCE, '')
        number = fields.get(DIGIKEY_NUMBER) or (reference if reference.endswith('-ND') else '')
    elif MOUSER_FIELDS & fields.keys():
        # Mouser writes its web order number here, unless the customer gave a number of their own. Its part number is
        # not on the label.
        supplier, order_number, number = SUPPLIERS['mouser'], fields.get(PURCHASE_ORDER, ''), ''
    else:
        return None
    label = {
        'supplier': supplier.key,
        'supplier_name': supplier.name,
        # Any number the label gives tells whether this order was imported before.
        'reference': order_number,
        'order_number': order_number if re.fullmatch(r'[0-9]{1,12}', order_number) else '',
        'supplier_part_number': number,
        'manufacturer_part_number': fields.get(MANUFACTURER_NUMBER) or number,
        'manufacturer': fields.get(MANUFACTURER, ''),
        'quantity': read_quantity(fields.get(QUANTITY, '')),
    }
    return label if label['order_number'] or label['manufacturer_part_number'] else None


def read_lcsc_label(fields):
    fields = {name: value.strip() for name, value in fields.items()}
    number = fields.get('pc', '').upper()
    if not re.fullmatch(r'C\d{1,12}', number):
        return None
    supplier = SUPPLIERS['lcsc']
    return {
        'supplier': supplier.key,
        'supplier_name': supplier.name,
        'order_number': fields.get('on', '') if re.fullmatch(r'\w{1,40}', fields.get('on', ''), re.ASCII) else '',
        'reference': fields.get('on', ''),
        'supplier_part_number': number,
        'manufacturer_part_number': fields.get('pm') or number,
        'manufacturer': '',
        'quantity': read_quantity(fields.get('qty', '')),
    }


def read_fields(text):
    start = START_RE.match(text)
    fields = {}
    for part in re.split(r'[\x1d\x1e\x04]', text[start.end() :]) if start else ():
        field = FIELD_RE.fullmatch(part)
        if field:
            fields.setdefault(field.group(1), field.group(2).strip())
    return fields


def read_quantity(text):
    quantity = int(text) if re.fullmatch(r'[0-9]{1,12}', text) else 0
    return quantity if quantity <= MAX_STOCK else 0


def order_lines(labels):
    """Return the parts on the labels as (name, lines) orders, in the same form as those of parse_sales_order_pdf."""
    orders = {}
    for label in labels:
        lines = orders.setdefault(label['reference'], [])
        lines.append(
            {
                'order_number': label['reference'],
                'is_bag': True,
                'line_number': len(lines) + 1,
                'ordered_quantity': label['quantity'],
                'available_quantity': label['quantity'],
                'backordered_quantity': 0,
                **{
                    key: label[key]
                    for key in ('supplier', 'supplier_part_number', 'manufacturer', 'manufacturer_part_number')
                },
                'description': label['manufacturer_part_number'],
            }
        )
    return [(f'order {number}' if number else 'the labels', lines) for number, lines in orders.items()]
