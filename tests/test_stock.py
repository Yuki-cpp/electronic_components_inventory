"""The history of a part's stock, and undoing changes."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from helpers import AppTestCase

from component_inventory import stock_history


class HistoryTests(AppTestCase):
    def changes(self, part_id='A/1'):
        return self.get('part', id=part_id)['changes']

    def summary(self, part_id='A/1'):
        return [(change['reason'], change['delta'], change['quantity']) for change in self.changes(part_id)]

    def change(self, delta, status=None, part_id='A/1', **data):
        return self.post('part/stock', {'delta': delta, **data}, status, id=part_id)

    def undo(self, change, status=None, part_id='A/1'):
        return self.post('part/stock/undo', {'change': change['id']}, status, id=part_id)

    def test_every_change_of_the_stock_is_remembered(self):
        self.add_part('A/1', quantity=10)
        self.change(-4, note=' Lamp ')
        form = self.get('part', id='A/1')['form']
        self.call('PUT', 'part', data={**form, 'id': 'B', 'quantity': '9'}, id='A/1')
        self.call('PUT', 'part', data={**form, 'id': 'B', 'quantity': '9', 'description': 'New'}, id='B')
        self.assertEqual(self.summary('B'), [('edit', 3, 9), ('change', -4, 6), ('added', 10, 10)])
        lamp = self.changes('B')[1]
        self.assertEqual(lamp['note'], 'Lamp')
        self.assertRegex(lamp['changed_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertIn('at most 200', self.refused('POST', 'part/stock', {'delta': 1, 'note': 'x' * 201}, id='B'))
        self.refused('POST', 'part/stock', {'delta': -10}, id='B')
        self.assertEqual(len(self.changes('B')), 3)

    def test_single_pieces_in_a_row_are_one_change(self):
        self.add_part('A/1', quantity=10)
        for _press in range(3):
            self.change(-1, is_step=True)
        self.change(1, is_step=True)
        self.change(1, is_step=True, note='Lamp')
        self.change(-1)
        steps = [('change', -1, 8), ('step', 1, 9), ('step', 1, 8), ('step', -3, 7), ('added', 10, 10)]
        self.assertEqual(self.summary(), steps)
        with patch.object(stock_history, 'STEP_TIME', -stock_history.STEP_TIME):
            self.change(-1, is_step=True)
            self.change(-1, is_step=True)
        self.assertEqual(self.summary()[:2], [('step', -1, 6), ('step', -1, 7)])

    def test_a_change_is_undone_once_and_later_ones_stay(self):
        self.add_part('A/1', quantity=10)
        self.add_part('OTHER')
        self.change(-6)
        self.change(5)
        added, removed = self.changes()[:2]
        self.assertEqual(self.undo(removed)['quantity'], 15)
        self.assertEqual(self.part('A/1')['quantity'], 15)
        latest = self.changes()
        self.assertEqual((latest[0]['reason'], latest[0]['delta'], latest[0]['can_undo']), ('undo', 6, False))
        self.assertEqual([change['is_undone'] for change in latest], [False, False, True, False])
        self.assertEqual([change['can_undo'] for change in latest], [False, True, False, False])
        for change, part_id in ((removed, 'A/1'), (latest[0], 'A/1'), (latest[-1], 'A/1'), (added, 'OTHER')):
            self.undo(change, 409, part_id)
        self.undo({'id': 'x'}, 409)
        self.change(-13)
        self.assertIn('less than zero', self.undo(added, 400)['error'])
        self.assertEqual(self.part('A/1')['quantity'], 2)

    def test_history_comes_back_with_a_deleted_part(self):
        self.add_part('A/1', quantity=10)
        self.change(-4)
        before = self.changes()
        deleted = self.delete('part', id='A/1')['deleted']
        self.assertEqual(self.rows('SELECT * FROM stock_changes'), [])
        self.post('deleted/restore', {'ids': deleted})
        self.assertEqual(self.changes(), before)
        self.undo(before[0])
        self.assertEqual(self.part('A/1')['quantity'], 10)

    def test_inventory_of_version_1_gets_a_history_and_keeps_everything(self):
        self.database = self.folder / 'version_1.sqlite3'
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript((Path(__file__).parent / 'version_1.sql').read_text(encoding='utf-8'))
        tables = ('components', 'component_fields', 'component_cad', 'refill_items', 'library_items', 'deleted_parts')
        before = {table: [tuple(row.values()) for row in self.rows(f'SELECT * FROM {table}')] for table in tables}
        for _start in range(2):
            self.restart()
        for table, rows in before.items():
            with self.subTest(table=table):
                after = [tuple(row.values()) for row in self.rows(f'SELECT * FROM {table}')]
                # Newer columns are added at the end.
                self.assertEqual([row[: len(old)] for row, old in zip(after, rows, strict=True)], rows)
        self.assertEqual(self.changes('MCU'), [])
        self.change(3, part_id='MCU')
        self.undo(self.changes('MCU')[0], part_id='MCU')
        self.assertEqual(self.part('MCU')['quantity'], 5)
        # It was deleted before there was a history.
        self.post('deleted/restore', {'ids': ['1']})
        self.assertEqual(self.changes('GONE'), [])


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
