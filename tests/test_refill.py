"""The refill list, DigiKey's prices, DigiKey lists and the search from empty matrix cells."""

import json
import unittest
from decimal import Decimal
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from fake_digikey import FakeDigiKey, product, refusal
from helpers import RESISTOR, AppTestCase

from component_inventory import digikey, refill, web
from component_inventory.catalog import CATALOG, comparable_specs, find_filters


class RefillTestCase(AppTestCase):
    def online(self, *products, **replies):
        fake = FakeDigiKey(*products, **replies)
        patcher = patch.object(web, 'urlopen', fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def connect(self):
        self.call('PUT', 'settings/digikey', data={'client_id': 'ID', 'client_secret': 'very-secret'})

    def sign_in(self, address='https://localhost/?code=CODE&scope=&state=null', status=None, **account):
        self.post('settings/account', {'callback': 'https://localhost', **account})
        return self.post('settings/account/finish', {'address': address}, status)

    def add_part(self, part_id, quantity=0, **fields):
        return super().add_part(part_id, quantity=quantity, **fields)

    def refill(self, status=None, **data):
        return self.post('refill/items', data, status)

    def prices(self):
        """Return the prices of the only supplier in use, with each row's price next to its item."""
        reply = self.get('refill/prices')
        (supplier,) = reply['suppliers'].values()
        rows = [{'id': row['id'], **offer} for row in reply['rows'] for offer in row['offers'].values()]
        return {**supplier, 'rows': rows}

    def items(self):
        return {item['part_number']: (item['id'], item['quantity']) for item in self.get('refill')['items']}

    def set_quantity(self, part_id, quantity, status=None):
        return self.call('PATCH', 'refill/items', status, {'item': self.items()[part_id][0], 'quantity': quantity})

    def make_list(self, name='Q', status=None, **data):
        return self.post('refill/list', {'name': name, **data}, status)

    def can_make_lists(self):
        return self.overview()['suppliers'][0]['can_create']


class RefillListTests(RefillTestCase):
    def test_parts_are_ticked_changed_and_removed(self):
        self.add_part('A/1')
        self.add_part('B')
        self.assertEqual(self.refill(component_id='A/1'), {'count': 1})
        self.refill(component_id='A/1')
        self.assertEqual(self.refill(component_id='B'), {'count': 2})
        items = self.items()
        self.assertEqual([quantity for _number, quantity in items.values()], [10, 10])
        self.assertEqual([part['in_refill'] for part in self.get('parts')['parts']], [True, True])
        self.assertEqual(self.overview()['counts']['refill'], 2)

        self.set_quantity('A/1', 250)
        self.assertEqual(self.items()['A/1'][1], 250)
        for wrong in ('0', -1, '1.5', 'x', '', 1000001, None):
            with self.subTest(quantity=wrong):
                self.set_quantity('A/1', wrong, 400)
        self.assertEqual(self.items()['A/1'][1], 250)
        self.refused('PATCH', 'refill/items', {'item': items['A/1'][0]})

        self.assertEqual(self.delete('refill/items', component_id='A/1'), {'count': 1})
        self.assertEqual(self.delete('refill/items'), {'count': 1})
        self.assertEqual(self.delete('refill/items', item=items['B'][0]), {'count': 0})
        self.refill(404, component_id='GONE')
        self.refill(400)

    def test_everything_that_runs_low_is_added_at_once(self):
        for part_id, quantity in (('EMPTY', 0), ('LOW', 5), ('FULL', 6)):
            self.add_part(part_id, quantity)
        low = 'refill/low'
        self.assertIn('Added 2 parts with 5 or fewer in stock.', self.post(low, {'limit': 5})['message'])
        self.assertEqual(set(self.items()), {'EMPTY', 'LOW'})
        self.assertIn('already on the list', self.post(low, {'limit': '5'})['message'])
        self.assertIn('Enter a whole number', self.refused('POST', low, {'limit': '-1'}))
        self.assertEqual(self.delete('refill/items', all=1), {'count': 0})
        self.delete('part', id='EMPTY')
        self.assertIn('No part without a minimum has 0 or fewer', self.post(low, {'limit': '0'})['message'])

    def test_parts_below_their_own_minimum_are_added_with_a_fitting_amount(self):
        for part_id, quantity, minimum in (('CHIP', 3, '5'), ('AT-MINIMUM', 5, '5'), ('OTHER', 0, '')):
            self.add_part(part_id, quantity, minimum_quantity=minimum)
        # The common limit is not for parts that have their own.
        self.post('refill/low', {'limit': '10'})
        self.assertEqual(set(self.items()), {'OTHER'})
        self.assertEqual(self.overview()['counts']['low'], 1)
        below = {'below': 'minimum'}
        self.assertIn('Added 1 part below', self.post('refill/low', below)['message'])
        # Enough for twice the minimum.
        self.assertEqual(self.items()['CHIP'][1], 7)
        self.assertIn('already on the list', self.post('refill/low', below)['message'])
        self.post('part/stock', {'delta': 2}, id='CHIP')
        self.assertIn('No part is below', self.post('refill/low', below)['message'])

    def test_list_follows_renamed_deleted_and_reset_parts(self):
        self.add_part('OLD')
        self.add_part('GONE')
        self.refill(component_id='OLD')
        self.refill(component_id='GONE')
        self.refill(part_number='NEW-PART', digikey_number='NEW-ND', description='Not in the inventory')
        data = {'id': 'RENAMED', 'component_type': 'Others', 'description': 'x', 'quantity': '1'}
        self.call('PUT', 'part', data=data, id='OLD')
        self.delete('part', id='GONE')
        self.assertEqual(set(self.items()), {'RENAMED', 'NEW-PART'})
        self.post('settings/reset', {'confirm': 'RESET'})
        self.assertEqual(self.items(), {})

    def test_part_found_on_digikey_is_linked_to_the_one_in_the_inventory(self):
        self.add_part('KNOWN')
        self.refill(part_number='known', digikey_number='KNOWN-ND', component_type='Resistors')
        self.refill(part_number='OTHER', digikey_number='OTHER-ND', component_type='Resistors')
        self.refill(part_number='other', digikey_number='OTHER-ND', component_type='Resistors')
        self.assertEqual({name: quantity for name, (_, quantity) in self.items().items()}, {'KNOWN': 10, 'OTHER': 100})


class PriceTests(RefillTestCase):
    def test_cheapest_packaging_for_the_quantity_is_chosen(self):
        offers = digikey.read_product(product('X'))['offers']
        for wanted, number, quantity, total in (
            (1, 'X-CUT-ND', 1, '0.1'),
            (99, 'X-CUT-ND', 99, '9.9'),
            (100, 'X-CUT-ND', 100, '1.23'),
            (1000, 'X-REEL-ND', 1000, '5'),
            (1500, 'X-CUT-ND', 1500, '18.45'),
        ):
            with self.subTest(wanted=wanted):
                offer = refill.best_offer(offers, wanted)
                self.assertEqual((offer['number'], offer['quantity']), (number, quantity))
                self.assertEqual(offer['total'], Decimal(total))
        reel_only = refill.best_offer(offers[:1], 1001)
        self.assertEqual((reel_only['quantity'], reel_only['total']), (2000, Decimal('10')))
        digi_reel = refill.best_offer(offers[2:], 100)
        self.assertEqual(digi_reel['total'], Decimal('8.23'))
        self.assertIsNone(refill.best_offer([], 1))

    def test_own_prices_replace_the_standard_ones(self):
        item = product('X')
        item['ProductVariations'] = item['ProductVariations'][1:2]
        item['ProductVariations'][0]['MyPricing'] = [{'BreakQuantity': 1, 'UnitPrice': 0.01}]
        self.assertEqual(refill.best_offer(digikey.read_product(item)['offers'], 1)['unit'], Decimal('0.01'))

    def test_money_is_written_in_the_currency(self):
        for amount, currency, total, unit in (
            ('1234.565', 'USD', '$1,234.57', '$1,234.565'),
            ('0.0123', 'EUR', '€0.01', '€0.0123'),
            ('5', 'USD', '$5.00', '$5.00'),
            ('1500', 'JPY', '¥1,500', '¥1,500'),
            ('19.84967', 'JPY', '¥20', '¥19.84967'),
            ('12.5', 'SEK', 'SEK 12.50', 'SEK 12.50'),
        ):
            with self.subTest(amount=amount, currency=currency):
                self.assertEqual(refill.format_money(Decimal(amount), currency), total)
                self.assertEqual(refill.format_unit_price(Decimal(amount), currency), unit)

    def test_prices_totals_and_problems_are_shown(self):
        fake = self.online(product('A'), product('B', available=50), product('NOPRICE', ProductVariations=[]))
        self.connect()
        for part_id in ('A', 'B', 'NOPRICE', 'UNKNOWN'):
            self.add_part(part_id)
            self.refill(component_id=part_id)
        self.set_quantity('B', 100)
        reply = self.prices()
        self.assertEqual((reply['total'], reply['priced'], reply['currency']), ('$2.23', 2, 'USD'))
        first, second, no_price, unknown = reply['rows']
        self.assertEqual((first['unit'], first['total'], first['packaging']), ('$0.10', '$1.00', 'Cut Tape (CT)'))
        self.assertEqual((second['total'], second['note']), ('$1.23', 'Only 50 in stock.'))
        self.assertIn('no price', no_price['note'])
        self.assertIn('does not know', unknown['note'])

        # Changing a quantity asks DigiKey only about what it did not know before.
        self.set_quantity('A', 100)
        asked = len(fake.sent('product'))
        self.assertEqual(self.prices()['total'], '$2.46')
        self.assertEqual(len(fake.sent('product')), asked)

    def test_country_chooses_the_prices(self):
        fake = self.online(product('A', prices=((1, 16),)))
        self.connect()
        self.assertIn(
            'Prices are now for Japan, in JPY.', self.call('PUT', 'settings/prices', data={'site': 'JP'})['message']
        )
        self.refused('PUT', 'settings/prices', {'site': 'XX'})
        self.add_part('A')
        self.refill(component_id='A')
        self.assertEqual(self.prices()['total'], '¥160')
        self.assertEqual(self.get('refill')['currency'], 'JPY')
        headers = fake.sent('product')[0].headers
        self.assertEqual((headers['X-digikey-locale-site'], headers['X-digikey-locale-currency']), ('JP', 'JPY'))

    def test_missing_connection_and_failures_are_explained(self):
        self.add_part('A')
        self.refill(component_id='A')
        self.assertIn('Connect to DigiKey', self.refused('GET', 'refill/prices'))
        self.online(product=URLError('down'))
        self.connect()
        self.assertEqual(self.prices()['rows'][0]['note'], 'Could not reach DigiKey.')


class DigiKeyListTests(RefillTestCase):
    def setUp(self):
        super().setUp()
        for part_id in ('A', 'B/2', 'UNKNOWN'):
            self.add_part(part_id)
            self.refill(component_id=part_id)
        self.set_quantity('A', 1000)

    def test_signing_in_leads_to_digikey_and_back(self):
        fake = self.online()
        self.connect()
        self.assertFalse(self.can_make_lists())
        reply = self.post('settings/account', {'callback': 'https://localhost', 'account_id': '42'})
        address = urlsplit(reply['url'])
        query = parse_qs(address.query)
        self.assertEqual((address.netloc, address.path), ('api.digikey.com', '/v1/oauth2/authorize'))
        self.assertEqual((query['client_id'], query['redirect_uri']), (['ID'], ['https://localhost']))
        state = query['state'][0]

        finish = 'settings/account/finish'
        for address, message in (
            ('https://localhost', 'has no sign-in code'),
            ('https://[broken', 'has no sign-in code'),
            ('https://localhost/?code=X&state=other', 'another sign-in'),
        ):
            self.assertIn(message, self.refused('POST', finish, {'address': address}))
        self.assertEqual(fake.sign_ins, 0)
        reply = self.post(finish, {'address': f'https://localhost/?code=CODE&state={state}'})
        self.assertIn('Signed in. You can now create DigiKey lists', reply['message'])
        sent = parse_qs(fake.sent('token')[-1].data.decode())
        self.assertEqual(
            (sent['code'], sent['grant_type'], sent['redirect_uri']),
            (['CODE'], ['authorization_code'], ['https://localhost']),
        )
        self.assertTrue(self.can_make_lists())
        settings = self.get('settings')
        self.assertTrue(settings['digikey']['is_signed_in'])
        for secret in ('very-secret', 'REFRESH1', 'USER1'):
            self.assertNotIn(secret, json.dumps(settings))

        self.delete('settings/account')
        self.assertFalse(self.can_make_lists())

    def test_wrong_sign_in_details_are_explained(self):
        self.online()
        self.connect()
        for fields in ({'callback': ''}, {'callback': 'localhost'}, {'callback': 'https://a', 'account_id': 'x'}):
            with self.subTest(fields=fields):
                self.assertIn('Enter the OAuth Callback', self.refused('POST', 'settings/account', fields))
        self.online(token=(400, {}))
        self.assertIn('did not accept the sign-in', self.sign_in(status=400)['error'])

    def test_one_list_is_made_from_all_priced_parts(self):
        fake = self.online(product('A'), product('B%2F2', ManufacturerProductNumber='B%2F2'))
        self.connect()
        self.sign_in('https://localhost/?code=CODE', account_id='42')
        reply = self.make_list('My refill')
        self.assertEqual(reply['message'], 'The list “My refill” with 2 parts was created.')
        self.assertEqual(reply['link']['url'], 'https://www.digikey.com/en/mylists/list/TESTLIST01')
        created, parts = fake.sent('list')[0], fake.sent('parts')[0]
        content = json.loads(created.data)
        self.assertEqual(content['ListName'], 'My refill')
        # The list must show the packaging and quantities whose prices were shown.
        for setting, value in (
            ('Visibility', 'Private'),
            ('PackagePreference', 'EnteredPartNumber'),
            ('ColumnPreferences', []),
            ('AutoCorrectQuantities', False),
            ('AttritionEnabled', False),
        ):
            self.assertEqual(content['ListSettings'][setting], value)
        self.assertEqual(created.headers['X-digikey-account-id'], '42')
        self.assertEqual(parts.full_url, 'https://api.digikey.com/mylists/v1/lists/TESTLIST01/parts')
        self.assertEqual(
            json.loads(parts.data),
            [
                {'RequestedPartNumber': 'A-REEL-ND', 'CustomerReference': 'A', 'Quantities': [{'Quantity': 1000}]},
                {'RequestedPartNumber': 'B%2F2-CUT-ND', 'CustomerReference': 'B/2', 'Quantities': [{'Quantity': 10}]},
            ],
        )
        for request in (created, parts):
            self.assertEqual(request.headers['Authorization'], 'Bearer USER1')
        # What has no price stays on the refill list. Nothing but a list is ever created.
        self.assertEqual(set(self.items()), {'UNKNOWN'})
        self.assertEqual({kind for kind, _ in fake.requests}, {'token', 'product', 'search', 'list', 'parts'})

    def test_sign_in_is_renewed_after_a_restart(self):
        self.online(product('A'))
        self.connect()
        self.sign_in()
        self.restart()
        fake = self.online(product('A'))
        fake.sign_ins = 1
        self.assertIn('was created', self.make_list()['message'])
        renewals = [parse_qs(request.data.decode()) for request in fake.sent('token')]
        self.assertEqual([fields.get('refresh_token') for fields in renewals], [['REFRESH1'], None])
        self.restart()
        self.refill(component_id='A')
        fake = self.online(product('A'))
        self.make_list()
        self.assertEqual(parse_qs(fake.sent('token')[0].data.decode())['refresh_token'], ['REFRESH2'])

    def test_link_opens_the_list_on_the_site_of_the_country(self):
        for list_id, product_url, expected in (
            (
                'TESTLIST01',
                'https://www.digikey.jp/en/products/detail/x',
                'https://www.digikey.jp/en/mylists/list/TESTLIST01',
            ),
            ('TESTLIST01', 'https://www.digikey.co.uk/x', 'https://www.digikey.co.uk/en/mylists/list/TESTLIST01'),
            (
                'TESTLIST01',
                'https://www.digikey.com.example.org:x/',
                'https://www.digikey.com/en/mylists/list/TESTLIST01',
            ),
            ('TESTLIST01', '', 'https://www.digikey.com/en/mylists/list/TESTLIST01'),
            ('../odd', 'https://www.digikey.de/x', 'https://www.digikey.de/en/mylists/'),
        ):
            with self.subTest(list_id=list_id, product_url=product_url):
                self.assertEqual(digikey.list_url(list_id, product_url), expected)
        # A list that was created but has a problem is linked too.
        self.online(product('A', ProductUrl='https://www.digikey.jp/en/products/detail/x'), parts=(404, {}))
        self.connect()
        self.sign_in()
        self.assertEqual(self.make_list(status=502)['link']['url'], 'https://www.digikey.jp/en/mylists/list/TESTLIST01')

    def test_failures_keep_the_list_and_tell_whether_a_list_exists(self):
        self.online(product('A'))
        self.connect()
        self.assertIn('Sign in to DigiKey for lists', self.make_list(status=400)['error'])
        self.sign_in()
        self.assertIn('Enter a name', self.make_list(' ', 400)['error'])
        for replies, message in (
            ({'list': (403, {})}, 'No list was created. DigiKey did not allow creating lists.'),
            ({'list': (400, {'ErrorDetails': 'Bad account'})}, 'No list was created. DigiKey says: Bad account'),
            (
                {'list': refusal(['The A field is required.', 'The B field is required.'])},
                'No list was created. DigiKey says: The A field is required. The B field is required.',
            ),
            ({'list': (400, {'detail': 'Bad name'})}, 'No list was created. DigiKey says: Bad name'),
            ({'list': (400, ['odd'])}, 'No list was created. DigiKey did not allow creating lists.'),
            ({'list': {}}, 'No list was created. DigiKey sent an unexpected reply.'),
            ({'parts': URLError('down')}, 'The list “Q” was created, but there was a problem: Could not reach'),
            ({'parts': []}, 'was created, but there was a problem: Some parts may be missing'),
            ({'parts': (404, {})}, 'was created, but there was a problem: Some parts may be missing'),
        ):
            with self.subTest(message=message):
                self.online(product('A'), **replies)
                status = 502 if 'parts' in replies else 400
                self.assertIn(message, self.make_list(status=status)['error'])
                self.assertEqual(len(self.items()), 3)
        self.delete('refill/items', component_id='A')
        fake = self.online()
        self.assertIn('None of the parts is in stock with a price', self.make_list(status=400)['error'])
        self.assertEqual(fake.sent('list'), [])

    def test_only_the_parts_that_were_shown_are_bought(self):
        fake = self.online(product('A'), product('UNKNOWN'))
        self.connect()
        self.sign_in()
        reply = self.make_list(items=[self.items()['UNKNOWN'][0]])
        self.assertIn('with 1 part was created', reply['message'])
        (line,) = json.loads(fake.sent('parts')[0].data)
        self.assertEqual(line['CustomerReference'], 'UNKNOWN')
        self.assertEqual(set(self.items()), {'A', 'B/2'})

    def test_disconnecting_or_another_key_ends_the_sign_in(self):
        self.online()
        for method, change in (('DELETE', None), ('PUT', {'client_id': 'OTHER', 'client_secret': 'S'})):
            with self.subTest(change=change):
                self.connect()
                self.sign_in()
                self.assertTrue(self.can_make_lists())
                self.call(method, 'settings/digikey', data=change)
                self.assertFalse(self.can_make_lists())

    def test_large_lists_are_sent_in_parts(self):
        fake = self.online()
        lines = [(f'P{number}', 'x' * 50, 1) for number in range(101)]
        digikey.add_to_list('TESTLIST01', lines, 'ID', 'T', 'US')
        sent = [json.loads(request.data) for request in fake.sent('parts')]
        self.assertEqual([len(parts) for parts in sent], [100, 1])
        self.assertEqual(len(sent[0][0]['CustomerReference']), 40)


FILTERS = [
    ('Resistance', 2085, ('0 Ohms', '10 kOhms', '10 kOhms|Ohms', '10 mOhms', '10 MOhms', '100 kOhms')),
    ('Power (Watts)', 2, ('0.1W, 1/10W', '0.125W, 1/8W')),
    ('Package / Case', 16, ('0402 (1005 Metric)', '0603 (1608 Metric)', '-')),
]


class CatalogTests(RefillTestCase):
    SEARCH = {'supplier': 'digikey', 'component_type': 'Resistors', 'resistance_ohm': '10000', 'size_code': '0603'}

    def search(self, status=None, **changes):
        return self.get('catalog', status, **{**self.SEARCH, **changes})

    def search_reply(self, *products, count=None):
        return {
            'Products': list(products),
            'ProductsCount': len(products) if count is None else count,
            'FilterOptions': {
                'ParametricFilters': [
                    {
                        'ParameterName': name,
                        'ParameterId': number,
                        'FilterValues': [{'ValueId': f'id {text}', 'ValueName': text} for text in texts],
                    }
                    for name, number, texts in FILTERS
                ]
            },
        }

    def test_empty_matrix_cell_offers_the_search(self):
        for part_id, value, size in (('R1', '10k', '0402'), ('R2', '1k', '0603')):
            self.add_part(part_id, **{**RESISTOR, 'resistance_ohm': value, 'size_code': size})
        cells = [cell for row in self.get('matrix')['rows'] for cell in row['cells'] if not cell['parts']]
        self.assertEqual(len(cells), 2)
        new_part = cells[1]['new_part']
        self.assertEqual((new_part['resistance_ohm'], new_part['size_code']), ('10000', '0603'))
        self.online(search=self.search_reply(product('NEW')))
        self.connect()
        found = self.get('catalog', supplier='digikey', **new_part)
        self.assertEqual((found['kind'], found['title']), ('Resistors', '10 kΩ · 0603'))

    def test_specifications_become_digikeys_own_filters(self):
        fake = self.online(search=self.search_reply(product('NEW'), product('KNOWN'), count=1234))
        self.connect()
        self.add_part('KNOWN')
        found = self.search()
        self.assertEqual((found['count'], len(found['results'])), (1234, 2))
        new, known = found['results']
        self.assertEqual((new['known'], new['supplier_number'], known['known']), (None, 'NEW-CUT-ND', 'KNOWN'))
        first, second = (json.loads(request.data)['FilterOptionsRequest'] for request in fake.sent('search'))
        self.assertNotIn('ParameterFilterRequest', first)
        self.assertEqual(second['CategoryFilter'], [{'Id': '52'}])
        self.assertEqual(
            second['ParameterFilterRequest']['ParameterFilters'],
            [
                {'ParameterId': 2085, 'FilterValues': [{'Id': 'id 10 kOhms'}, {'Id': 'id 10 kOhms|Ohms'}]},
                {'ParameterId': 16, 'FilterValues': [{'Id': 'id 0603 (1608 Metric)'}]},
            ],
        )
        self.search(sort='price')
        self.assertEqual(len(fake.sent('search')), 3)
        self.assertEqual(json.loads(fake.sent('search')[2].data)['SortOptions']['Field'], 'Price')

        self.refill(part_number='NEW', digikey_number='NEW-CUT-ND', description='x')
        self.assertEqual([result['on_list'] for result in self.search()['results']], [True, False])

    def test_parts_without_stock_are_left_out(self):
        self.online(search=self.search_reply(product('HAS-STOCK'), product('NO-STOCK', available=0), count=2))
        self.connect()
        found = self.search()
        self.assertEqual((found['count'], [part['part_number'] for part in found['results']]), (1, ['HAS-STOCK']))

    def test_values_digikey_does_not_have_are_named(self):
        fake = self.online(search=self.search_reply(product('NEW')))
        self.connect()
        found = self.search(resistance_ohm='10001')
        self.assertEqual((found['results'], found['missing']), ([], ['resistance']))
        self.assertEqual(len(fake.sent('search')), 1)

    def test_problems_are_explained(self):
        self.assertIn('Connect to DigiKey', self.search(400)['error'])
        self.online(search=(500, {}))
        self.connect()
        self.assertIn('DigiKey answered with error 500.', self.search(400)['error'])
        self.search(404, component_type='Others')
        self.search(404, supplier='nobody')

    def test_every_kind_of_part_finds_its_filters(self):
        for kind, component_type, form, texts in (
            (
                'Capacitors',
                'Capacitors',
                {'capacitance': '100', 'capacitance_unit': 'nF', 'voltage_v': '50', 'size_code': '0402'},
                {'Capacitance': '0.1 µF', 'Voltage - Rated': '50V', 'Package / Case': '0402 (1005 Metric)'},
            ),
            (
                'Inductors',
                'Inductors',
                {'inductance': '10', 'inductance_unit': 'uH', 'current_a': '0.5', 'size_code': '6 x 6 mm'},
                {
                    'Inductance': '10 µH',
                    'Current Rating (Amps)': '500 mA',
                    'Size / Dimension': '0.236" L x 0.236" W (6.00mm x 6.00mm)',
                },
            ),
            (
                'LEDs',
                'LEDs',
                {'led_color': 'red', 'size_code': '5 mm'},
                {'Color': 'Red', 'Supplier Device Package': 'T-1 3/4'},
            ),
            (
                'Diodes',
                'Diodes',
                {'diode_type': 'Schottky', 'voltage_v': '40', 'current_a': '1', 'size_code': 'SOD-123'},
                {
                    'Technology': 'Schottky',
                    'Voltage - DC Reverse (Vr) (Max)': '40 V',
                    'Current - Average Rectified (Io)': '1A',
                    'Supplier Device Package': 'SOD-123',
                },
            ),
            (
                'Zener diodes',
                'Diodes',
                {'diode_type': 'Zener', 'voltage_v': '5.1', 'power_w': '0.5'},
                {'Voltage - Zener (Nom) (Vz)': '5.1 V', 'Power - Max': '500 mW'},
            ),
        ):
            with self.subTest(kind=kind):
                available = {name: {'id': name, 'values': [(1, text), (2, '-')]} for name, text in texts.items()}
                found = find_filters(comparable_specs(form), CATALOG[kind]['parameters'], component_type, available)
                self.assertEqual(found, (dict.fromkeys(texts, [1]), []))


if __name__ == '__main__':
    unittest.main()
