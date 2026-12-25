"""Bringing back a refill list that was cleared."""

import unittest

from helpers import AppTestCase


class ClearedListTests(AppTestCase):
    def items(self):
        return [(item['part_number'], item['quantity']) for item in self.get('refill')['items']]

    def test_cleared_refill_list_can_be_brought_back(self):
        for part_id in ('A', 'B', 'GONE'):
            self.add_part(part_id)
            self.post('refill/items', {'component_id': part_id})
        self.post('refill/items', {'part_number': 'NEW', 'description': 'Not in the inventory'})
        self.call('PATCH', 'refill/items', data={'item': '1', 'quantity': 77})
        self.assertIn('no longer', self.refused('POST', 'refill/restore', {}, 409))
        self.delete('refill/items', all=1)
        # Clearing the empty list again must not lose what was on it.
        self.delete('refill/items', all=1)
        self.delete('part', id='GONE')
        self.post('refill/items', {'component_id': 'B'})
        self.call('PATCH', 'refill/items', data={'item': str(self.get('refill')['items'][0]['id']), 'quantity': 5})
        self.assertEqual(self.post('refill/restore')['count'], 3)
        self.assertCountEqual(self.items(), [('A', 77), ('B', 5), ('NEW', 10)])
        self.refused('POST', 'refill/restore', {}, 409)

    def test_reset_forgets_the_cleared_list(self):
        self.add_part('A')
        self.post('refill/items', {'component_id': 'A'})
        self.delete('refill/items', all=1)
        self.post('settings/reset', {'confirm': 'RESET'})
        self.refused('POST', 'refill/restore', {}, 409)


if __name__ == '__main__':
    unittest.main()
