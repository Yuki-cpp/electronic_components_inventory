"""Importing a DigiKey order by its number: which sign-in reads it, and which numbers work."""

import unittest
from datetime import date
from unittest.mock import patch

from fake_digikey import FakeDigiKey
from helpers import AppTestCase

from component_inventory import digikey, web


def line(number, quantity, backordered=0):
    return {
        'DigiKeyProductNumber': f'{number}-ND',
        'ManufacturerProductNumber': number,
        'Description': f'PART {number}',
        'QuantityOrdered': quantity,
        'QuantityBackOrder': backordered,
    }


# A website order with two sales orders, because part of it was sent later, and an older order of one sales order.
ORDERS = [
    {
        'OrderNumber': 98765432101,
        'SalesOrders': [
            {'SalesOrderId': 81000001, 'LineItems': [line('R1', 100), line('C1', 50)]},
            {'SalesOrderId': 81000002, 'LineItems': [line('U1', 2, backordered=1)]},
        ],
    },
    {'OrderNumber': 98765432000, 'SalesOrders': [{'SalesOrderId': 80999999, 'LineItems': [line('D1', 10)]}]},
]


class DigiKeyOrderTests(AppTestCase):
    def online(self, **replies):
        fake = FakeDigiKey(orders=ORDERS, **replies)
        patcher = patch.object(web, 'urlopen', fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def connect(self):
        self.call('PUT', 'settings/digikey', data={'client_id': 'ID', 'client_secret': 'very-secret'})

    def sign_in(self, **account):
        self.post('settings/account', {'callback': 'https://localhost', **account})
        self.post('settings/account/finish', {'address': 'https://localhost/?code=CODE&scope=&state=null'})

    def review(self, number, status=None):
        token = self.post('orders/number', {'order_number': number})['token']
        return self.get('orders/review', status, token=token)

    def ordered(self, review):
        return sorted((row['line']['manufacturer_part_number'], row['form']['quantity']) for row in review['rows'])

    def test_signed_in_account_reads_its_orders(self):
        fake = self.online(product=(404, {}))
        self.connect()
        self.sign_in(account_id='42')
        review = self.review('81000001')
        self.assertEqual(self.ordered(review), [('C1', '50'), ('R1', '100')])
        (request,) = fake.sent('salesorder')
        # Orders belong to the user, so the sign-in for the account is used, not the app's own key.
        self.assertEqual(request.headers['Authorization'], 'Bearer USER1')
        self.assertEqual(request.headers['X-digikey-account-id'], '42')

    def test_website_order_number_finds_all_its_sales_orders(self):
        fake = self.online(product=(404, {}))
        self.connect()
        self.sign_in()
        review = self.review('98765432101')
        self.assertEqual(self.ordered(review), [('C1', '50'), ('R1', '100'), ('U1', '2')])
        # The number is too large to be a sales order, so DigiKey is not asked for one by it.
        self.assertEqual(
            [request.full_url.rsplit('/', 1)[1] for request in fake.sent('salesorder')], ['81000001', '81000002']
        )
        self.assertTrue(all(request.headers['Authorization'] == 'Bearer USER1' for request in fake.sent('orders')))

    def test_website_order_number_that_fits_a_sales_order(self):
        orders = [{'OrderNumber': 5551234, 'SalesOrders': [{'SalesOrderId': 81000003, 'LineItems': [line('Q1', 3)]}]}]
        fake = FakeDigiKey(orders=orders, product=(404, {}))
        with patch.object(web, 'urlopen', fake):
            self.connect()
            self.sign_in()
            review = self.review('5551234')
        self.assertEqual(self.ordered(review), [('Q1', '3')])

    def test_app_key_alone_needs_the_account_id_to_search(self):
        fake = self.online(product=(404, {}))
        self.connect()
        error = self.review('98765432101', 400)['error']
        self.assertIn('found no order 98765432101', error)
        self.assertIn('sign in to it in Settings', error)
        # Without an account DigiKey shows no order history to the app's own key, so it is not asked.
        self.assertEqual(fake.sent('orders'), [])
        self.assertEqual(fake.sent('salesorder'), [])

    def test_app_key_with_an_account_id(self):
        with self.app.app_context():
            from component_inventory.database import save_settings

            save_settings(digikey_account_id='42')
        fake = self.online(product=(404, {}))
        self.connect()
        self.assertEqual(self.ordered(self.review('80999999')), [('D1', '10')])
        (request,) = fake.sent('salesorder')
        self.assertEqual(request.headers['Authorization'], 'Bearer APP')
        self.assertEqual(request.headers['X-digikey-account-id'], '42')

    def test_unknown_order_when_signed_in(self):
        fake = self.online(product=(404, {}))
        self.connect()
        self.sign_in()
        error = self.review('12345', 400)['error']
        self.assertIn('found no order 12345', error)
        self.assertNotIn('sign in', error)
        # The history is searched page by page, three years back, and no further.
        self.assertEqual(len(fake.sent('orders')), 3)

    def test_refusals_are_explained(self):
        self.online(salesorder=(403, {}))
        self.connect()
        self.assertIn('sign in to it in Settings', self.review('123', 400)['error'])
        fake = self.online(salesorder=(403, {}))
        self.sign_in()
        self.assertIn('Order Status', self.review('123', 400)['error'])
        fake.replies['salesorder'] = (400, {'ErrorDetails': 'The sales order id is not valid.'})
        self.assertIn('DigiKey says: The sales order id is not valid.', self.review('123', 400)['error'])

    def test_ended_sign_in_falls_back_to_the_app_key(self):
        fake = self.online(product=(404, {}))
        self.connect()
        self.sign_in()
        self.app.extensions['digikey_account_token'].clear()
        fake.replies['token'] = None

        def refuse_renewal(request):
            if b'refresh_token' in request.data:
                return 400, {}
            return {'access_token': 'APP', 'expires_in': 600}

        fake.reply_token = refuse_renewal
        self.review('81000001')
        self.assertEqual(fake.sent('salesorder')[-1].headers['Authorization'], 'Bearer APP')
        # When the app's key finds nothing, the user learns that the sign-in has ended.
        self.app.extensions['digikey_account_token'].clear()
        error = self.review('12345', 400)['error']
        self.assertIn('found no order 12345', error)
        self.assertIn('sign-in has ended', error)

    def test_other_problems_of_the_sign_in_are_not_hidden(self):
        fake = self.online(product=(404, {}))
        self.connect()
        self.sign_in()
        self.app.extensions['digikey_account_token'].clear()
        fake.replies['token'] = (429, {})
        self.assertIn('request limit', self.review('81000001', 400)['error'])
        self.assertEqual(fake.sent('salesorder'), [])

    def test_a_refused_number_is_still_looked_for_in_the_history(self):
        orders = [{'OrderNumber': 5551234, 'SalesOrders': [{'SalesOrderId': 81000003, 'LineItems': [line('Q1', 3)]}]}]
        fake = FakeDigiKey(orders=orders, product=(404, {}))
        answer = fake.reply_salesorder

        def refuse_order_numbers(request):
            if request.full_url.endswith('/5551234'):
                return 400, {'ErrorDetails': 'Not a sales order.'}
            return answer(request)

        fake.reply_salesorder = refuse_order_numbers
        with patch.object(web, 'urlopen', fake):
            self.connect()
            self.sign_in()
            self.assertEqual(self.ordered(self.review('5551234')), [('Q1', '3')])
            # A number that the history does not know either gets DigiKey's own reason.
            fake.orders = []
            self.assertIn('DigiKey says: Not a sales order.', self.review('5551234', 400)['error'])

    def test_a_problem_while_searching_is_not_hidden_by_the_refusal(self):
        fake = self.online(product=(404, {}), salesorder=(403, {}))
        fake.replies['orders'] = (429, {})
        self.connect()
        self.sign_in()
        self.assertIn('request limit', self.review('5551234', 400)['error'])

    def test_an_order_without_sales_orders_yet(self):
        fake = FakeDigiKey(orders=[{'OrderNumber': 98765432999, 'SalesOrders': []}], product=(404, {}))
        with patch.object(web, 'urlopen', fake):
            self.connect()
            self.sign_in()
            self.assertIn('no sales orders for order 98765432999 yet', self.review('98765432999', 400)['error'])

    def test_a_missing_sales_order_is_not_left_out_quietly(self):
        fake = self.online(product=(404, {}))
        answer = fake.reply_salesorder
        fake.reply_salesorder = lambda request: (404, {}) if request.full_url.endswith('/81000002') else answer(request)
        self.connect()
        self.sign_in()
        self.assertIn('did not send sales order 81000002', self.review('98765432101', 400)['error'])

    def test_the_history_follows_the_total(self):
        many = [
            {'OrderNumber': 1000 + number, 'SalesOrders': [{'SalesOrderId': number + 1, 'LineItems': [line('X', 1)]}]}
            for number in range(30)
        ]
        fake = FakeDigiKey(orders=many, product=(404, {}))
        answer = fake.reply_orders

        def ten_at_most(request):
            reply = answer(request)
            return {**reply, 'Orders': reply['Orders'][:10]}

        fake.reply_orders = ten_at_most
        with patch.object(web, 'urlopen', fake):
            self.connect()
            self.sign_in()
            self.assertIn('found no order 99999999999', self.review('99999999999', 400)['error'])
        # Fewer than asked for on a page does not end the search before the 30 orders that DigiKey counts: it goes on
        # until a page is empty.
        self.assertEqual(len(fake.sent('orders')), 3 * 3)


class SearchDatesTests(unittest.TestCase):
    def test_each_year_is_searched_newest_first(self):
        asked = []

        def answer(request, refused, explain):
            asked.append(request.full_url)
            return {'Orders': []}

        with patch.object(digikey, 'call_api', answer):
            self.assertEqual(digikey.find_sales_orders(1, {}, '', today=date(2026, 12, 31)), [])
        self.assertEqual(len(asked), 3)
        self.assertIn('StartDate=2025-12-31&EndDate=2026-12-31', asked[0])
        self.assertIn('StartDate=2024-01-01&EndDate=2024-12-31', asked[2])


if __name__ == '__main__':
    unittest.main()
