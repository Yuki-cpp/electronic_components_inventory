"""Splitting the pieces of a part over several lines of a project, so that they can be on different rails."""

import unittest

from test_projects import ProjectTestCase


class SplitTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('LED', quantity=5)
        self.add_part('LDO')
        self.power = f'projects/{self.project}/power'
        self.five, self.three = (
            self.post(f'{self.power}/rails', {'name': name, 'kind': 'source', 'voltage_v': volts})['id']
            for name, volts in (('5 V', '5'), ('3.3 V', '3.3'))
        )

    def split(self, line, pieces, status=None, **fields):
        return self.post(f'{self.power}/split/{line}', {'pieces': pieces, **fields}, status)

    def join(self, line, other, status=None):
        return self.post(f'{self.power}/join/{line}', {'other': other}, status)

    def pieces(self):
        return {line['id']: line['quantity'] for line in self.show()['lines']}

    def loads(self):
        return {load['line_id']: load for load in self.get(self.power)['loads']}

    def currents(self):
        return {rail['name']: round(rail['current_a'], 6) for rail in self.get(self.power)['rails']}

    def test_pieces_of_a_part_are_on_different_rails(self):
        [line] = self.add(self.own('LED', 5, note='D1-D5'))['ids']
        self.call('PATCH', f'{self.power}/loads/{line}', data={'rail_id': str(self.five), 'current_a': '10'})
        new = self.split(line, 2, rail_id=str(self.three))['id']
        self.assertEqual(self.pieces(), {line: 3, new: 2})
        # The new pieces draw the same.
        self.assertEqual(self.currents(), {'5 V': 0.03, '3.3 V': 0.02})
        # The stock still counts once for all of them.
        self.assertEqual([row['missing'] for row in self.show()['lines']], [0, 0])
        self.assertEqual([row['missing'] for row in self.show(units=2)['lines']], [1, 4])
        other = self.split(line, 1)['id']
        self.assertEqual(self.loads()[other]['inputs'][0]['rail_id'], self.five)
        self.join(line, new)
        self.join(line, other)
        self.assertEqual(self.pieces(), {line: 5})
        self.assertEqual(self.currents(), {'5 V': 0.05, '3.3 V': 0})
        self.assertEqual(self.show()['lines'][0]['note'], 'D1-D5')

    def test_what_cannot_be_split_or_joined_changes_nothing(self):
        line, other = self.add(self.own('LED', 2), self.own('LDO'))['ids']
        for pieces in (0, 2, 9, 'many', None):
            with self.subTest(pieces=pieces):
                self.split(line, pieces, status=400)
        self.assertIn('only one', self.split(other, 1, status=400)['error'])
        self.split(line, 1, status=404, rail_id='999')
        self.split(999, 1, status=404)
        self.assertIn('same part', self.join(line, other, status=409)['error'])
        self.join(line, line, status=409)
        self.join(line, 999, status=404)
        self.assertEqual(self.pieces(), {line: 2, other: 1})

    def test_each_line_of_a_regulator_makes_its_own_rail(self):
        values = {'regulator_type': 'linear', 'output_v': '1.8', 'output_max_a': '500 mA'}
        self.call('PUT', 'part/values', id='LDO', data={'kind': 'regulator', 'values': values})
        [line] = self.add(self.own('LDO', 3))['ids']
        self.call('PATCH', f'{self.power}/loads/{line}', data={'rail_id': str(self.five)})
        second = self.split(line, 1, rail_id=str(self.three))['id']
        third = self.split(line, 1)['id']
        made = {rail['line_id']: rail for rail in self.get(self.power)['rails'] if rail['line_id']}
        self.assertEqual(
            {key: rail['fed_by'] for key, rail in made.items()}, {line: self.five, second: self.three, third: self.five}
        )
        self.assertEqual(len({rail['name'] for rail in made.values()}), 3)
        # A rail that is in use does not go away with its regulator.
        [led] = self.add(self.own('LED'))['ids']
        self.call('PATCH', f'{self.power}/loads/{led}', data={'rail_id': str(made[second]['id'])})
        self.assertIn('still supplies', self.join(line, second, status=409)['error'])
        self.call('PATCH', f'{self.power}/loads/{led}', data={'rail_id': str(made[line]['id'])})
        self.join(line, second)
        self.assertEqual(len([rail for rail in self.get(self.power)['rails'] if rail['line_id']]), 2)

    def test_blocks_pins_connections_and_the_tray_follow_their_pieces(self):
        blocks = f'projects/{self.project}/blocks'
        first, second = self.post(blocks, {'blocks': [{'name': 'One'}, {'name': 'Two'}]})['ids']
        [line] = self.add(self.own('LED', 2, block_id=first))['ids']
        self.add(self.own('LED', 2, block_id=second))
        self.add(self.own('LED', 1))
        bus = {'name': 'Bus', 'kind': 'i2c', 'parts': [{'line_id': line, 'piece': piece} for piece in (1, 4)]}
        self.post(f'projects/{self.project}/connections', bus)
        tray = {'pieces': {f'{line}.{number}': [number, 0, 0] for number in (0, 3)}, 'sizes': {str(line): [1, 1, 1]}}
        self.call(
            'PUT',
            f'projects/{self.project}/tray',
            data={'board': {'shape': 'round', 'width': 50, 'height': 50}, **tray},
        )

        def places():
            rows = self.rows('SELECT block_id, line_id, quantity FROM block_parts ORDER BY block_id, line_id')
            return [tuple(row.values()) for row in rows]

        def chips():
            return [
                tuple(row.values()) for row in self.rows('SELECT line_id, piece FROM connection_parts ORDER BY 1, 2')
            ]

        def layout():
            return self.get(f'projects/{self.project}/tray')['layout']

        before = places(), chips(), layout()
        # The one in no block goes first, and then one of the newest block: the fourth, which is on the bus.
        new = self.split(line, 2)['id']
        self.assertEqual(places(), [(first, line, 2), (second, line, 1), (second, new, 1)])
        self.assertEqual(chips(), [(line, 1), (new, 1)])
        self.assertEqual(layout()['pieces'], {f'{line}.0': [0, 0, 0], f'{new}.0': [3, 0, 0]})
        self.assertEqual(set(layout()['sizes']), {str(line), str(new)})
        self.join(line, new)
        self.assertEqual((places(), chips(), layout()), before)
        # Joined the other way round, the pieces are still in the blocks they were in.
        new = self.split(line, 4)['id']
        self.join(new, line)
        self.assertEqual(places(), [(first, new, 2), (second, new, 2)])
        self.assertEqual(chips(), [(new, 2), (new, 4)])

    def test_a_dropped_part_uses_the_free_pieces_of_every_line(self):
        block = self.post(f'projects/{self.project}/blocks', {'blocks': [{'name': 'One'}]})['ids'][0]
        [line] = self.add(self.own('LED', 2))['ids']
        new = self.split(line, 1)['id']
        for _piece in range(2):
            self.add(self.own('LED', 1, block_id=block))
        self.assertEqual(self.pieces(), {line: 1, new: 1})


if __name__ == '__main__':
    unittest.main()
