"""Remembering which orders were imported, so that none is imported twice."""

import io
import unittest

from fake_digikey import FakeDigiKey
from fake_mouser import FakeMouser, part
from test_digikey_import import SAMPLE_ORDER_TEXT, make_pdf
from test_labels import code
from test_mouser import MouserTestCase


def bag(name, quantity, order='271000001', line='1'):
    return code(f'K{order}', f'14K{line}', f'1P{name}', f'Q{quantity}', '1VExample Inc.')


def order_line(name, quantity):
    details = {'MouserPartNumber': f'999-{name}', 'ManufacturerPartNumber': name, 'PartDescription': f'Part {name}'}
    return {'Quantity': quantity, 'ProductInfo': {**details, 'ManufacturerName': 'Example Inc.'}}


class HistoryTests(MouserTestCase):
    def setUp(self):
        super().setUp()
        orders = {
            '271000001': [order_line('A', 100), order_line('B', 5)],
            '271000002': [order_line('A', 30)],
        }
        self.mouser = self.online(FakeDigiKey(), FakeMouser(part('A'), part('B'), orders=orders))
        self.connect(digikey=True)

    def order(self, number='271000001'):
        return self.review(self.post('orders/number', {'order_number': number, 'supplier': 'mouser'})['token'])

    def bags(self, *codes):
        return self.review(self.post('orders/bags', {'codes': codes})['token'])

    def review(self, token):
        self.token = token
        self.rows_shown = self.get('orders/review', token=token)['rows']
        return [(row['action'], int(row['form']['quantity']), row['imported'] is not None) for row in self.rows_shown]

    def save(self, *actions, status=None, token=None, **changes):
        """Import with the given actions, or else with those that the review proposes."""
        lines = [
            {**row['form'], **changes, 'action': action, 'target_id': row['target_id']}
            for row, action in zip(self.rows_shown, actions or [row['action'] for row in self.rows_shown], strict=True)
        ]
        return self.post('orders/commit', {'token': token or self.token, 'lines': lines}, status)

    def stock(self, name='A'):
        return self.part(name)['quantity']

    def test_an_order_is_skipped_the_second_time(self):
        self.assertEqual(self.order(), [('new', 100, False), ('new', 5, False)])
        self.save()
        self.assertEqual(self.order(), [('skip', 100, True), ('skip', 5, True)])
        self.assertEqual(self.rows_shown[0]['imported']['left'], 0)
        self.assertIn('at least one', self.save(status=400)['error'])
        # Another order of the same part is not the same.
        self.assertEqual(self.order('271000002'), [('update', 30, False)])
        # The user may still add it.
        self.order()
        self.save('update', 'skip')
        self.assertEqual((self.stock(), self.stock('B')), (200, 5))

    def test_a_skipped_line_can_be_imported_later(self):
        self.order()
        self.save('new', 'skip')
        self.assertEqual(self.order(), [('skip', 100, True), ('new', 5, False)])

    def test_the_quantity_of_the_order_counts_and_not_what_the_user_enters(self):
        self.order()
        self.save('new', 'skip', quantity='98')
        self.assertEqual(self.stock(), 98)
        self.assertEqual(self.order()[0], ('skip', 100, True))

    def test_bags_and_the_whole_order_know_of_each_other(self):
        self.assertEqual(self.bags(bag('A', 40)), [('new', 40, False)])
        self.save()
        # The rest of the order is still to be imported.
        self.assertEqual(self.order(), [('update', 60, True), ('new', 5, False)])
        self.save()
        self.assertEqual(self.stock(), 100)
        self.assertEqual(self.order()[0], ('skip', 100, True))
        self.assertEqual(self.bags(bag('A', 40), bag('B', 5, line='2')), [('skip', 40, True), ('skip', 5, True)])
        # One bag of a known order and one of another order: only the new one is proposed.
        self.assertEqual(self.bags(bag('A', 40), bag('A', 7, order='9')), [('update', 7, True)])

    def test_a_number_of_the_customer_on_the_label_counts_too(self):
        self.bags(bag('A', 40, order='MY PO 7'))
        self.save()
        self.assertEqual(self.bags(bag('A', 40, order='MY PO 7')), [('skip', 40, True)])
        self.assertEqual(self.bags(bag('A', 40, order='')), [('update', 40, False)])

    def test_both_numbers_of_a_mouser_order_are_known(self):
        self.mouser.orders['web 5551234'] = self.mouser.orders['271000001']
        reply = self.mouser.reply_order
        self.mouser.reply_order = lambda number: {**reply(number), 'SalesOrderId': 271000001, 'WebOrderId': 5551234}
        self.order('271000001')
        self.save()
        self.assertEqual(self.order('5551234')[0], ('skip', 100, True))
        self.assertEqual(self.bags(bag('A', 100, order='5551234')), [('skip', 100, True)])

    def test_undone_and_deleted_imports_do_not_count(self):
        self.add_part('A', quantity=1)
        self.order()
        self.save()
        (change,) = [change for change in self.get('part', id='A')['changes'] if change['reason'] == 'order']
        self.post('part/stock/undo', {'change': change['id']}, id='A')
        deleted = self.delete('part', id='B')
        self.assertEqual(self.order(), [('update', 100, False), ('new', 5, False)])
        self.assertEqual(self.get('orders/history')['orders'], [])
        self.post('deleted/restore', {'ids': deleted['deleted']})
        self.assertEqual(self.order()[1], ('skip', 5, True))

    def test_the_same_order_on_two_pages_is_saved_once(self):
        self.add_part('A', quantity=1)
        self.add_part('B', quantity=1)
        self.order()
        first, rows = self.token, self.rows_shown
        self.order()
        self.save()
        self.rows_shown = rows
        self.assertIn('in the meantime', self.save(status=409, token=first)['error'])
        self.assertEqual(self.stock(), 101)
        self.assertEqual(self.review(first), [('skip', 100, True), ('skip', 5, True)])

    def test_a_pdf_and_the_order_number_are_the_same_order(self):
        def upload(text):
            pdfs = [(io.BytesIO(make_pdf(text.splitlines())), 'a.pdf')]
            return self.review(self.call('POST', 'orders/pdf', files={'pdf': pdfs})['token'])

        upload(SAMPLE_ORDER_TEXT)
        self.save(component_type='Others')
        self.assertEqual([row[0] for row in upload(SAMPLE_ORDER_TEXT)], ['skip', 'skip'])
        text = code('1PCRCW060360R4FKEA', '1K100000000', 'Q9', '11ZPICK')
        self.assertEqual(self.bags(text), [('skip', 9, True)])
        # Without a number, the app cannot tell.
        unnumbered = SAMPLE_ORDER_TEXT.replace('PO Acknowledgement 100000000\n', '')
        self.assertEqual([row[0] for row in upload(unnumbered)], ['update', 'update'])

    def test_history_lists_orders_with_their_parts(self):
        self.order()
        self.save()
        self.order('271000002')
        self.save()
        self.call('PUT', 'part', data={**self.rows_shown[0]['form'], 'id': 'A2', 'quantity': 130}, id='A')
        latest, first = self.get('orders/history')['orders']
        self.assertEqual((latest['supplier_name'], latest['order_number']), ('Mouser', '271000002'))
        self.assertEqual(first['parts'], [{'id': 'A2', 'quantity': 100}, {'id': 'B', 'quantity': 5}])


if __name__ == '__main__':
    unittest.main()
