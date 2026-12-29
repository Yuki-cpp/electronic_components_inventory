"""The refill list: the parts to buy, what they cost at each supplier, and where to buy each of them."""

from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from time import time

from flask import current_app

from .database import get_db
from .parts import find_by_part_number, find_components, part_numbers
from .suppliers import SHOPS
from .web import SupplierError

PRICE_LIFETIME = 15 * 60
MAX_QUANTITY = 1_000_000
# Small parts are cheap and used by the dozen, so their list starts with a larger amount.
DEFAULT_QUANTITIES = {'Resistors': 100, 'Capacitors': 100, 'Inductors': 50, 'LEDs': 50, 'Diodes': 50}
DEFAULT_QUANTITY = 10
CURRENCY_SIGNS = {'USD': '$', 'EUR': '€', 'GBP': '£', 'JPY': '¥', 'KRW': '₩'}
WHOLE_CURRENCIES = ('JPY', 'KRW')


def list_refill_items():
    """Return the parts on the list, with the numbers to look for at each supplier, best first."""
    components = {component['id']: component for component in find_components({})[0]}
    items = []
    for row in get_db().execute('SELECT * FROM refill_items ORDER BY id'):
        component = components.get(row['component_id'])
        items.append(
            {
                'id': row['id'],
                'component': component,
                'part_number': component['id'] if component else row['part_number'],
                'description': component['description'] if component else row['description'],
                'quantity': row['quantity'],
                'supplier': row['supplier'] or '',
                'numbers': {
                    key: part_numbers(component, key) if component else (row[f'{key}_number'], row['part_number'])
                    for key in SHOPS
                },
            }
        )
    return items


def suggest_quantity(component):
    """Suggest how many to buy: up to twice the part's minimum, or a usual amount if it has none."""
    wanted = 2 * (component['minimum_quantity'] or 0) - component['quantity']
    return wanted if wanted > 0 else DEFAULT_QUANTITIES.get(component['component_type'], DEFAULT_QUANTITY)


def add_component(component):
    quantity = suggest_quantity(component)
    return (
        get_db()
        .execute(
            'INSERT OR IGNORE INTO refill_items (component_id, quantity) VALUES (?, ?)', (component['id'], quantity)
        )
        .rowcount
    )


def add_missing(quantity, component_id=None, part_number=None, description=''):
    """Put what a project lacks on the list. A part that is on it already gets at least this quantity."""
    get_db().execute(
        f"""INSERT INTO refill_items (component_id, part_number, description, quantity) VALUES (?, ?, ?, ?)
        ON CONFLICT ({'component_id' if component_id else 'part_number'})
        DO UPDATE SET quantity = MAX(quantity, excluded.quantity)""",
        (component_id, None if component_id else part_number, description or None, min(quantity, MAX_QUANTITY)),
    )


def add_found_part(part_number, numbers, description, component_type):
    """Put a part found at a supplier on the list. It need not be in the inventory yet.

    numbers holds the suppliers' own numbers for it, by supplier.
    """
    known = find_by_part_number(find_components({})[0], part_number)
    if known:
        return add_component(known[0])
    quantity = DEFAULT_QUANTITIES.get(component_type, DEFAULT_QUANTITY)
    values = (part_number, numbers.get('digikey'), numbers.get('mouser'), description, quantity)
    return (
        get_db()
        .execute(
            """INSERT INTO refill_items (part_number, digikey_number, mouser_number, description, quantity)
        VALUES (?, ?, ?, ?, ?) ON CONFLICT (part_number) DO UPDATE SET
            digikey_number = COALESCE(digikey_number, excluded.digikey_number),
            mouser_number = COALESCE(mouser_number, excluded.mouser_number)""",
            values,
        )
        .rowcount
    )


def look_up_products(items, supplier):
    """Return the supplier's product, or the error, for each item. Prices are remembered for a while."""
    cache = current_app.extensions['products']

    def remembered(numbers):
        expires, product = cache.get((supplier.key, supplier.site, numbers), (0, None))
        return expires > time(), product

    wanted = [item['numbers'][supplier.key] for item in items]
    find = supplier.finder([numbers for numbers in wanted if not remembered(numbers)[0]])

    def look_up(numbers):
        known, product = remembered(numbers)
        if known:
            return product
        try:
            product = find(numbers)
        except SupplierError as error:
            return error
        cache[supplier.key, supplier.site, numbers] = (time() + PRICE_LIFETIME, product)
        return product

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(look_up, wanted))


def price_items(items, supplier):
    """Return one row per item with its price at a supplier, or with why there is none."""
    rows = []
    for item, product in zip(items, look_up_products(items, supplier), strict=True):
        row = {'item': item, 'offer': None, 'note': '', 'product': None, 'is_short': False}
        if isinstance(product, SupplierError):
            row['note'] = str(product)
        elif product is None:
            row['note'] = f'{supplier.name} does not know this part number.'
        else:
            row['product'] = product
            in_stock = [offer for offer in product['offers'] if offer.get('available', product['available']) > 0]
            row['offer'] = offer = best_offer(in_stock, item['quantity'])
            if product['offers'] and not in_stock:
                row['note'] = f'Out of stock at {supplier.name}.'
            elif offer is None:
                row['note'] = f'{supplier.name} has no price for this part.'
            else:
                available = offer.get('available', product['available'])
                row['is_short'] = available < offer['quantity']
                row['note'] = offer_note(offer, item['quantity'], available, supplier.name)
        rows.append(row)
    return rows


def price_everywhere(items, suppliers):
    """Return {supplier key: {'supplier', 'currency', 'rows'}} for connected suppliers."""
    prices = {}
    for supplier in suppliers:
        rows = price_items(items, supplier)
        currency = supplier.currency([row['product'] for row in rows])
        prices[supplier.key] = {'supplier': supplier, 'currency': currency, 'rows': rows}
    return prices


def choose_suppliers(items, prices):
    """Return where to buy each item: the user's choice, or else the cheapest supplier that has enough of it."""
    can_compare = len({price['currency'] for price in prices.values() if price['currency']}) < 2
    chosen = []
    for index, item in enumerate(items):
        rows = {key: price['rows'][index] for key, price in prices.items() if price['rows'][index]['offer']}
        if item['supplier'] in rows:
            chosen.append(item['supplier'])
        elif can_compare:
            chosen.append(min(rows, key=lambda key: (rows[key]['is_short'], rows[key]['offer']['total']), default=''))
        else:
            chosen.append(next(iter(rows), ''))
    return chosen, can_compare


def best_offer(offers, quantity):
    """Choose the cheapest packaging for a quantity. Some are sold only from a minimum or in full reels."""
    priced = [priced for priced in (price_offer(offer, quantity) for offer in offers) if priced]
    exact = [offer for offer in priced if offer['quantity'] == quantity]
    return min(exact or priced, key=lambda offer: offer['total'], default=None)


def price_offer(offer, quantity):
    quantity = max(quantity, offer['minimum'])
    if offer['multiple'] > 1:
        quantity = -(-quantity // offer['multiple']) * offer['multiple']
    unit = next((price for from_quantity, price in reversed(offer['prices']) if from_quantity <= quantity), None)
    if unit is None:
        return None
    return {**offer, 'quantity': quantity, 'unit': unit, 'total': unit * quantity + offer['reel_fee']}


def offer_note(offer, wanted, available, supplier_name):
    notes = []
    if offer['quantity'] != wanted:
        notes.append(f'{supplier_name} sells at least {offer["quantity"]:,}.')
    if available < offer['quantity']:
        notes.append(f'Only {available:,} in stock.')
    return ' '.join(notes)


def round_money(amount, currency):
    step = Decimal(1) if currency in WHOLE_CURRENCIES else Decimal('0.01')
    return amount.quantize(step, ROUND_HALF_UP)


def format_money(amount, currency):
    return f'{CURRENCY_SIGNS.get(currency, currency + " ")}{round_money(amount, currency):,}'


def format_unit_price(amount, currency):
    """Return a price per piece. It can be far below a cent, so it keeps the digits that matter."""
    places = max(0 if currency in WHOLE_CURRENCIES else 2, -amount.normalize().as_tuple().exponent)
    return f'{CURRENCY_SIGNS.get(currency, currency + " ")}{amount:,.{places}f}'


def price_summary(items, prices):
    """Return the prices as text, for showing them on the page."""
    chosen, can_compare = choose_suppliers(items, prices)

    def describe(row, currency):
        offer, product = row['offer'], row['product']
        details = {'note': row['note'], 'url': product['url'] if product else ''}
        if offer:
            details |= {
                'unit': format_unit_price(offer['unit'], currency),
                'total': format_money(offer['total'], currency),
                'packaging': offer['packaging'],
            }
        return details

    def add_up(rows, currency):
        totals = (round_money(row['offer']['total'], currency) for row in rows if row['offer'])
        return format_money(sum(totals, Decimal(0)), currency)

    suppliers = {}
    for key, price in prices.items():
        rows, currency = price['rows'], price['currency']
        own = [row for row, choice in zip(rows, chosen, strict=True) if choice == key]
        suppliers[key] = {
            'currency': currency,
            'total': add_up(rows, currency),
            'priced': sum(1 for row in rows if row['offer']),
            'chosen': len(own),
            'chosen_total': add_up(own, currency),
        }
    return {
        'rows': [
            {
                'id': item['id'],
                'supplier': chosen[index],
                'offers': {key: describe(price['rows'][index], price['currency']) for key, price in prices.items()},
            }
            for index, item in enumerate(items)
        ],
        'suppliers': suppliers,
        'can_compare': can_compare,
    }
