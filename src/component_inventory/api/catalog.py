"""A supplier's parts for an empty cell of a stock matrix."""

from flask import Blueprint, request

from ..catalog import SORTS, catalog_for, comparable_specs, default_category, describe_specs
from ..database import get_db
from ..parts import find_by_part_number, find_components
from ..refill import best_offer, format_unit_price
from ..suppliers import SUPPLIERS, connect
from .common import ApiError

bp = Blueprint('catalog', __name__, url_prefix='/api/catalog')

PRODUCT_FIELDS = (
    'part_number',
    'manufacturer',
    'description',
    'component_type',
    'url',
    'available',
    'datasheet_url',
)
FIELD_NAMES = {'size_code': 'size', 'led_color': 'color', 'diode_type': 'type', 'power_w': 'power rating'}
FIELD_NAMES |= {'current_a': 'current rating', 'voltage_v': 'voltage', 'resistance_ohm': 'resistance'}
FIELD_NAMES |= {'capacitance_pf': 'capacitance', 'inductance_nh': 'inductance'}


@bp.get('')
def search_supplier():
    form = request.args.to_dict()
    supplier_key = form.pop('supplier', '')
    catalog = catalog_for(form)
    if supplier_key not in SUPPLIERS or catalog is None:
        raise ApiError('There is no such search.', status=404)
    category = form.pop('category', '')
    if category not in catalog['categories']:
        category = default_category(catalog, comparable_specs(form))
    sort = form.pop('sort', '')
    if sort not in SORTS:
        sort = 'stock'
    connection = connect(supplier_key)
    products, count, missing = connection.search(form, category, sort)
    currency = connection.currency(products)

    components = find_components({})[0]
    rows = get_db().execute('SELECT COALESCE(component_id, part_number) FROM refill_items')
    on_list = {row[0].casefold() for row in rows}
    results = []
    for product in products:
        offer = best_offer(product['offers'], 1)
        known = find_by_part_number(components, product['part_number'])
        results.append(
            {
                **{key: product[key] for key in PRODUCT_FIELDS if key in product},
                'supplier_number': offer['number'] if offer else '',
                'price': format_unit_price(offer['unit'], currency) if offer else '',
                'unconfirmed': [FIELD_NAMES[field] for field in product.get('unconfirmed', ())],
                'minimum': offer['quantity'] if offer else 1,
                'known': known[0]['id'] if known else None,
                'on_list': (known[0]['id'] if known else product['part_number']).casefold() in on_list,
            }
        )
    is_digikey = supplier_key == 'digikey'
    return {
        'title': describe_specs(form, catalog),
        'kind': 'Zener diodes' if form.get('diode_type') == 'Zener' else form['component_type'],
        'categories': [{'key': key, 'label': label} for key, label in catalog['categories'].items()]
        if is_digikey
        else [],
        'category': category,
        'sorts': [{'key': key, 'label': SORTS[key][0]} for key in SORTS],
        'sort': sort,
        'results': results,
        'count': count,
        'missing': [FIELD_NAMES[field] for field in missing],
    }
