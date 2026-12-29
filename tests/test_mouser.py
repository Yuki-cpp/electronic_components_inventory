"""Mouser, and the choice between Mouser and DigiKey."""

import json
import sqlite3
import unittest
from contextlib import closing
from decimal import Decimal
from unittest.mock import patch
from urllib.error import URLError

from fake_digikey import FakeDigiKey, product
from fake_mouser import CART_KEY, NO_CART, ORDER_KEY, SEARCH_KEY, FakeInternet, FakeMouser, error, part
from helpers import AppTestCase

from component_inventory import mouser, web

# The refill list as version 1.0.0 made it.
OLD_REFILL_TABLE = """
    CREATE TABLE refill_items (
        id INTEGER PRIMARY KEY, component_id TEXT UNIQUE, part_number TEXT UNIQUE COLLATE NOCASE,
        digikey_number TEXT, description TEXT, quantity INTEGER NOT NULL
    );
    INSERT INTO refill_items (part_number, digikey_number, description, quantity) VALUES ('OLD', 'OLD-ND', 'x', 7);
"""


class MouserTestCase(AppTestCase):
    def online(self, digikey=None, mouser=None):
        patcher = patch.object(web, 'urlopen', FakeInternet(digikey, mouser))
        patcher.start()
        self.addCleanup(patcher.stop)
        return mouser

    def turn(self, supplier, is_on):
        return self.call('PUT', 'settings/suppliers', data={'supplier': supplier, 'is_on': is_on})['message']

    def save_keys(self, status=None, **keys):
        return self.call('PUT', 'settings/mouser', status, keys)

    def connect(self, digikey=False, order_key=ORDER_KEY):
        if digikey:
            self.call('PUT', 'settings/digikey', data={'client_id': 'ID', 'client_secret': 'very-secret'})
        else:
            self.turn('digikey', False)
        self.turn('mouser', True)
        self.assertEqual(self.save_keys(search_key=SEARCH_KEY, order_key=order_key)['problem'], '')

    def suppliers(self):
        return {supplier.pop('key'): supplier for supplier in self.overview()['suppliers']}

    def refill(self, *numbers, quantity=100):
        for number in numbers:
            self.post('refill/items', {'part_number': number})
        for item in self.get('refill')['items']:
            self.call('PATCH', 'refill/items', data={'item': item['id'], 'quantity': quantity})

    def choose(self, supplier, item=None, status=None):
        return self.call('PATCH', 'refill/items', status, {'supplier': supplier, 'item': item})

    def prices(self):
        return self.get('refill/prices')

    def chosen(self):
        return [row['supplier'] for row in self.prices()['rows']]

    def list_size(self):
        return self.overview()['counts']['refill']


class SettingsTests(MouserTestCase):
    def test_suppliers_are_turned_on_and_off_separately(self):
        self.assertEqual(
            {key: supplier['is_on'] for key, supplier in self.suppliers().items()},
            {'digikey': True, 'mouser': False, 'lcsc': False},
        )
        self.assertEqual(self.turn('mouser', True), 'Mouser is now on.')
        self.assertEqual(self.turn('digikey', False), 'DigiKey is now off.')
        settings = self.get('settings')
        self.assertEqual((settings['digikey']['is_on'], settings['mouser']['is_on']), (False, True))
        self.turn('mouser', False)
        for path in ('overview', 'parts', 'refill', 'settings', 'matrix', 'library'):
            with self.subTest(path=path):
                self.get(path)
        self.refused('PUT', 'settings/suppliers', {'supplier': 'x', 'is_on': True})

    def test_keys_are_checked_kept_and_never_shown(self):
        self.online(mouser=FakeMouser())
        self.turn('mouser', True)
        self.assertIn('Enter the Search API key', self.save_keys(400, order_key=ORDER_KEY)['error'])
        error = self.save_keys(400, search_key=ORDER_KEY)['error']
        self.assertIn('did not accept the Search API key', error)
        self.assertIn('not the same key', error)
        reply = self.save_keys(search_key=SEARCH_KEY, order_key=SEARCH_KEY)
        self.assertEqual(reply['message'], 'Connected to Mouser.')
        self.assertIn('did not accept the key for carts and orders', reply['problem'])
        self.assertFalse(self.suppliers()['mouser']['can_create'])
        # A blank field keeps the key that is saved.
        self.save_keys(order_key=ORDER_KEY)
        self.assertTrue(self.suppliers()['mouser']['can_create'])
        shown = json.dumps(self.get('settings'))
        self.assertNotIn(SEARCH_KEY, shown)
        self.assertNotIn(ORDER_KEY, shown)
        self.turn('mouser', False)
        self.assertTrue(self.get('settings')['mouser']['has_search_key'])
        self.assertFalse(self.suppliers()['mouser']['is_ready'])
        self.turn('mouser', True)
        self.assertIn('was removed', self.delete('settings/mouser')['message'])
        self.assertFalse(self.get('settings')['mouser']['has_search_key'])

    def test_digikey_connection_of_an_older_version_keeps_working(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executescript('DROP TABLE refill_items;' + OLD_REFILL_TABLE)
            db.execute("INSERT INTO settings (name, value) VALUES ('digikey_client_id', 'ID')")
            db.execute("INSERT INTO settings (name, value) VALUES ('digikey_client_secret', 'S')")
        self.restart()
        self.online(digikey=FakeDigiKey(product('OLD')))
        self.assertEqual(
            {key: supplier['is_ready'] for key, supplier in self.suppliers().items()},
            {'digikey': True, 'mouser': False, 'lcsc': False},
        )
        prices = self.prices()
        self.assertEqual(list(prices['suppliers']), ['digikey'])
        self.assertEqual(prices['rows'][0]['offers']['digikey']['total'], '$0.70')


class ChoiceTests(MouserTestCase):
    def test_each_supplier_says_what_it_can_be_used_for(self):
        self.online(FakeDigiKey(), FakeMouser())
        self.connect(digikey=True, order_key='')

        def able(what):
            return [key for key, supplier in self.suppliers().items() if supplier[what]]

        self.assertEqual(able('is_ready'), ['digikey', 'mouser'])
        self.assertEqual((able('can_read_orders'), able('can_create')), (['digikey'], []))
        self.save_keys(order_key=ORDER_KEY)
        self.assertEqual((able('can_read_orders'), able('can_create')), (['digikey', 'mouser'], ['mouser']))
        self.turn('digikey', False)
        self.assertEqual((able('is_ready'), able('can_read_orders')), (['mouser'], ['mouser']))
        self.turn('digikey', True)
        self.turn('mouser', False)
        self.assertEqual((able('is_ready'), able('can_create')), (['digikey'], []))
        self.assertIn('turned off in Settings', self.refused('GET', 'lookup', part_number='X', supplier='mouser'))

    def test_part_is_filled_in_from_the_chosen_supplier(self):
        details = part('RC-10K', DataSheetUrl='https://example.com/a.pdf')
        fake = self.online(FakeDigiKey(product('RC-10K')), FakeMouser(details))
        self.connect(digikey=True)
        form = self.get('lookup', part_number='rc-10k', supplier='mouser')['form']
        self.assertEqual((form['id'], form['size_code']), ('RC-10K', '0603'))
        self.assertIn({'name': 'Mouser Part Number', 'value': '999-RC-10K'}, form['custom_fields'])
        form = self.get('lookup', part_number='RC-10K', supplier='digikey')['form']
        self.assertEqual(form['description'], 'DESCRIPTION OF RC-10K')
        self.get('lookup', 404, part_number='NO-SUCH', supplier='mouser')
        self.assertEqual(len(fake.sent('numbers')), 3)

    def product_page(self, supplier):
        return self.get('part/product-page', id='P-1', supplier=supplier)['url']

    def test_product_page_comes_from_the_chosen_supplier(self):
        self.online(FakeDigiKey(product('P-1')), FakeMouser(part('P-1')))
        self.add_part('P-1')
        self.turn('mouser', True)
        self.assertEqual(self.product_page('mouser'), 'https://www.mouser.com/c/?q=P-1')
        self.connect(digikey=True)
        self.assertEqual(self.product_page('mouser'), 'https://www.mouser.com/ProductDetail/P-1')
        self.assertEqual(self.product_page('digikey'), 'https://www.digikey.com/P-1')

    def test_datasheet_link_comes_from_the_chosen_supplier(self):
        link = 'https://www.mouser.com/datasheet/a.pdf'
        self.online(FakeDigiKey(product('P-1')), FakeMouser(part('P-1', DataSheetUrl=link)))
        self.connect(digikey=True)
        self.add_part('P-1')
        with patch('component_inventory.datasheets.download_pdf', return_value=b'%PDF-1.7') as download:
            self.post('part/datasheet', {'supplier': 'mouser'}, id='P-1')
        download.assert_called_once_with(link)


class LookupTests(unittest.TestCase):
    def find(self, fake, *wanted):
        with patch.object(web, 'urlopen', fake):
            return mouser.find_products(list(wanted), SEARCH_KEY)

    def test_many_parts_need_few_requests(self):
        numbers = [f'PART-{number}' for number in range(25)]
        fake = FakeMouser(*map(part, numbers))
        found = self.find(fake, *((f'999-{number}', number) for number in numbers))
        self.assertEqual([item['part_number'] for item in found.values()], numbers)
        self.assertEqual(len(fake.requests), 3)

    def test_next_number_is_tried_when_the_first_is_unknown(self):
        fake = FakeMouser(part('GOOD'))
        found = self.find(fake, ('OWN-ID', 'GOOD'), ('X', None), ('NO-SUCH',), ('A|B',))
        self.assertEqual(found['OWN-ID', 'GOOD']['part_number'], 'GOOD')
        self.assertEqual([found['X', None], found[('NO-SUCH',)], found[('A|B',)]], [None, None, None])

    def test_one_refused_number_does_not_stop_the_others(self):
        class Picky(FakeMouser):
            def reply_numbers(self, content):
                if 'ODD' in content['SearchByPartRequest']['mouserPartNumber']:
                    return {'Errors': [error('Invalid characters.')], 'SearchResults': None}
                return super().reply_numbers(content)

        found = self.find(Picky(part('GOOD')), ('GOOD',), ('ODD',))
        self.assertEqual(found[('GOOD',)]['part_number'], 'GOOD')
        self.assertIsNone(found[('ODD',)])
        self.assertIn('Invalid characters', str(self.find(Picky(), ('ODD',))[('ODD',)]))

    def test_part_that_is_sold_is_preferred(self):
        listed = part('SAME', prices=(), available=0, MouserPartNumber='N/A', Manufacturer='Other')
        found = self.find(FakeMouser(listed, part('SAME')), ('SAME',))[('SAME',)]
        self.assertEqual((found['manufacturer'], found['available']), ('Example Inc.', 5000))

    def test_problems_are_explained_without_the_key(self):
        for reply, message in (
            ((403, {}), 'did not accept the Search API key'),
            ((429, {}), 'request limit'),
            ({'Errors': [error('TooManyRequests')], 'SearchResults': None}, 'request limit'),
            ((500, {'Message': 'Oops'}), 'Oops'),
            (URLError('x'), 'Could not reach Mouser'),
            ([], 'unexpected reply'),
            ({'Errors': [], 'SearchResults': {'Parts': [None]}}, 'unexpected reply'),
        ):
            with self.subTest(message=message):
                problem = str(self.find(FakeMouser(numbers=reply), ('ABC',))[('ABC',)])
                self.assertIn(message, problem)
                self.assertNotIn(SEARCH_KEY, problem)

    def test_prices_are_read_in_every_notation(self):
        for text, raw, price in (
            ('$0.10', None, '0.10'),
            ('$1,234.50', None, '1234.50'),
            ('0,091 €', None, '0.091'),
            ('1.234,50 €', None, '1234.50'),
            ('1,234 €', None, '1.234'),
            ('$1,234', None, '1234'),
            ('1,234 €', 1234.0, '1234'),
            ('¥12', None, '12'),
            ('$1,234,567', None, '1234567'),
            ('Quote', None, None),
            ('$0.00', None, None),
        ):
            with self.subTest(text=text):
                self.assertEqual(mouser.read_price(text, raw), Decimal(price) if price else None)


class RefillTests(MouserTestCase):
    def test_both_prices_are_shown_and_the_cheaper_supplier_is_chosen(self):
        # 100 pieces: DigiKey $1.23, Mouser $1.20 for A and $5.00 for B. Mouser has none of C.
        self.online(
            FakeDigiKey(product('PART-A'), product('PART-B')),
            FakeMouser(part('PART-A'), part('PART-B', prices=((1, '$0.05'),)), part('PART-C', prices=())),
        )
        self.connect(digikey=True)
        self.refill('PART-A', 'PART-B', 'PART-C')
        prices = self.prices()
        self.assertTrue(prices['can_compare'])
        first, second, third = prices['rows']
        self.assertEqual(
            {key: offer['total'] for key, offer in first['offers'].items()}, {'digikey': '$1.23', 'mouser': '$1.20'}
        )
        self.assertEqual([row['supplier'] for row in prices['rows']], ['mouser', 'digikey', ''])
        self.assertIn('no price', third['offers']['mouser']['note'])
        self.assertEqual(prices['suppliers']['mouser']['total'], '$6.20')
        self.assertEqual(prices['suppliers']['mouser']['chosen_total'], '$1.20')

        self.choose('digikey', first['id'])
        self.assertEqual(self.chosen(), ['digikey', 'digikey', ''])
        self.choose('mouser')
        self.assertEqual(self.chosen(), ['mouser', 'mouser', ''])
        self.choose('')
        self.assertEqual(self.chosen(), ['mouser', 'digikey', ''])
        self.choose('x', status=400)

    def test_supplier_without_enough_stock_is_not_chosen(self):
        self.online(FakeDigiKey(product('PART-A')), FakeMouser(part('PART-A', available=3)))
        self.connect(digikey=True)
        self.refill('PART-A')
        row = self.prices()['rows'][0]
        self.assertEqual(row['supplier'], 'digikey')
        self.assertIn('Only 3 in stock', row['offers']['mouser']['note'])

    def test_supplier_without_stock_is_left_out(self):
        self.online(
            FakeDigiKey(product('PART-A', available=0), product('PART-B', available=0)),
            FakeMouser(part('PART-A'), part('PART-B', available=0)),
        )
        self.connect(digikey=True)
        self.refill('PART-A', 'PART-B')
        # Even if it was chosen before.
        self.choose('digikey')
        first, second = self.prices()['rows']
        self.assertEqual(first['supplier'], 'mouser')
        self.assertNotIn('total', first['offers']['digikey'])
        self.assertEqual(first['offers']['digikey']['note'], 'Out of stock at DigiKey.')
        # A part that nobody has stays on the list and says so.
        self.assertEqual(second['supplier'], '')
        notes = [offer['note'] for offer in second['offers'].values()]
        self.assertEqual(notes, ['Out of stock at DigiKey.', 'Out of stock at Mouser.'])

    def test_different_currencies_are_not_compared(self):
        euros = part('PART-A', prices=((1, '0,001 €'),), currency='EUR')
        self.online(FakeDigiKey(product('PART-A')), FakeMouser(euros))
        self.connect(digikey=True)
        self.refill('PART-A')
        prices = self.prices()
        self.assertFalse(prices['can_compare'])
        self.assertEqual(prices['rows'][0]['supplier'], 'digikey')
        self.assertEqual(prices['rows'][0]['offers']['mouser']['total'], '€0.10')

    def test_one_supplier_failing_does_not_hide_the_other(self):
        self.online(FakeDigiKey(token=URLError('x')), FakeMouser(part('PART-A')))
        with patch.object(web, 'urlopen', FakeInternet(FakeDigiKey(), FakeMouser())):
            self.connect(digikey=True)
        self.app.extensions['digikey_token'].clear()
        self.refill('PART-A')
        prices = self.prices()
        self.assertIn('DigiKey: Could not reach', prices['problem'])
        self.assertEqual(prices['rows'][0]['supplier'], 'mouser')

    def test_cart_gets_only_the_parts_chosen_for_mouser(self):
        fake = self.online(
            FakeDigiKey(product('PART-B')),
            FakeMouser(
                part('PART-A*WITH-A-VERY-LONG-NUMBER', ProductDetailUrl='https://www.mouser.de/x'),
                part('PART-B', prices=((1, '$9'),)),
            ),
        )
        self.connect(digikey=True)
        self.refill('PART-A*WITH-A-VERY-LONG-NUMBER', 'PART-B')
        reply = self.post('refill/cart')
        self.assertEqual(reply['message'], f'A Mouser cart with 1 part was created. Its key is {CART_KEY}.')
        self.assertEqual(reply['link']['url'], 'https://www.mouser.de/Cart/')
        self.assertEqual(fake.cart, {'999-PART-A*WITH-A-VERY-LONG-NUMBER': 100})
        self.assertEqual(self.list_size(), 1)

    def test_large_cart_is_sent_in_parts(self):
        lines = [(f'N{number}', 'R', 5) for number in range(250)]
        fake = FakeMouser()
        with patch.object(web, 'urlopen', fake):
            self.assertEqual(mouser.create_cart(lines, ORDER_KEY), (CART_KEY, ''))
            self.assertEqual([len(sent['CartItems']) for sent in fake.sent('cart')], [100, 100, 50])
            self.assertEqual(len(fake.cart), 250)
            with self.assertRaisesRegex(web.SupplierError, 'at most 399'):
                mouser.create_cart(lines * 2, ORDER_KEY)

    def test_cart_problems_are_told_and_keep_the_refill_list(self):
        good = {'MouserPartNumber': '999-PART-A', 'Quantity': 100, 'Errors': []}
        fake = self.online(mouser=FakeMouser(part('PART-A')))
        self.connect()
        self.refill('PART-A')
        for reply, message in (
            (
                {'Errors': [error('Not allowed.')], 'CartKey': NO_CART, 'CartItems': []},
                'No cart was created. Not allowed.',
            ),
            ({'CartKey': CART_KEY, 'CartItems': []}, 'Missing from it: 999-PART-A.'),
            (
                {'CartKey': CART_KEY, 'CartItems': [{**good, 'Quantity': 1}]},
                'Other quantities than asked for: 999-PART-A.',
            ),
            (
                {'CartKey': CART_KEY, 'CartItems': [{**good, 'Errors': [error('Restricted.')]}]},
                '999-PART-A: Restricted.',
            ),
            ((401, {'Message': 'Denied'}), 'did not accept the key for carts'),
            (URLError('x'), 'may have been created anyway'),
        ):
            with self.subTest(message=message):
                fake.replies['cart'] = reply
                problem = self.post('refill/cart', status={400, 502})['error']
                self.assertIn(message, problem)
                self.assertNotIn(ORDER_KEY, problem)
                self.assertEqual(self.list_size(), 1)

    def test_cart_needs_the_second_key(self):
        fake = self.online(mouser=FakeMouser(part('PART-A')))
        self.connect(order_key='')
        self.refill('PART-A')
        self.assertIn('Add the Mouser key for carts', self.refused('POST', 'refill/cart'))
        self.assertEqual(fake.sent('cart'), [])


class OrderTests(MouserTestCase):
    LINES = [
        {
            'Quantity': 25,
            'ProductInfo': {
                'MouserPartNumber': '999-RC-10K',
                'ManufacturerName': 'Example Inc.',
                'ManufacturerPartNumber': 'RC-10K',
                'PartDescription': 'Thick Film Resistors - SMD 10K',
            },
        }
    ]

    def ask(self, number):
        return self.post('orders/number', {'order_number': number, 'supplier': 'mouser'})['token']

    def test_order_is_imported_from_either_number(self):
        self.online(mouser=FakeMouser(part('RC-10K'), orders={'271000001': self.LINES, 'web 5551234': self.LINES}))
        self.connect()
        for number in ('271000001', '5551234'):
            with self.subTest(number=number):
                token = self.ask(number)
                review = self.get('orders/review', token=token)
                self.assertEqual(review['supplier']['name'], 'Mouser')
                self.assertNotIn('Secret', json.dumps(review))
        (row,) = review['rows']
        self.assertEqual(row['form']['size_code'], '0603')
        reply = self.post('orders/commit', {'token': token, 'lines': [{**row['form'], 'action': 'new'}]})
        self.assertEqual(reply['message'], 'Imported 1 Mouser order line.')
        self.assertEqual(self.part('RC-10K')['quantity'], 25)

    def test_unknown_order_and_missing_key(self):
        fake = self.online(mouser=FakeMouser())
        self.connect()
        self.assertIn('Order was not found', self.refused('GET', 'orders/review', token=self.ask('99999999999')))
        # The number is too large for a web order.
        self.assertEqual(fake.sent('web_order'), [])
        self.delete('settings/mouser')
        self.save_keys(search_key=SEARCH_KEY)
        order = {'order_number': '1', 'supplier': 'mouser'}
        self.assertIn('key for carts and orders', self.refused('POST', 'orders/number', order))


class SearchTests(MouserTestCase):
    def search(self):
        return self.get(
            'catalog', supplier='mouser', component_type='Resistors', resistance_ohm='10k', size_code='0603'
        )

    def test_only_fitting_parts_are_listed(self):
        fake = self.online(
            mouser=FakeMouser(
                part('FITS'),
                part('OTHER-VALUE', Description='Thick Film Resistors - SMD 0603 47Kohms 1%'),
                part('OTHER-SIZE', Description='Thick Film Resistors - SMD 0402 10Kohms 1%'),
                part('NO-SIZE', Description='Thick Film Resistors - SMD 10Kohms 1%'),
                part('NO-VALUE', Description='Thick Film Resistors - SMD 0603'),
                part('KIT', Category='Resistor Kits'),
            )
        )
        self.connect()
        found = self.search()['results']
        self.assertEqual([product['part_number'] for product in found], ['FITS', 'NO-SIZE'])
        self.assertEqual([product['unconfirmed'] for product in found], [[], ['size']])
        self.assertEqual(fake.sent('keyword')[0]['SearchByKeywordRequest']['keyword'], 'resistor 10Kohms 0603')

        fits = found[0]
        item = {'part_number': 'FITS', 'mouser_number': fits['supplier_number'], 'component_type': 'Resistors'}
        self.post('refill/items', item)
        self.prices()
        self.assertEqual(fake.sent('numbers')[-1]['SearchByPartRequest']['mouserPartNumber'], '999-FITS')

    def test_parts_without_stock_are_left_out(self):
        self.online(mouser=FakeMouser(part('HAS-STOCK'), part('NO-STOCK', available=0)))
        self.connect()
        self.assertEqual([product['part_number'] for product in self.search()['results']], ['HAS-STOCK'])

    def test_nothing_found_is_no_mistake(self):
        self.online(mouser=FakeMouser())
        self.connect()
        found = self.search()
        self.assertEqual((found['results'], found['categories']), ([], []))


if __name__ == '__main__':
    unittest.main()
