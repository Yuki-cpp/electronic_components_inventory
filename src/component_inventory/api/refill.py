"""The refill list: choose quantities, see the suppliers' prices, and create a DigiKey list or a Mouser cart."""

import json
from datetime import UTC, datetime

from flask import Blueprint, request

from ..connection import connect_digikey_account, digikey_site
from ..database import get_db, get_setting, save_settings
from ..digikey import SITES, add_to_list, create_list, list_url
from ..forms import whole_number
from ..mouser import cart_url, create_cart
from ..parts import find_components, get_component
from ..refill import (
    MAX_QUANTITY,
    add_component,
    add_found_part,
    choose_suppliers,
    list_refill_items,
    price_everywhere,
    price_items,
    price_summary,
)
from ..stock_history import write_time
from ..suppliers import NEEDS_ORDER_KEY, SHOPS, connect, ready_suppliers
from ..web import NoAnswerError, SupplierError
from .common import ApiError, body, count_parts, text_field, text_list
from .parts import NOT_FOUND, describe_part

bp = Blueprint('refill', __name__, url_prefix='/api/refill')


@bp.get('')
def show_refill():
    site_name, currency = SITES[digikey_site()]
    items = [
        {**item, 'component': describe_part(item['component']) if item['component'] else None}
        for item in list_refill_items()
    ]
    return {
        'items': items,
        'list_name': f'Refill {datetime.now():%Y-%m-%d %H:%M}',
        'site_name': site_name,
        'currency': currency,
        'max_quantity': MAX_QUANTITY,
    }


@bp.post('/items')
def add_refill_item():
    return add_item(body())


def add_item(form):
    """Add a part of the inventory, or one that was found at a supplier."""
    component_id = text_field(form, 'component_id')
    part_number = text_field(form, 'part_number')
    if component_id:
        component = get_component(component_id)
        if component is None:
            raise ApiError(NOT_FOUND, status=404)
        add_component(component)
    elif part_number:
        numbers = {key: text_field(form, f'{key}_number') or None for key in SHOPS}
        add_found_part(part_number, numbers, text_field(form, 'description'), text_field(form, 'component_type'))
    else:
        raise ApiError('Choose a part.')
    get_db().commit()
    return count_items()


@bp.patch('/items')
def change_refill_items():
    """Change how many to buy of one part, or where to buy it."""
    db = get_db()
    form = body()
    item = text_field(form, 'item')
    if 'quantity' in form:
        quantity = whole_number(form['quantity'])
        if quantity is None or not 0 < quantity <= MAX_QUANTITY:
            raise ApiError(f'Enter a whole number from 1 to {MAX_QUANTITY:,}.')
        db.execute('UPDATE refill_items SET quantity = ? WHERE id = ?', (quantity, item))
    elif 'supplier' in form:
        # An empty choice means the cheapest one. Without an item, the choice is for the whole list.
        supplier_key = text_field(form, 'supplier')
        if supplier_key and supplier_key not in SHOPS:
            raise ApiError('Choose a supplier.')
        db.execute("UPDATE refill_items SET supplier = ? WHERE id = ? OR ? = ''", (supplier_key, item, item))
    else:
        raise ApiError('Choose what to change.')
    db.commit()
    return count_items()


@bp.delete('/items')
def remove_refill_items():
    """Remove one part, by its place on the list or by its ID, or everything with ?all=1."""
    db = get_db()
    if request.args.get('all') == '1':
        items = [dict(row) for row in db.execute('SELECT * FROM refill_items ORDER BY id')]
        if items:
            save_settings(cleared_refill=json.dumps(items))
        db.execute('DELETE FROM refill_items')
    else:
        db.execute(
            'DELETE FROM refill_items WHERE id = ? OR component_id = ?',
            (request.args.get('item'), request.args.get('component_id')),
        )
    db.commit()
    return count_items()


@bp.post('/restore')
def restore_refill_items():
    """Bring back what was on the list before it was cleared. What was added since stays."""
    items = json.loads(get_setting('cleared_refill') or '[]')
    if not items:
        raise ApiError('The refill list can no longer be restored.', status=409)
    db = get_db()
    for item in items:
        if item['component_id'] and get_component(item['component_id']) is None:
            continue
        db.execute(
            f'INSERT OR IGNORE INTO refill_items ({", ".join(item)}) VALUES ({", ".join("?" for _ in item)})',
            list(item.values()),
        )
    db.execute("DELETE FROM settings WHERE name = 'cleared_refill'")
    db.commit()
    return {'message': 'The refill list is back.', **count_items()}


def count_items():
    return {'count': get_db().execute('SELECT COUNT(*) FROM refill_items').fetchone()[0]}


@bp.post('/low')
def add_low_stock():
    form = body()
    if form.get('below') == 'minimum':
        low = find_components({'stock': 'low'})[0]
        texts = ('below their minimum stock', 'No part is below its minimum stock.')
    else:
        limit = whole_number(form.get('limit'))
        if limit is None or limit < 0:
            raise ApiError('Enter a whole number for the stock level.')
        # A part with its own minimum is only low when it is below that.
        components = [component for component in find_components({})[0] if component['minimum_quantity'] is None]
        low = [component for component in components if component['quantity'] <= limit]
        texts = (f'with {limit} or fewer in stock', f'No part without a minimum has {limit} or fewer in stock.')
    waiting = [component for component in low if component['on_order']]
    added = sum(add_component(component) for component in low if not component['on_order'])
    get_db().commit()
    if added:
        message = f'Added {count_parts(added)} {texts[0]}.'
        if waiting:
            message += f' Left out {count_parts(len(waiting))} on order.'
    else:
        message = (
            f'All parts {texts[0]} are already on the list{" or on order" if waiting else ""}.' if low else texts[1]
        )
    return {'message': message, 'added': added}


@bp.get('/prices')
def show_prices():
    items = list_refill_items()
    prices, problems = look_up_prices(items)
    return {'problem': ' '.join(problems), **price_summary(items, prices)}


def look_up_prices(items):
    """Return the prices at every supplier that can be used, and why others cannot. One must not stop the other."""
    suppliers, problems = [], []
    for supplier in ready_suppliers():
        try:
            suppliers.append(connect(supplier.key))
        except SupplierError as error:
            problems.append(f'{supplier.name}: {error}' if len(ready_suppliers()) > 1 else str(error))
    if not suppliers:
        if not problems:
            # Explains what to set up first.
            connect()
        raise SupplierError(' '.join(problems))
    return price_everywhere(items, suppliers), problems


def rows_to_buy(supplier_key, shown):
    """Return the priced rows that are to be bought at a supplier.

    shown has the items the page showed for this supplier, so that exactly those are bought.
    """
    items = list_refill_items()
    name = SHOPS[supplier_key].name
    if shown:
        # Even if another supplier can no longer be reached.
        rows = price_items([item for item in items if str(item['id']) in shown], connect(supplier_key))
    else:
        prices, problems = look_up_prices(items)
        if supplier_key not in prices:
            raise SupplierError(' '.join(problems) or f'Turn on {name} and connect to it in Settings first.')
        chosen, _can_compare = choose_suppliers(items, prices)
        rows = [row for row, choice in zip(prices[supplier_key]['rows'], chosen, strict=True) if choice == supplier_key]
    rows = [row for row in rows if row['offer']]
    if not rows:
        raise SupplierError(f'None of the parts is in stock with a price at {name}.')
    return rows


def lines_to_buy(rows):
    return [(row['offer']['number'], row['item']['part_number'], row['offer']['quantity']) for row in rows]


def remove_bought(rows, supplier_key):
    """Take what was bought off the list, and mark those parts as on order until their order is imported."""
    db = get_db()
    now = write_time(datetime.now(UTC))
    db.executemany(
        'INSERT INTO order_marks (component_id, quantity, supplier, ordered_at) VALUES (?, ?, ?, ?) '
        'ON CONFLICT (component_id) DO UPDATE SET '
        'quantity = quantity + excluded.quantity, supplier = excluded.supplier, ordered_at = excluded.ordered_at',
        [
            (row['item']['component']['id'], row['offer']['quantity'], supplier_key, now)
            for row in rows
            if row['item']['component']
        ],
    )
    db.executemany('DELETE FROM refill_items WHERE id = ?', [(row['item']['id'],) for row in rows])
    db.commit()
    return count_parts(len(rows))


@bp.post('/list')
def make_list():
    """Create a list in the user's DigiKey account. This never places an order."""
    form = body()
    name = text_field(form, 'name')
    if not name:
        raise ApiError('Enter a name for the list.')
    try:
        # Sign in first: without it there is no point in looking up prices.
        account = connect_digikey_account()
        rows = rows_to_buy('digikey', text_list(form, 'items'))
        list_id = create_list(name, get_setting('digikey_account_id'), *account)
    except SupplierError as error:
        raise ApiError(f'No list was created. {error}') from None
    link = {'url': list_url(list_id, rows[0]['product']['url']), 'label': 'Open it on DigiKey'}
    try:
        add_to_list(list_id, lines_to_buy(rows), *account)
    except SupplierError as error:
        raise ApiError(
            f'The list “{name}” was created, but there was a problem: {error} '
            'Check it on DigiKey before you create another one. Your refill list was kept.',
            status=502,
            link=link,
        ) from None
    return {'message': f'The list “{name}” with {remove_bought(rows, "digikey")} was created.', 'link': link}


@bp.post('/cart')
def make_cart():
    """Create a cart in the user's Mouser account. This never places an order."""
    try:
        order_key = get_setting('mouser_order_key')
        if not order_key:
            raise SupplierError(NEEDS_ORDER_KEY)
        rows = rows_to_buy('mouser', text_list(body(), 'items'))
    except SupplierError as error:
        raise ApiError(f'No cart was created. {error}') from None
    link = {'url': cart_url(rows[0]['product']['url']), 'label': 'Open your cart on Mouser'}
    try:
        cart_key, problem = create_cart(lines_to_buy(rows), order_key)
    except NoAnswerError as error:
        text = f'{error} A cart may have been created anyway. Check on Mouser before you try again.'
        raise ApiError(f'{text} Your refill list was kept.', status=502, link=link) from None
    except SupplierError as error:
        raise ApiError(f'No cart was created. {error}') from None
    if problem:
        text = f'A Mouser cart was created, but there was a problem: {problem} Check it before you create another one.'
        raise ApiError(f'{text} Your refill list was kept. The cart key is {cart_key}.', status=502, link=link)
    return {
        'message': f'A Mouser cart with {remove_bought(rows, "mouser")} was created. Its key is {cart_key}.',
        'link': link,
    }
