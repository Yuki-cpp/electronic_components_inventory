"""The review of an order between looking it up and saving it."""

import uuid
from threading import Lock
from time import time

from flask import current_app

from .forms import MAX_STOCK, whole_number
from .import_history import look_up_imported
from .parts import find_by_part_number, find_components

IMPORT_FIELDS = (
    'id',
    'description',
    'location',
    'datasheet_url',
    'component_type',
    'category',
    'quantity',
    'resistance_ohm',
    'tolerance_percent',
    'power_w',
    'capacitance',
    'capacitance_unit',
    'capacitor_type',
    'voltage_v',
    'size_code',
    'inductance',
    'inductance_unit',
    'current_a',
    'led_color',
    'diode_type',
)
MAX_REVIEWS = 20
REVIEW_LIFETIME = 30 * 60


def new_review_cache():
    return {'lock': Lock(), 'records': {}}


def store_import_review(review):
    """Remember an order and return the token to ask for it with. Its lock is for whoever looks it up or saves it."""
    cache = current_app.extensions['import_review_cache']
    token = uuid.uuid4().hex
    now = time()
    with cache['lock']:
        cache['records'] = {key: value for key, value in cache['records'].items() if value[0] > now}
        if len(cache['records']) >= MAX_REVIEWS:
            oldest = min(cache['records'], key=lambda key: cache['records'][key][0])
            cache['records'].pop(oldest, None)
        cache['records'][token] = (now + REVIEW_LIFETIME, {**review, 'lock': Lock()})
    return token


def get_import_review(token):
    if not token:
        return None
    cache = current_app.extensions['import_review_cache']
    with cache['lock']:
        record = cache['records'].get(token)
        if not record or record[0] <= time():
            cache['records'].pop(token, None)
            return None
        return record[1]


def delete_import_review(token):
    if not token:
        return
    cache = current_app.extensions['import_review_cache']
    with cache['lock']:
        cache['records'].pop(token, None)


def forget_import_reviews():
    cache = current_app.extensions['import_review_cache']
    with cache['lock']:
        cache['records'].clear()


def parse_import_quantity(raw_value, line_number, errors):
    quantity = whole_number(raw_value)
    if not quantity or not 0 < quantity <= MAX_STOCK:
        errors.append(f'Line {line_number}: purchased quantity must be a whole number greater than zero.')
        return None
    return quantity


def build_import_review_rows(lines):
    """Return what the review shows for each order line."""
    components, _errors = find_components({})
    rows = []
    for line in lines:
        matching = find_by_part_number(components, line['manufacturer_part_number'])
        only_match = matching[0]['id'] if len(matching) == 1 else ''
        # What was imported before is skipped at first. The user can still choose otherwise.
        before = look_up_imported(line)
        is_done = before['quantity'] and not before['left']
        rows.append(
            {
                'line': {
                    key: value for key, value in line.items() if key not in ('custom_fields', 'orders', *IMPORT_FIELDS)
                },
                'form': {
                    **{field: str(line.get(field) or '') for field in IMPORT_FIELDS},
                    'id': line['manufacturer_part_number'] or line['supplier_part_number'],
                    'description': line['description'],
                    'quantity': str(before['left'] or line['ordered_quantity']),
                    'capacitance_unit': line.get('capacitance_unit') or 'uF',
                    'inductance_unit': line.get('inductance_unit') or 'uH',
                    'custom_fields': [{'name': name, 'value': value} for name, value in line['custom_fields']],
                },
                'action': 'skip' if is_done else 'update' if only_match else 'new',
                'imported': before if before['quantity'] else None,
                'target_id': only_match,
                'matches': [component['id'] for component in matching],
            }
        )
    return rows
