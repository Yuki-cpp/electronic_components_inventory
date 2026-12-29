"""Mouser's official API: https://api.mouser.com/api/docs/ui/index

Mouser gives out two keys: one for searching, and one for carts and past orders. This never uses the part of the API
that places orders.
"""

import json
import re
from decimal import Decimal
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from . import web
from .categories import SEPARATOR, normalize_category
from .web import NoAnswerError, SupplierError, web_address

API_URL = 'https://api.mouser.com/api/v1'
MAX_NUMBERS = 10
MAX_RESULTS = 50
MAX_CART_LINES = 100
MAX_CART_SIZE = 399
MAX_REFERENCE = 21
MAX_WEB_ORDER = 2**31 - 1
SEARCH_KEY_REFUSED = 'Mouser did not accept the Search API key. Check it in Settings.'
ORDER_KEY_REFUSED = 'Mouser did not accept the key for carts and orders. Check it in Settings.'
UNEXPECTED = 'Mouser sent an unexpected reply.'
# About how the part is packed, not about the part.
PACKING_ATTRIBUTES = ('packaging', 'standard pack qty')
# The first pattern that is found in Mouser's category decides.
TYPE_PATTERNS = (
    ('Others', r'\b(Kits?|Drivers?|Modules|Lighting|Mounting|Hardware|Bridge|TVS|ESD|Thermistors|Holders)\b'),
    ('Resistors', r'\bResistors?\b'),
    ('Capacitors', r'\bCapacitors?\b'),
    ('Inductors', r'\bInductors?\b'),
    ('LEDs', r'\bLEDs?\b|\bInfrared Emitters\b'),
    ('Diodes', r'^(Schottky|Zener|Rectifiers|Small Signal Switching) ?(Diodes)?|^Diodes - General'),
)


def find_products(wanted, key):
    """Look up many parts with few requests, because Mouser allows only 30 a minute.

    wanted has a tuple of part numbers for each part, best first. Return {tuple: product, None or SupplierError}.
    """
    results = {}
    waiting = dict.fromkeys(wanted)
    for place in range(max(map(len, waiting), default=0)):
        numbers = {numbers: numbers[place] for numbers in waiting if place < len(numbers)}
        searchable = dict.fromkeys(number for number in numbers.values() if can_search(number))
        try:
            parts = search_numbers(list(searchable), key)
        except SupplierError as error:
            # The rest would fail too, or use up more of the requests that Mouser allows.
            return {numbers: results.get(numbers, error) for numbers in wanted}
        for candidate, number in numbers.items():
            product = pick_product(parts, number) if number in searchable else None
            if product:
                results[candidate] = product
                del waiting[candidate]
    return {numbers: results.get(numbers) for numbers in wanted}


def can_search(number):
    return bool(number) and 3 <= len(number) <= 40 and '|' not in number


def search_numbers(numbers, key):
    """Return all parts with one of these Mouser or manufacturer part numbers."""
    parts = []
    for start in range(0, len(numbers), MAX_NUMBERS):
        group = numbers[start : start + MAX_NUMBERS]
        try:
            found = search_group(group, key)
        except RefusedError:
            if len(group) == 1:
                raise
            # One odd number must not take the others with it.
            parts += search_one_by_one(group, key)
            continue
        parts += found
        if len(found) >= MAX_RESULTS and len(group) > 1:
            # Mouser stops after 50 parts, so some numbers may have been left out.
            for number in group:
                if not pick_product(found, number):
                    parts += search_group([number], key)
    return parts


def search_one_by_one(numbers, key):
    parts, refusals = [], []
    for number in numbers:
        try:
            parts += search_group([number], key)
        except RefusedError as error:
            refusals.append(error)
    if len(refusals) == len(numbers):
        raise refusals[0]
    return parts


def search_group(numbers, key):
    content = {'SearchByPartRequest': {'mouserPartNumber': '|'.join(numbers), 'partSearchOptions': 'Exact'}}
    return read_parts(call_api('/search/partnumber', key, SEARCH_KEY_REFUSED, content))[0]


def search_keyword(keyword, key):
    """Return the parts in stock that Mouser finds for some words, and how many there are in all."""
    content = {
        'SearchByKeywordRequest': {
            'keyword': keyword,
            'records': MAX_RESULTS,
            'startingRecord': 0,
            'searchOptions': 'InStock',
        }
    }
    return read_parts(call_api('/search/keyword', key, SEARCH_KEY_REFUSED, content))


def read_parts(reply):
    try:
        found = reply.get('SearchResults') or {}
        # Parts that Mouser lists but does not sell have "N/A" as their number.
        parts = [read_part(part) for part in found.get('Parts') or []]
        return parts, int(found.get('NumberOfResult') or len(parts))
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
        raise SupplierError(UNEXPECTED) from None


def read_part(part):
    category = (part.get('Category') or '').strip()
    component_type = type_from_category(category)
    attributes = {}
    for attribute in part.get('ProductAttributes') or []:
        name = (attribute.get('AttributeName') or '').strip()
        value = (attribute.get('AttributeValue') or '').strip()
        if name and value not in ('', '-') and name.casefold() not in PACKING_ATTRIBUTES:
            attributes[name] = f'{attributes[name]}, {value}' if name in attributes else value
    prices = [
        (int(price['Quantity']), amount)
        for price in part.get('PriceBreaks') or []
        if (amount := read_price(price.get('Price'), price.get('RawPrice')))
    ]
    number = (part.get('MouserPartNumber') or '').strip()
    available = read_number(part.get('AvailabilityInStock') or part.get('Availability'), 0)
    currency = next((price['Currency'] for price in part.get('PriceBreaks') or [] if price.get('Currency')), '')
    offer = {
        'number': number,
        'packaging': '',
        'minimum': max(1, read_number(part.get('Min'), 1)),
        'multiple': max(1, read_number(part.get('Mult'), 1)),
        'reel_fee': Decimal(0),
        'prices': sorted(prices),
        'available': available,
    }
    return {
        'supplier': 'mouser',
        'part_number': (part.get('ManufacturerPartNumber') or '').strip(),
        'manufacturer': (part.get('Manufacturer') or '').strip(),
        'description': (part.get('Description') or '').strip(),
        'component_type': component_type,
        'category': tidy_category(category, component_type),
        'attributes': attributes,
        'datasheet_url': web_address(part.get('DataSheetUrl')),
        'url': web_address(part.get('ProductDetailUrl')),
        'available': available,
        'currency': {'RMB': 'CNY'}.get(currency, currency),
        'offers': [offer] if number and number != 'N/A' else [],
    }


def pick_product(parts, number):
    """Choose the part with this number. Mouser's own number means exactly one part, a manufacturer's may not."""
    for simplify in (str.casefold, lambda text: re.sub(r'[\W_]', '', text).casefold()):
        wanted = simplify(number)
        if not wanted:
            return None
        own = [part for part in parts for offer in part['offers'] if simplify(offer['number']) == wanted]
        if own:
            return own[0]
        same = [part for part in parts if simplify(part['part_number']) == wanted]
        if same:
            # Several makers can use one number. Prefer one that can be bought now.
            best = max(same, key=lambda part: (any(offer['prices'] for offer in part['offers']), part['available'] > 0))
            offers = {
                offer['number']: offer
                for part in same
                if part['manufacturer'] == best['manufacturer']
                for offer in part['offers']
            }
            return {**best, 'offers': list(offers.values())}
    return None


def read_number(value, default):
    """Read an amount such as "5000" or "5,000 In Stock"."""
    match = re.match(r'\s*(\d[\d.,\s]*)', str(value or ''))
    return int(re.sub(r'\D', '', match.group(1))) if match else default


def read_price(text, raw=None):
    """Read a price, which Mouser writes as in the account's country: "$1,234.50", "1.234,50 €" or "0,091 €".

    Return None if there is none, as when Mouser asks for a quote.
    """
    text = str(text or '').strip()
    digits = re.sub(r'[^\d.,]', '', text).strip('.,')
    if not digits:
        return None
    last = max(digits.rfind('.'), digits.rfind(','))
    if last < 0:
        return Decimal(digits) or None
    separator = digits[last]
    decimal = Decimal(re.sub(r'\D', '', digits[:last]) + '.' + digits[last + 1 :])
    whole = Decimal(re.sub(r'\D', '', digits))
    if ('.' in digits and ',' in digits) or len(digits) - last != 4 or digits.startswith('0'):
        price = decimal
    elif digits.count(separator) > 1:
        price = whole
    elif raw:
        # "1,234" can mean two things. The plain number that comes along tells which.
        price = min((decimal, whole), key=lambda amount: abs(amount - Decimal(str(raw))))
    else:
        # Countries that write the currency last use a decimal comma.
        price = decimal if (separator == ',') == (not text[-1].isdigit()) else whole
    return price or None


def type_from_category(category):
    return next((kind for kind, pattern in TYPE_PATTERNS if re.search(pattern, category)), 'Others')


def tidy_category(category, component_type):
    """Put Mouser's category, such as "Thick Film Resistors - SMD", under the part's group."""
    if component_type != 'Others' and category != component_type:
        category = f'{component_type}{SEPARATOR}{category}'
    return normalize_category(category)


def find_order_lines(order_number, key):
    """Return the parts in one of the account's orders, in the same form as parse_sales_order_pdf."""
    attempts = [('/orderhistory/salesOrderNumber', 'salesOrderNumber')]
    if int(order_number) <= MAX_WEB_ORDER:
        attempts.append(('/orderhistory/webOrderNumber', 'webOrderNumber'))
    refusals, problem = 0, None
    for path, name in attempts:
        try:
            reply = call_api(path, key, ORDER_KEY_REFUSED, **{name: order_number})
        except RefusedError as error:
            refusals += 1
            problem = problem or error
            continue
        try:
            # The reply also holds names and addresses. Only the parts are kept.
            lines = [read_order_line(line) for line in reply.get('OrderLines') or []]
            # The labels on the bags can have the other of the two numbers.
            numbers = [str(reply.get(name) or '') for name in ('SalesOrderId', 'WebOrderId')]
            other = next((number for number in numbers if number.strip('0') and number != order_number), '')
        except (AttributeError, KeyError, TypeError):
            raise SupplierError(UNEXPECTED) from None
        lines = [line for line in lines if line['manufacturer_part_number'] and line['ordered_quantity'] > 0]
        if lines:
            return [{'line_number': number, 'other_number': other, **line} for number, line in enumerate(lines, 1)]
    if refusals == len(attempts):
        raise problem
    return []


def read_order_line(line):
    product = line.get('ProductInfo') or {}
    number = product.get('MouserPartNumber') or ''
    quantity = line.get('Quantity') or 0
    return {
        'supplier': 'mouser',
        'supplier_part_number': number,
        'manufacturer_part_number': product.get('ManufacturerPartNumber') or number,
        'manufacturer': product.get('ManufacturerName') or '',
        'description': product.get('PartDescription') or '',
        'ordered_quantity': quantity,
        # Mouser does not tell what is still to be delivered.
        'available_quantity': quantity,
        'backordered_quantity': 0,
    }


def check_order_key(key):
    """Ask for something harmless that only works with the key for carts and orders."""
    call_api('/orderhistory/ByDateFilter', key, ORDER_KEY_REFUSED, dateFilter='Today')


def create_cart(lines, key):
    """Put (Mouser number, our reference, quantity) lines into a new cart. This never places an order.

    Return the cart's key, and what is wrong with the cart, if anything.
    """
    if len(lines) > MAX_CART_SIZE:
        raise SupplierError(f'A Mouser cart holds at most {MAX_CART_SIZE} parts.')
    cart_key = ''
    for start in range(0, len(lines), MAX_CART_LINES):
        content = {
            'CartItems': [
                {
                    'MouserPartNumber': number,
                    'Quantity': quantity,
                    'CustomerPartNumber': reference.replace('*', '')[:MAX_REFERENCE],
                }
                for number, reference, quantity in lines[start : start + MAX_CART_LINES]
            ]
        }
        if cart_key:
            # Without a key, Mouser makes a new cart.
            content['CartKey'] = cart_key
        try:
            reply = call_api('/cart/items/insert', key, ORDER_KEY_REFUSED, content, keep_errors=True)
        except SupplierError as error:
            if not cart_key:
                raise
            return cart_key, str(error)
        try:
            cart_key = reply.get('CartKey') or cart_key
            if not re.search('[1-9a-f]', cart_key, re.IGNORECASE):
                raise SupplierError(describe_errors(reply.get('Errors')) or UNEXPECTED)
            problem = check_cart(reply, lines[: start + MAX_CART_LINES])
        except (AttributeError, KeyError, TypeError):
            return cart_key, UNEXPECTED
        if problem:
            return cart_key, problem
    return cart_key, ''


def check_cart(reply, lines):
    """Compare a cart with what should be in it. Return what is wrong as text."""
    problems = [describe_errors(reply.get('Errors'))]
    items = {}
    for item in reply.get('CartItems') or []:
        number = item['MouserPartNumber'].casefold()
        items[number] = items.get(number, 0) + (item.get('Quantity') or 0)
        problem = describe_errors(item.get('Errors'))
        if problem:
            problems.append(f'{item["MouserPartNumber"]}: {problem}')
    wanted = {}
    for number, _reference, quantity in lines:
        wanted[number] = wanted.get(number, 0) + quantity
    missing = [number for number in wanted if number.casefold() not in items]
    changed = [number for number in wanted if items.get(number.casefold(), wanted[number]) != wanted[number]]
    if missing:
        problems.append(f'Missing from it: {", ".join(missing)}.')
    if changed:
        problems.append(f'Other quantities than asked for: {", ".join(changed)}.')
    return ' '.join(dict.fromkeys(filter(None, problems)))[:600]


def cart_url(product_url):
    """Return the cart page on Mouser's website for the country that `product_url`, one of its parts, belongs to."""
    host = urlsplit(product_url).hostname or ''
    if not re.fullmatch(r'([a-z]{2}|www)\.mouser\.(com?\.)?[a-z]{2,3}', host):
        host = 'www.mouser.com'
    return f'https://{host}/Cart/'


def search_url(part_number):
    return f'https://www.mouser.com/c/?q={quote(part_number, safe="")}'


class RefusedError(SupplierError):
    """Mouser refused the request for another reason than the key or its limits."""


def call_api(path, key, refused, content=None, keep_errors=False, **query):
    """Send a request to Mouser. Something unknown gives an empty reply.

    Mouser takes the key only as part of the address, so the address must never end up in a message. It often reports
    errors in an ordinary reply. With keep_errors those are left to the caller, except for a refused key.
    """
    request = Request(f'{API_URL}{path}?{urlencode({"apiKey": key, **query})}', headers={'Accept': 'application/json'})
    if content is not None:
        request.data = json.dumps(content).encode()
        request.add_header('Content-Type', 'application/json')
    status = 200
    try:
        with web.send(request) as response:
            data = response.read(20_000_000)
    except HTTPError as error:
        status = error.code
        try:
            data = error.read(20_000)
        except (OSError, HTTPException):
            data = b''
    except (OSError, HTTPException):
        raise NoAnswerError('Could not reach Mouser.') from None
    try:
        reply = json.loads(data)
    except ValueError:
        reply = None
    errors = reply.get('Errors') if isinstance(reply, dict) else None
    text = json.dumps(errors or reply or '').casefold()
    has_failed = status != 200 or errors
    if status == 429 or has_failed and re.search(r'too ?many|maxcall|max call|limit (was )?exceed', text):
        raise SupplierError("Mouser's request limit was reached. Try again in a minute, or tomorrow.")
    if status in (401, 403) or errors and ('invalididentifier' in text or 'api key' in text):
        raise SupplierError(refused)
    if status == 404:
        return {}
    if status != 200:
        reason = describe_errors(errors or [reply])
        raise SupplierError(f'Mouser says: {reason}' if reason else f'Mouser answered with error {status}.')
    if not isinstance(reply, dict):
        raise SupplierError(UNEXPECTED)
    if errors and not keep_errors:
        raise RefusedError(f'Mouser says: {describe_errors(errors) or "the request was refused."}')
    return reply


def describe_errors(errors):
    """Return Mouser's reasons as text."""
    texts = [str(error.get('Message') or error.get('Code') or '') for error in errors or [] if isinstance(error, dict)]
    return ' '.join(filter(None, dict.fromkeys(texts)))[:300]
