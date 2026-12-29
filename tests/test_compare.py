"""The prices on the page that compares parts."""

import unittest

from fake_digikey import FakeDigiKey, product
from fake_mouser import FakeMouser, part
from test_mouser import MouserTestCase


class ComparePricesTests(MouserTestCase):
    def compare(self, *part_ids, quantity=100, status=None):
        return self.get('compare/prices', status, id=part_ids, quantity=quantity)

    def test_every_part_has_its_prices_and_the_cheapest_one_is_named(self):
        # 100 pieces of A cost $1.23 at DigiKey and $1.20 at Mouser. B is only at DigiKey, for $1.00.
        self.online(
            FakeDigiKey(product('PART-A'), product('PART-B', prices=((1, 0.2), (100, 0.01)))),
            FakeMouser(part('PART-A')),
        )
        self.connect(digikey=True)
        self.add_part('PART-A')
        self.add_part('PART-B')
        prices = self.compare('PART-B', 'PART-A')
        self.assertEqual([row['id'] for row in prices['rows']], ['PART-B', 'PART-A'])
        second = prices['rows'][1]
        self.assertEqual(
            {key: offer['total'] for key, offer in second['offers'].items()}, {'digikey': '$1.23', 'mouser': '$1.20'}
        )
        self.assertEqual(second['supplier'], 'mouser')
        self.assertEqual(prices['cheapest'], ['PART-B'])
        # For a single piece it is the other way around.
        self.assertEqual(self.compare('PART-A', 'PART-B', quantity=1)['cheapest'], ['PART-A'])
        # Looking puts nothing on the refill list.
        self.assertEqual(self.list_size(), 0)

    def test_the_numbers_of_the_supplier_are_used(self):
        self.online(FakeDigiKey(product('REAL-NUMBER')))
        self.call('PUT', 'settings/digikey', data={'client_id': 'ID', 'client_secret': 'very-secret'})
        self.add_part('MY-NAME', custom_fields=[{'name': 'Manufacturer Part Number', 'value': 'REAL-NUMBER'}])
        self.assertIn('total', self.compare('MY-NAME')['rows'][0]['offers']['digikey'])

    def test_no_part_is_the_cheapest_when_that_says_nothing(self):
        self.online(
            mouser=FakeMouser(
                part('SAME-1'),
                part('SAME-2'),
                part('SCARCE', prices=((1, '$0.001'),), available=3),
            )
        )
        self.connect()
        for part_id in ('SAME-1', 'SAME-2', 'SCARCE', 'UNKNOWN'):
            self.add_part(part_id)
        for others in ((), ('SAME-2',), ('SCARCE',), ('UNKNOWN',)):
            with self.subTest(others=others):
                self.assertEqual(self.compare('SAME-1', *others)['cheapest'], [])

    def test_wrong_requests_are_refused(self):
        self.add_part('A')
        self.assertIn('Component not found', self.compare('A', 'GONE', status=404)['error'])
        self.compare(status=400)
        self.compare('A', 'B', 'C', 'D', 'E', status=400)
        for quantity in ('', '0', '-1', '1.5', 'x', 1_000_001):
            with self.subTest(quantity=quantity):
                self.compare('A', quantity=quantity, status=400)
        # Without a supplier it says what to do.
        self.assertIn('in Settings first', self.compare('A', status=400)['error'])


if __name__ == '__main__':
    unittest.main()
