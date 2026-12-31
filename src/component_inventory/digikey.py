"""DigiKey's official API."""

import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from . import web
from .categories import SEPARATOR, normalize_category
from .web import SupplierError, web_address

API_URL = 'https://api.digikey.com'
# DigiKey's sites and their currencies. Prices and stock rules differ between them.
DEFAULT_SITE = 'US'
SITES = {
    'AU': ('Australia', 'AUD'),
    'AT': ('Austria', 'EUR'),
    'BE': ('Belgium', 'EUR'),
    'CA': ('Canada', 'CAD'),
    'DK': ('Denmark', 'DKK'),
    'FI': ('Finland', 'EUR'),
    'FR': ('France', 'EUR'),
    'DE': ('Germany', 'EUR'),
    'HK': ('Hong Kong', 'HKD'),
    'IN': ('India', 'INR'),
    'IE': ('Ireland', 'EUR'),
    'IT': ('Italy', 'EUR'),
    'JP': ('Japan', 'JPY'),
    'NL': ('Netherlands', 'EUR'),
    'NZ': ('New Zealand', 'NZD'),
    'NO': ('Norway', 'NOK'),
    'PL': ('Poland', 'PLN'),
    'PT': ('Portugal', 'EUR'),
    'SG': ('Singapore', 'SGD'),
    'KR': ('South Korea', 'KRW'),
    'ES': ('Spain', 'EUR'),
    'SE': ('Sweden', 'SEK'),
    'CH': ('Switzerland', 'CHF'),
    'TW': ('Taiwan', 'TWD'),
    'UK': ('United Kingdom', 'GBP'),
    'US': ('United States', 'USD'),
}
FULL_REEL = 1
MAX_REFERENCE = 40
MAX_LIST_LINES = 100
KEY_REFUSED = 'DigiKey did not accept the Client ID and Client Secret. Check them in Settings.'
ORDERS_REFUSED = (
    'DigiKey did not let the app read this order. Orders belong to your DigiKey account: sign in to it in Settings, '
    'under DigiKey account. Also check that your app on developer.digikey.com has the "Order Status" API.'
)
ORDERS_REFUSED_ACCOUNT = (
    'DigiKey did not allow reading orders. Open your app on developer.digikey.com, add the "Order Status" API to it, '
    'then sign out of DigiKey in Settings and in again.'
)
SIGN_IN_ENDED = 'The DigiKey account sign-in has ended. Sign in again in Settings.'
# DigiKey stores sales order numbers in 32 bits.
MAX_SALES_ORDER_ID = 2**31 - 1
ORDER_PAGE_SIZE = 25
ORDER_SEARCH_PAGES = 4
ORDER_SEARCH_YEARS = 3
LISTS_REFUSED = (
    'DigiKey did not allow creating lists. Add the "MyLists" API to your app on developer.digikey.com, then sign out '
    'and in again in Settings.'
)


def request_token(client_id, client_secret):
    """Sign in to DigiKey's official API. Return the access token and its lifetime in seconds."""
    body = urlencode(
        {
            'client_id': client_id,
            'client_secret': client_secret,
            'grant_type': 'client_credentials',
        }
    ).encode()
    reply = call_api(Request(f'{API_URL}/v1/oauth2/token', data=body))
    try:
        return reply['access_token'], int(reply.get('expires_in', 0))
    except (KeyError, TypeError, ValueError):
        raise SupplierError('DigiKey sent an unexpected reply.') from None


def find_product(part_number, client_id, token, site):
    """Return what DigiKey knows about a DigiKey or manufacturer part number, or None if it does not know it."""
    headers = api_headers(client_id, token, site)
    reply = call_api(
        Request(f'{API_URL}/products/v4/search/{quote(part_number, safe="")}/productdetails', headers=headers)
    )
    try:
        product = reply.get('Product')
        if not product:
            # The address above does not work for part numbers with a comma, such as "BAT54S,215". A search does.
            reply = call_api(
                json_request(
                    '/products/v4/search/keyword', {'Keywords': part_number, 'Limit': 1}, client_id, token, site
                )
            )
            product = next(iter(reply.get('ExactMatches') or []), None)
        if not product:
            return None
        details = read_product(product)
        return {**details, 'part_number': details['part_number'] or part_number}
    except (AttributeError, InvalidOperation, KeyError, TypeError):
        raise SupplierError('DigiKey sent an unexpected reply.') from None


def find_first_product(numbers, client_id, token, site):
    """Try part numbers in order. DigiKey's own come first, because they always mean exactly one part."""
    for number in numbers:
        product = find_product(number, client_id, token, site) if number else None
        if product:
            return product
    return None


def read_product(product):
    # DigiKey writes "-" where a specification does not apply.
    attributes = {
        parameter['ParameterText']: parameter['ValueText'].strip()
        for parameter in product.get('Parameters') or []
        if (parameter.get('ValueText') or '').strip() not in ('', '-')
    }
    levels = []
    level = product.get('Category')
    while level:
        levels.append(level['Name'])
        level = next(iter(level.get('ChildCategories') or []), None)
    component_type = type_from_category(levels)
    return {
        'supplier': 'digikey',
        'part_number': product.get('ManufacturerProductNumber') or '',
        'manufacturer': (product.get('Manufacturer') or {}).get('Name') or '',
        'description': (product.get('Description') or {}).get('ProductDescription') or '',
        'component_type': component_type,
        'category': tidy_category(levels, component_type),
        'attributes': attributes,
        'datasheet_url': web_address(product.get('DatasheetUrl')),
        'url': web_address(product.get('ProductUrl')),
        'available': int(product.get('QuantityAvailable') or 0),
        'offers': [read_offer(variation) for variation in product.get('ProductVariations') or []],
    }


def read_offer(variation):
    """Return one of the packagings a part is sold in. Prices come as (from this quantity, price per piece)."""
    packaging = variation.get('PackageType') or {}
    prices = variation.get('MyPricing') or variation.get('StandardPricing') or []
    return {
        'number': variation['DigiKeyProductNumber'],
        'packaging': packaging.get('Name') or '',
        'minimum': variation.get('MinimumOrderQuantity') or 1,
        'multiple': (variation.get('StandardPackage') or 1) if packaging.get('Id') == FULL_REEL else 1,
        'reel_fee': Decimal(str(variation.get('DigiReelFee') or 0)),
        'prices': sorted((price['BreakQuantity'], Decimal(str(price['UnitPrice']))) for price in prices),
    }


def search_category(category, filters, sort, limit, client_id, token, site):
    """Search the parts in stock in one of DigiKey's categories.

    filters holds the allowed value numbers by parameter number. The reply also tells which there are.
    """
    options = {
        'CategoryFilter': [{'Id': category}],
        'SearchOptions': ['InStock'],
        'MarketPlaceFilter': 'ExcludeMarketPlace',
    }
    if filters:
        options['ParameterFilterRequest'] = {
            'CategoryFilter': {'Id': category},
            'ParameterFilters': [
                {'ParameterId': parameter, 'FilterValues': [{'Id': value} for value in values]}
                for parameter, values in filters.items()
            ],
        }
    reply = call_api(
        json_request(
            '/products/v4/search/keyword',
            {
                'Keywords': '',
                'Limit': limit,
                'FilterOptionsRequest': options,
                'SortOptions': {'Field': sort[0], 'SortOrder': sort[1]},
            },
            client_id,
            token,
            site,
        )
    )
    try:
        found = [read_product(product) for product in reply.get('Products') or []]
        products = [product for product in found if product['available'] > 0]
        return {
            'products': products,
            # Now and then something without stock slips through DigiKey's own filter.
            'count': max(0, (reply.get('ProductsCount') or 0) - len(found) + len(products)),
            'filters': {
                parameter['ParameterName']: {
                    'id': parameter['ParameterId'],
                    'values': [(value['ValueId'], value['ValueName']) for value in parameter['FilterValues']],
                }
                for parameter in (reply.get('FilterOptions') or {}).get('ParametricFilters') or []
            },
        }
    except (AttributeError, InvalidOperation, KeyError, TypeError):
        raise SupplierError('DigiKey sent an unexpected reply.') from None


def sign_in_url(client_id, callback, state):
    """Return the DigiKey page where the user allows the app to use their account."""
    query = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': callback, 'state': state}
    return f'{API_URL}/v1/oauth2/authorize?{urlencode(query)}'


def exchange_code(client_id, client_secret, code, callback):
    """Turn the code from the sign-in page into tokens for the user's account."""
    return request_user_token(
        {
            'client_id': client_id,
            'client_secret': client_secret,
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': callback,
        },
        'DigiKey did not accept the sign-in. The address only works for one minute, and the OAuth Callback must be '
        'exactly the one in your DigiKey app. Try again.',
    )


def refresh_user_token(client_id, client_secret, refresh_token):
    return request_user_token(
        {
            'client_id': client_id,
            'client_secret': client_secret,
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token,
        },
        SIGN_IN_ENDED,
    )


def request_user_token(fields, refused):
    reply = call_api(Request(f'{API_URL}/v1/oauth2/token', data=urlencode(fields).encode()), refused=refused)
    try:
        return {
            'access_token': reply['access_token'],
            'refresh_token': reply['refresh_token'],
            'lifetime': int(reply.get('expires_in', 0)),
        }
    except (KeyError, TypeError, ValueError):
        raise SupplierError('DigiKey sent an unexpected reply.') from None


def create_list(name, account_id, client_id, token, site):
    """Create an empty list under myLists in the user's DigiKey account and return its id."""
    content = {
        'ListName': name,
        'CreatedBy': 'Component Inventory',
        'Tags': [],
        'Source': 'other',
        # Keep the packaging and the quantities whose prices were shown. DigiKey refuses settings without
        # ColumnPreferences, although its documentation calls them optional.
        'ListSettings': {
            'Visibility': 'Private',
            'PackagePreference': 'EnteredPartNumber',
            'ColumnPreferences': [],
            'AutoCorrectQuantities': False,
            'AttritionEnabled': False,
            'AutoPopulateCref': False,
        },
    }
    request = json_request('/mylists/v1/lists', content, client_id, token, site)
    if account_id:
        request.add_header('X-DIGIKEY-Account-Id', account_id)
    list_id = call_api(request, refused=LISTS_REFUSED, explain=True)
    if not isinstance(list_id, str) or not list_id:
        raise SupplierError('DigiKey sent an unexpected reply.')
    return list_id


def list_url(list_id, product_url):
    """Return a list's page on DigiKey's website for the country that `product_url`, one of its parts, belongs to.

    DigiKey's reply has no address. This is the format of its "Share list" links, which end in the list's id. For an id
    that looks different, it returns the page with all lists.
    """
    host = urlsplit(product_url).hostname or ''
    if not re.fullmatch(r'www\.digikey\.(com?\.)?[a-z]{2,3}', host):
        host = 'www.digikey.com'
    page = f'https://{host}/en/mylists/'
    return f'{page}list/{list_id}' if re.fullmatch(r'[A-Z0-9]{10}', list_id) else page


def add_to_list(list_id, lines, client_id, token, site):
    """Add (DigiKey number, our reference, quantity) lines to a list."""
    path = f'/mylists/v1/lists/{quote(list_id, safe="")}/parts'
    for start in range(0, len(lines), MAX_LIST_LINES):
        parts = [
            {
                'RequestedPartNumber': number,
                'CustomerReference': reference[:MAX_REFERENCE],
                'Quantities': [{'Quantity': quantity}],
            }
            for number, reference, quantity in lines[start : start + MAX_LIST_LINES]
        ]
        # DigiKey answers with an id for each part it added.
        added = call_api(json_request(path, parts, client_id, token, site), refused=LISTS_REFUSED, explain=True)
        if not isinstance(added, list) or len(added) != len(parts):
            raise SupplierError('Some parts may be missing from it.')


def json_request(path, content, client_id, token, site):
    headers = {**api_headers(client_id, token, site), 'Content-Type': 'application/json'}
    return Request(f'{API_URL}{path}', headers=headers, data=json.dumps(content).encode())


def find_order_lines(order_number, client_id, token, site, account_id='', signed_in=False):
    """Return the parts in one of the user's orders, in the same form as parse_sales_order_pdf.

    `order_number` is a sales order number, or the number of an order on DigiKey's website, which can hold several sales
    orders. With `signed_in`, the token is for the user's own account. Otherwise it is the app's own, and DigiKey only
    shows the orders of `account_id`.
    """
    headers = api_headers(client_id, token, site)
    if account_id:
        headers['X-DIGIKEY-Account-Id'] = account_id
    refused = ORDERS_REFUSED_ACCOUNT if signed_in else ORDERS_REFUSED
    number = int(order_number)
    can_search = signed_in or bool(account_id)
    sales_orders, first_error = [], None
    # DigiKey refuses a sales order number that is too large instead of saying that it does not know it.
    if number <= MAX_SALES_ORDER_ID:
        try:
            reply = call_api(
                Request(f'{API_URL}/orderstatus/v4/salesorder/{number}', headers=headers), refused=refused, explain=True
            )
        except SupplierError as error:
            # DigiKey may also refuse the number of a whole order like this, which the history can still find.
            if not can_search:
                raise
            first_error, reply = error, {}
        sales_orders = [reply] if reply else []
    if not sales_orders and can_search:
        try:
            sales_orders = find_sales_orders(number, headers, refused)
        except SupplierError:
            # What went wrong while searching is the real problem, not that the number is no sales order.
            raise
        if not sales_orders and first_error:
            raise first_error
    try:
        # The reply also holds names and addresses. Only the parts are kept.
        lines = [
            {
                'supplier': 'digikey',
                'supplier_part_number': line.get('DigiKeyProductNumber') or '',
                'manufacturer_part_number': line.get('ManufacturerProductNumber') or line['DigiKeyProductNumber'],
                'manufacturer': '',
                'description': line.get('Description') or '',
                'ordered_quantity': line['QuantityOrdered'],
                'available_quantity': line['QuantityOrdered'] - (line.get('QuantityBackOrder') or 0),
                'backordered_quantity': line.get('QuantityBackOrder') or 0,
            }
            for sales_order in sales_orders
            for line in sales_order.get('LineItems') or []
            if (line.get('ManufacturerProductNumber') or line.get('DigiKeyProductNumber'))
            and (line.get('QuantityOrdered') or 0) > 0
        ]
    except (AttributeError, KeyError, TypeError):
        raise SupplierError('DigiKey sent an unexpected reply.') from None
    return [{'line_number': number, **line} for number, line in enumerate(lines, 1)]


def find_sales_orders(order_number, headers, refused, today=None):
    """Look for a website order number in the order history, newest first, and return its sales orders.

    DigiKey's website shows the number of the whole order, but only a sales order can be opened by its number.
    """
    today = today or date.today()
    for year in range(ORDER_SEARCH_YEARS):
        query = {
            'StartDate': (today - timedelta(days=365 * (year + 1))).isoformat(),
            'EndDate': (today - timedelta(days=365 * year)).isoformat(),
            'PageSize': ORDER_PAGE_SIZE,
        }
        seen = 0
        for page in range(1, ORDER_SEARCH_PAGES + 1):
            url = f'{API_URL}/orderstatus/v4/orders?{urlencode({**query, "PageNumber": page})}'
            reply = call_api(Request(url, headers=headers), refused=refused, explain=True)
            try:
                orders = reply.get('Orders') or []
                total = reply.get('TotalOrders')
                for order in orders:
                    for sales_order in order.get('SalesOrders') or []:
                        if isinstance(sales_order, dict) and sales_order.get('SalesOrderId') == order_number:
                            return [complete_sales_order(sales_order, headers, refused)]
                    if order.get('OrderNumber') == order_number:
                        if not order.get('SalesOrders'):
                            raise SupplierError(
                                f'DigiKey has no sales orders for order {order_number} yet. Try again later.'
                            )
                        return [
                            complete_sales_order(sales_order, headers, refused)
                            for sales_order in order.get('SalesOrders') or []
                        ]
            except (AttributeError, TypeError):
                raise SupplierError('DigiKey sent an unexpected reply.') from None
            seen += len(orders)
            # DigiKey may send fewer than were asked for, so the total counts when it says one.
            if not orders or (seen >= total if isinstance(total, int) else len(orders) < ORDER_PAGE_SIZE):
                break
    return []


def complete_sales_order(sales_order, headers, refused):
    """Return a sales order with its lines, which the order history may leave out."""
    if not isinstance(sales_order, dict):
        raise SupplierError('DigiKey sent an unexpected reply.')
    if sales_order.get('LineItems'):
        return sales_order
    number = sales_order.get('SalesOrderId')
    if not isinstance(number, int):
        raise SupplierError('DigiKey sent an unexpected reply.')
    request = Request(f'{API_URL}/orderstatus/v4/salesorder/{number}', headers=headers)
    found = call_api(request, refused=refused, explain=True)
    if not found:
        # Its lines would be missing from the import without a word.
        raise SupplierError(
            f'DigiKey did not send sales order {number} of this order. Try again later, or import its PDF.'
        )
    return found


def call_api(request, refused=KEY_REFUSED, explain=False):
    """Send a request to DigiKey. An unknown part or order gives an empty reply.

    refused is the message for when DigiKey does not allow the request. With explain, DigiKey's own reason for not
    accepting what was sent is used instead when it gives one.
    """
    request.add_header('Accept', 'application/json')
    try:
        with web.send(request) as response:
            return json.loads(response.read(5_000_000))
    except HTTPError as error:
        if error.code == 404:
            return {}
        reason = read_reason(error) if explain and error.code == 400 else ''
        if reason:
            raise SupplierError(f'DigiKey says: {reason}') from None
        if error.code in (400, 401, 403):
            raise SupplierError(refused) from None
        if error.code == 429:
            raise SupplierError("DigiKey's request limit was reached. Try again later.") from None
        raise SupplierError(f'DigiKey answered with error {error.code}.') from None
    except (OSError, HTTPException):
        raise SupplierError('Could not reach DigiKey.') from None
    except ValueError:
        raise SupplierError('DigiKey sent an unexpected reply.') from None


def read_reason(error):
    try:
        reply = json.loads(error.read(20_000))
        # The APIs of DigiKey use different names for it. Every wrong field is worth showing, not only the first.
        fields = [str(error.get('Message') or '') for error in reply.get('ValidationErrors') or []]
        reason = reply.get('ErrorDetails') or reply.get('ErrorMessage') or reply.get('detail') or reply.get('title')
        return (' '.join(filter(None, fields)) or str(reason or ''))[:300]
    except (AttributeError, OSError, ValueError):
        return ''


def api_headers(client_id, token, site):
    return {
        'X-DIGIKEY-Client-Id': client_id,
        'Authorization': f'Bearer {token}',
        'X-DIGIKEY-Locale-Site': site,
        'X-DIGIKEY-Locale-Language': 'en',
        'X-DIGIKEY-Locale-Currency': SITES[site][1],
    }


def type_from_category(levels):
    """Choose the component type from DigiKey's category, given from the top level down."""
    top, last = (levels[0], levels[-1]) if levels else ('', '')
    if top in ('Resistors', 'Capacitors'):
        return top
    if top.startswith('Inductors'):
        return 'Inductors'
    if 'Diodes' in levels and re.search(r'^Single|Arrays$', last):
        return 'Diodes'
    if top == 'Optoelectronics' and last.startswith('LED Indication'):
        return 'LEDs'
    return 'Others'


def tidy_category(levels, component_type):
    """Join DigiKey's category levels, leaving out the ones that only repeat or pad the part's group."""
    levels = [re.sub(r'\s*\([A-Z][A-Za-z]*\)$', '', level) for level in levels]
    if component_type == 'Diodes':
        levels = levels[levels.index('Diodes') :]
    elif component_type in ('Inductors', 'LEDs'):
        levels[0] = component_type
    elif len(levels) > 2 and levels[0] == 'Integrated Circuits':
        # "Integrated Circuits - Embedded - Microcontrollers" says no more than without "Embedded".
        del levels[1]
    return normalize_category(SEPARATOR.join(levels))


def search_url(part_number):
    return f'https://www.digikey.com/en/products/result?keywords={quote(part_number)}'
