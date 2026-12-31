"""A stand-in for DigiKey, for tests of everything that talks to its API."""

import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ENDPOINTS = {
    '/token': 'token',
    '/parts': 'parts',
    '/lists': 'list',
    '/productdetails': 'product',
    '/keyword': 'search',
    '/orders': 'orders',
}


def product(number, prices=((1, 0.1), (100, 0.0123)), available=5000, **fields):
    """Return a part in the form of DigiKey's replies, sold as cut tape and, more cheaply, in reels of 1000."""
    return {
        'ManufacturerProductNumber': number,
        'Manufacturer': {'Name': 'Example Inc.'},
        'Description': {'ProductDescription': f'DESCRIPTION OF {number}'},
        'ProductUrl': f'https://www.digikey.com/{number}',
        'QuantityAvailable': available,
        'Category': {'Name': 'Resistors', 'ChildCategories': [{'Name': 'Chip Resistor - Surface Mount'}]},
        'ProductVariations': [
            {
                'DigiKeyProductNumber': f'{number}-REEL-ND',
                'PackageType': {'Id': 1, 'Name': 'Tape & Reel (TR)'},
                'MinimumOrderQuantity': 1000,
                'StandardPackage': 1000,
                'StandardPricing': [{'BreakQuantity': 1000, 'UnitPrice': 0.005}],
            },
            {
                'DigiKeyProductNumber': f'{number}-CUT-ND',
                'PackageType': {'Id': 2, 'Name': 'Cut Tape (CT)'},
                'MinimumOrderQuantity': 1,
                'StandardPricing': [{'BreakQuantity': start, 'UnitPrice': price} for start, price in prices],
            },
            {
                'DigiKeyProductNumber': f'{number}-DIGIREEL-ND',
                'PackageType': {'Id': 243, 'Name': 'Digi-Reel'},
                'MinimumOrderQuantity': 1,
                'DigiReelFee': 7.0,
                'StandardPricing': [{'BreakQuantity': start, 'UnitPrice': price} for start, price in prices],
            },
        ],
        **fields,
    }


# What DigiKey's lists accept, from the API's published definition. Fields marked True must be there: ListName by that
# definition, ColumnPreferences because DigiKey really refuses settings without them, the rest because we need them.
LIST_FIELDS = {
    'ListName': (str, True),
    'CreatedBy': (str, False),
    'Tags': (list, False),
    'Source': (('other', 'internal', 'external', 'mobile', 'search', 'b2b'), False),
    'ListSettings': (
        {
            'Visibility': (('Private', 'ReadOnly', 'ReadWrite'), False),
            'PackagePreference': (('CutTapeOrTR', 'DigiReelOrTR', 'EnteredPartNumber', 'StandardPack'), False),
            'ColumnPreferences': (list, True),
            'AutoCorrectQuantities': (bool, False),
            'AttritionEnabled': (bool, False),
            'AutoPopulateCref': (bool, False),
        },
        False,
    ),
}
PART_FIELDS = {
    'RequestedPartNumber': (str, True),
    'CustomerReference': (str, False),
    'Quantities': ([{'Quantity': (int, True)}], True),
}


def find_problems(content, fields):
    """Return what DigiKey would say about the content of a request."""
    problems = [f'The {name} field is unknown.' for name in content if name not in fields]
    for name, (kind, required) in fields.items():
        if name not in content:
            if required:
                problems.append(f'The {name} field is required.')
        elif isinstance(kind, dict):
            problems += find_problems(content[name], kind)
        elif isinstance(kind, list):
            problems += [problem for item in content[name] for problem in find_problems(item, kind[0])]
        elif content[name] not in kind if isinstance(kind, tuple) else type(content[name]) is not kind:
            problems.append(f'The {name} field is invalid.')
    return problems


def refusal(problems):
    errors = [{'Field': '', 'Message': problem} for problem in problems]
    return 400, {'ErrorMessage': 'Bad Request', 'ErrorDetails': problems[0], 'ValidationErrors': errors}


class FakeDigiKey:
    """Replaces urlopen. Set replies to an HTTP error code, an exception or a reply to change what happens."""

    def __init__(self, *products, orders=(), **replies):
        self.products = {item['ManufacturerProductNumber']: item for item in products}
        # The orders of the signed-in account, as DigiKey's order history lists them, newest first.
        self.orders = list(orders)
        self.replies = {
            **replies,
        }
        self.requests = []
        self.sign_ins = 0

    def sent(self, kind):
        return [request for found, request in self.requests if found == kind]

    def __call__(self, request, timeout):
        url = request.full_url
        path = urlsplit(url).path
        kind = (
            'salesorder'
            if '/orderstatus/v4/salesorder/' in path
            else next(kind for ending, kind in ENDPOINTS.items() if path.endswith(ending))
        )
        self.requests.append((kind, request))
        reply = self.replies.get(kind)
        if reply is None:
            reply = getattr(self, f'reply_{kind}')(request)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, tuple):
            code, content = reply
            raise HTTPError(url, code, 'error', {}, io.BytesIO(json.dumps(content).encode()))
        return io.BytesIO(json.dumps(reply).encode())

    def reply_token(self, request):
        fields = parse_qs(request.data.decode())
        if fields['grant_type'] == ['client_credentials']:
            return {'access_token': 'APP', 'expires_in': 600}
        self.sign_ins += 1
        return {'access_token': f'USER{self.sign_ins}', 'refresh_token': f'REFRESH{self.sign_ins}', 'expires_in': 600}

    def reply_product(self, request):
        number = request.full_url.split('/search/')[1].split('/')[0]
        return {'Product': self.products[number]} if number in self.products else (404, {})

    def reply_list(self, request):
        problems = find_problems(json.loads(request.data), LIST_FIELDS)
        return refusal(problems) if problems else 'TESTLIST01'

    def reply_parts(self, request):
        parts = json.loads(request.data)
        problems = [problem for part in parts for problem in find_problems(part, PART_FIELDS)]
        return refusal(problems) if problems else [f'U{number}' for number, _ in enumerate(parts)]

    def reply_salesorder(self, request):
        number = int(request.full_url.rsplit('/', 1)[1])
        found = [sales for order in self.orders for sales in order['SalesOrders'] if sales['SalesOrderId'] == number]
        return found[0] if found else (404, {})

    def reply_orders(self, request):
        """The history leaves out the lines, like DigiKey's own often does. Dates are not checked."""
        query = parse_qs(urlsplit(request.full_url).query)
        size, page = int(query['PageSize'][0]), int(query['PageNumber'][0])
        shown = self.orders[(page - 1) * size : page * size]
        return {
            'TotalOrders': len(self.orders),
            'Orders': [
                {
                    **order,
                    'SalesOrders': [{'SalesOrderId': sales['SalesOrderId']} for sales in order['SalesOrders']],
                }
                for order in shown
            ],
        }

    def reply_search(self, request):
        return {}
