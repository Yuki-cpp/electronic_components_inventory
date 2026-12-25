"""A stand-in for Mouser, for tests of everything that talks to its API.

It follows the definition at https://api.mouser.com/api/docs/V1, and what Mouser really answers to a wrong key.
"""

import io
import json
import re
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

SEARCH_KEY = 'search-key-1234'
ORDER_KEY = 'order-key-5678'
CART_KEY = '0f8fad5b-d9cb-469f-a165-70867728950e'
NO_CART = '00000000-0000-0000-0000-000000000000'
ENDPOINTS = {
    '/search/partnumber': ('numbers', 'POST', SEARCH_KEY),
    '/search/keyword': ('keyword', 'POST', SEARCH_KEY),
    '/cart/items/insert': ('cart', 'POST', ORDER_KEY),
    '/orderhistory/salesOrderNumber': ('sales_order', 'GET', ORDER_KEY),
    '/orderhistory/webOrderNumber': ('web_order', 'GET', ORDER_KEY),
    '/orderhistory/ByDateFilter': ('orders', 'GET', ORDER_KEY),
}


def error(message, **fields):
    return {'Id': 0, 'Code': 'Invalid', 'Message': message, 'ResourceKey': '', 'PropertyName': '', **fields}


WRONG_KEY = error('Invalid unique identifier.', ResourceKey='InvalidIdentifier', PropertyName='API Key')


def part(number, prices=((1, '$0.10'), (100, '$0.012')), available=5000, currency='USD', **fields):
    """Return a part in the form of Mouser's replies."""
    return {
        'Availability': f'{available} In Stock' if available else 'None',
        'AvailabilityInStock': str(available) if available else None,
        'DataSheetUrl': '',
        'Description': 'Thick Film Resistors - SMD 0603 10Kohms 1% 0.1W',
        'Category': 'Thick Film Resistors - SMD',
        'Manufacturer': 'Example Inc.',
        'ManufacturerPartNumber': number,
        'Min': '1',
        'Mult': '1',
        'MouserPartNumber': f'999-{number}',
        'ProductAttributes': [
            {'AttributeName': 'Packaging', 'AttributeValue': 'Reel'},
            {'AttributeName': 'Packaging', 'AttributeValue': 'Cut Tape'},
        ],
        'PriceBreaks': [{'Quantity': start, 'Price': price, 'Currency': currency} for start, price in prices],
        'ProductDetailUrl': f'https://www.mouser.com/ProductDetail/{number}',
        **fields,
    }


class FakeMouser:
    """Replaces urlopen. Set replies to an HTTP error code, an exception or a reply to change what happens."""

    def __init__(self, *parts, orders=None, **replies):
        self.parts = parts
        self.orders = orders or {}
        self.replies = replies
        self.requests = []
        self.cart = {}

    def sent(self, kind):
        return [content for found, content in self.requests if found == kind]

    def __call__(self, request, timeout):
        address = urlsplit(request.full_url)
        assert (address.scheme, address.netloc) == ('https', 'api.mouser.com'), address.netloc
        # Anything else, such as placing an order, fails here.
        kind, method, right_key = ENDPOINTS[address.path.removeprefix('/api/v1')]
        assert request.get_method() == method
        query = {name: values[0] for name, values in parse_qs(address.query, strict_parsing=True).items()}
        content = json.loads(request.data) if request.data else query
        self.requests.append((kind, content))
        reply = self.replies.get(kind)
        if reply is None and query['apiKey'] != right_key:
            is_search = right_key == SEARCH_KEY
            refused = {'Message': 'Authorization has been denied for this request.'}
            reply = {'Errors': [WRONG_KEY], 'SearchResults': None} if is_search else (401, refused)
        if reply is None:
            reply = getattr(self, f'reply_{kind}')(content)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, tuple):
            code, details = reply
            raise HTTPError(request.full_url, code, 'error', {}, io.BytesIO(json.dumps(details).encode()))
        return io.BytesIO(json.dumps(reply).encode())

    def reply_numbers(self, content):
        assert set(content) == {'SearchByPartRequest'}
        details = content['SearchByPartRequest']
        assert set(details) <= {'mouserPartNumber', 'partSearchOptions'}
        assert details['partSearchOptions'] in ('None', 'Exact')
        numbers = details['mouserPartNumber'].split('|')
        if len(numbers) > 10 or not all(3 <= len(number) <= 40 for number in numbers):
            return {'Errors': [error('Invalid part numbers.')], 'SearchResults': None}
        wanted = {number.casefold() for number in numbers}
        found = [
            item
            for item in self.parts
            if wanted & {item['ManufacturerPartNumber'].casefold(), item['MouserPartNumber'].casefold()}
        ]
        return {'Errors': [], 'SearchResults': {'NumberOfResult': len(found), 'Parts': found[:50]}}

    def reply_keyword(self, content):
        assert set(content) == {'SearchByKeywordRequest'}
        details = content['SearchByKeywordRequest']
        assert set(details) <= {'keyword', 'records', 'startingRecord', 'searchOptions'}
        assert details['keyword'] and details['records'] <= 50
        assert details['searchOptions'] in ('None', 'Rohs', 'InStock', 'RohsAndInStock')
        return {'Errors': [], 'SearchResults': {'NumberOfResult': len(self.parts), 'Parts': list(self.parts)[:50]}}

    def reply_cart(self, content):
        assert set(content) <= {'CartKey', 'CartItems'}
        # A cart is a UUID, and an unknown one would be refused.
        assert content.get('CartKey', CART_KEY) == CART_KEY
        items = content['CartItems']
        problems = [] if len(items) <= 100 else [error('Too many items in the request.')]
        for item in items:
            assert (
                {'MouserPartNumber', 'Quantity'} <= set(item) <= {'MouserPartNumber', 'Quantity', 'CustomerPartNumber'}
            )
            assert type(item['Quantity']) is int and item['Quantity'] > 0
            assert len(item['MouserPartNumber']) <= 80
            reference = item.get('CustomerPartNumber', '')
            if len(reference) > 21 or not re.fullmatch('[^*]*', reference):
                problems.append(error('The field CustomerPartNumber is invalid.'))
        if problems:
            return {'Errors': problems, 'CartKey': NO_CART, 'CartItems': []}
        for item in items:
            self.cart[item['MouserPartNumber']] = item['Quantity']
        lines = [
            {'MouserPartNumber': number, 'Quantity': quantity, 'Errors': []} for number, quantity in self.cart.items()
        ]
        return {'Errors': [], 'CartKey': CART_KEY, 'CurrencyCode': 'USD', 'CartItems': lines}

    def reply_orders(self, content):
        assert content['dateFilter'] == 'Today'
        return {'Errors': [], 'NumberOfOrders': 0, 'OrderHistoryItems': []}

    def reply_sales_order(self, content):
        return self.reply_order(content['salesOrderNumber'])

    def reply_web_order(self, content):
        assert int(content['webOrderNumber']) < 2**31
        return self.reply_order(f'web {content["webOrderNumber"]}')

    def reply_order(self, number):
        if number not in self.orders:
            return {'Errors': [error('Order was not found.')], 'OrderLines': None}
        return {'SalesOrderId': number, 'BillingAddress': {'FirstName': 'Secret'}, 'OrderLines': self.orders[number]}


class FakeInternet:
    """Sends each request to the stand-in for its website."""

    def __init__(self, digikey=None, mouser=None):
        self.digikey = digikey
        self.mouser = mouser

    def __call__(self, request, timeout):
        host = urlsplit(request.full_url).hostname
        fake = {'api.digikey.com': self.digikey, 'api.mouser.com': self.mouser}[host]
        assert fake, f'{host} must not be contacted.'
        return fake(request, timeout)
