"""What a few parts cost at the suppliers, for the page that compares them."""

from flask import Blueprint, request

from ..forms import whole_number
from ..parts import get_component, part_numbers
from ..refill import MAX_QUANTITY, choose_suppliers, price_summary
from ..suppliers import SUPPLIERS
from .common import ApiError
from .parts import NOT_FOUND
from .refill import look_up_prices

bp = Blueprint('compare', __name__, url_prefix='/api/compare')

MAX_COMPARED = 4


@bp.get('/prices')
def show_prices():
    """Return the prices of up to four parts for one quantity, and which of the parts is the cheapest."""
    part_ids = list(dict.fromkeys(request.args.getlist('id')))
    if not 0 < len(part_ids) <= MAX_COMPARED:
        raise ApiError(f'Choose from 1 to {MAX_COMPARED} parts.')
    quantity = whole_number(request.args.get('quantity'))
    if quantity is None or not 0 < quantity <= MAX_QUANTITY:
        raise ApiError(f'Enter a whole number from 1 to {MAX_QUANTITY:,}.')
    items = [describe_item(part_id, quantity) for part_id in part_ids]
    prices, problems = look_up_prices(items)
    return {
        'problem': ' '.join(problems),
        **price_summary(items, prices),
        'cheapest': find_cheapest(items, prices),
    }


def describe_item(part_id, quantity):
    """Return a part like one on the refill list, without putting it there."""
    component = get_component(part_id)
    if component is None:
        raise ApiError(NOT_FOUND, status=404)
    return {
        'id': part_id,
        'component': component,
        'part_number': part_id,
        'quantity': quantity,
        'supplier': '',
        'numbers': {key: part_numbers(component, key) for key in SUPPLIERS},
    }


def find_cheapest(items, prices):
    """Return the IDs of the parts that cost the least, or none if that says nothing about them."""
    chosen, can_compare = choose_suppliers(items, prices)
    totals = {}
    for index, (item, supplier_key) in enumerate(zip(items, chosen, strict=True)):
        row = prices[supplier_key]['rows'][index] if supplier_key else None
        # A supplier that has too few of a part cannot sell it for that price.
        if row and not row['is_short']:
            totals[item['id']] = row['offer']['total']
    if not can_compare or len(set(totals.values())) < 2:
        return []
    return [part_id for part_id, total in totals.items() if total == min(totals.values())]
