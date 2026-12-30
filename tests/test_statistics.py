"""Figures about the whole inventory, and the changes of the stock of all parts."""

from helpers import RESISTOR, AppTestCase


class StatisticsTests(AppTestCase):
    def test_the_figures_count_parts_pieces_and_what_is_missing(self):
        self.add_part('R1', **RESISTOR, quantity=100, location='A1')
        self.add_part('U1', quantity=0, minimum_quantity='5')
        self.add_part('U2', quantity=3, category='ICs')
        project = self.post('projects', {'name': 'Lamp'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'U2', 'quantity': 1}]})
        self.post('part/stock', {'delta': '-10'}, id='R1')
        found = self.get('statistics')
        self.assertEqual((found['parts'], found['pieces'], found['out_of_stock'], found['running_low']), (3, 93, 1, 1))
        types = {row['type']: row for row in found['by_type']}
        self.assertEqual(types['Resistors'], {'type': 'Resistors', 'parts': 1, 'pieces': 90})
        self.assertEqual(found['missing']['location'], 2)
        self.assertEqual(found['missing']['footprint'], 3)
        self.assertEqual(found['most_used'], [{'id': 'U2', 'description': 'Part U2', 'projects': 1}])
        self.assertEqual(found['largest_stock'][0]['id'], 'R1')
        self.assertEqual(len(found['months']), 12)
        this_month = found['months'][-1]
        self.assertEqual((this_month['added'], this_month['taken']), (103, 10))

    def test_the_changes_of_all_parts_are_in_one_list(self):
        self.add_part('A', quantity=1)
        self.add_part('B', quantity=2)
        self.post('part/stock', {'delta': '4', 'note': 'Found more'}, id='A')
        shown = self.get('activity')
        self.assertEqual(shown['total'], 3)
        newest = shown['changes'][0]
        self.assertEqual(
            (newest['component_id'], newest['delta'], newest['note'], newest['can_undo']), ('A', 4, 'Found more', True)
        )
        self.assertEqual([row['component_id'] for row in self.get('activity', reason='added')['changes']], ['B', 'A'])
        self.assertEqual(len(self.get('activity', limit='1', offset='1')['changes']), 1)
        self.assertIn('whole numbers', self.get('activity', 400, limit='lots')['error'])
        self.assertIn('kind of change', self.get('activity', 400, reason='magic')['error'])
        self.assertIn('whole numbers', self.get('activity', 400, offset='9' * 30)['error'])

    def test_a_change_that_was_undone_counts_for_nothing(self):
        self.add_part('A', quantity=10)
        self.post('part/stock', {'delta': '-5'}, id='A')
        change = self.get('activity')['changes'][0]['id']
        self.post('part/stock/undo', {'change': str(change)}, id='A')
        this_month = self.get('statistics')['months'][-1]
        self.assertEqual((this_month['added'], this_month['taken']), (10, 0))
