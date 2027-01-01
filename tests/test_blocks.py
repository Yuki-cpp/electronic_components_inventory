"""The block diagram of a project."""

import sqlite3
import unittest
from contextlib import closing

from test_projects import ProjectTestCase


class BlockTestCase(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.path = f'projects/{self.project}/blocks'
        self.add_part('A')
        self.add_part('B')
        self.power, self.sensors = self.post(
            self.path, {'blocks': [{'name': 'Power', 'kind': 'power', 'x': 40, 'y': 60}, {'name': 'Sensors'}]}
        )['ids']

    def drop(self, block, part_id, quantity=1, status=None):
        ids = self.add(self.own(part_id, quantity, block_id=block), status=status)['ids']
        return ids[0]

    def parts(self, project=None):
        """Return the parts of each block as {name: {line: quantity}}."""
        blocks = self.get(f'projects/{project or self.project}/blocks')['blocks']
        return {block['name']: {part['line_id']: part['quantity'] for part in block['parts']} for block in blocks}

    def quantity(self, part_id='A'):
        return self.lines()[part_id]['quantity']


class BlockTests(BlockTestCase):
    def test_blocks_are_added_changed_and_checked(self):
        shown = self.get(self.path)['blocks']
        self.assertEqual([(b['name'], b['kind']) for b in shown], [('Power', 'power'), ('Sensors', 'other')])
        self.assertEqual((shown[0]['x'], shown[0]['y']), (40, 60))
        # One without a place does not cover the others.
        self.assertGreaterEqual(abs(shown[1]['x'] - 40) + abs(shown[1]['y'] - 60), 200)
        self.call('PATCH', f'{self.path}/{self.power}', data={'x': 200, 'name': 'Supply'})
        block = self.get(self.path)['blocks'][0]
        self.assertEqual((block['name'], block['kind'], block['x'], block['y']), ('Supply', 'power', 200, 60))
        for data, message in (
            ({'name': ' '}, 'Enter a name'),
            ({'name': 'x' * 61}, 'at most 60'),
            ({'kind': 'magic'}, 'what the block is'),
            ({'x': -1}, 'outside'),
            ({'y': 'far'}, 'outside'),
            ({}, 'what to change'),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.refused('PATCH', f'{self.path}/{self.power}', data))
        self.refused('POST', self.path, {'blocks': [{'name': 'Fine'}, {'name': ''}]})
        self.assertEqual(len(self.get(self.path)['blocks']), 2)
        other = self.post('projects', {'name': 'Radio'})['id']
        self.refused('PATCH', f'projects/{other}/blocks/{self.power}', {'x': 1}, status=404)

    def test_a_dropped_part_fills_the_parts_list(self):
        line = self.drop(self.power, 'A', 2)
        self.assertEqual(self.quantity(), 2)
        self.assertEqual(self.parts(), {'Power': {line: 2}, 'Sensors': {}})
        # Another block needs its own pieces of the same line.
        self.assertEqual(self.drop(self.sensors, 'A'), line)
        self.assertEqual(self.quantity(), 3)
        self.assertEqual(self.parts(), {'Power': {line: 2}, 'Sensors': {line: 1}})
        self.refused('POST', f'projects/{self.project}/parts', {'parts': [self.own('B', block_id=99)]}, status=404)
        self.assertNotIn('B', self.lines())

    def test_pieces_in_no_block_are_used_before_the_project_needs_more(self):
        self.add(self.own('A', 3))
        line = self.drop(self.power, 'A', 2)
        self.assertEqual(self.quantity(), 3)
        self.drop(self.power, 'A', 2)
        self.assertEqual((self.quantity(), self.parts()['Power']), (4, {line: 4}))

    def test_quantities_of_blocks_and_of_the_project_follow_each_other(self):
        line = self.drop(self.power, 'A', 2)
        self.drop(self.sensors, 'A', 2)
        path = f'{self.path}/{self.power}/lines/{line}'
        self.call('PATCH', path, data={'quantity': 5})
        self.assertEqual(self.quantity(), 7)
        self.call('PATCH', path, data={'quantity': 1})
        self.assertEqual(self.quantity(), 3)
        self.refused('PATCH', path, {'quantity': 0})
        # Fewer in the parts list: the newest block gives its pieces first.
        self.call('PATCH', f'projects/{self.project}/parts/{line}', data={'quantity': 2})
        self.assertEqual(self.parts(), {'Power': {line: 1}, 'Sensors': {line: 1}})
        self.call('PATCH', f'projects/{self.project}/parts/{line}', data={'quantity': 1})
        self.assertEqual(self.parts(), {'Power': {line: 1}, 'Sensors': {}})
        # More of them there are in no block, and used up first.
        self.call('PATCH', f'projects/{self.project}/parts/{line}', data={'quantity': 3})
        self.call('PATCH', path, data={'quantity': 2})
        self.assertEqual(self.quantity(), 3)

    def test_parts_move_between_blocks(self):
        line = self.add(self.own('A', 3))['ids'][0]
        self.post(f'{self.path}/{self.power}/lines', {'line_id': line})
        self.assertEqual(self.parts()['Power'], {line: 3})
        self.refused('POST', f'{self.path}/{self.power}/lines', {'line_id': line}, status=409)
        self.post(f'{self.path}/{self.sensors}/lines', {'line_id': line, 'from_block': self.power})
        self.assertEqual(self.parts(), {'Power': {}, 'Sensors': {line: 3}})
        # To where it is already.
        self.post(f'{self.path}/{self.sensors}/lines', {'line_id': line, 'from_block': self.sensors})
        self.assertEqual(self.parts()['Sensors'], {line: 3})
        self.refused(
            'POST', f'{self.path}/{self.sensors}/lines', {'line_id': line, 'from_block': self.power}, status=404
        )
        self.delete(f'{self.path}/{self.sensors}/lines/{line}')
        self.assertEqual((self.parts()['Sensors'], self.quantity()), ({}, 3))
        self.refused('DELETE', f'{self.path}/{self.sensors}/lines/{line}', status=404)

    def test_undo_brings_back_a_part_in_its_blocks(self):
        line = self.drop(self.power, 'A', 2)
        self.drop(self.sensors, 'A', 1)
        removed = self.delete(f'projects/{self.project}/parts/{line}')
        self.assertEqual(self.parts(), {'Power': {}, 'Sensors': {}})
        new = self.add(self.own('A', 3, restore=removed['restore']))['ids'][0]
        self.assertEqual(self.parts(), {'Power': {new: 2}, 'Sensors': {new: 1}})

    def test_a_deleted_block_leaves_its_parts_and_comes_back_with_its_lines(self):
        line = self.drop(self.power, 'A', 2)
        self.post(f'{self.path}/links', {'from_block': self.power, 'to_block': self.sensors, 'kind': 'i2c'})
        restore = self.delete(f'{self.path}/{self.power}')['restore']
        self.assertEqual((self.quantity(), self.get(self.path)['links']), (2, []))
        block = self.post(self.path, {'blocks': [restore]})['ids'][0]
        self.assertEqual(self.parts()['Power'], {line: 2})
        shown = self.get(self.path)
        self.assertEqual((shown['blocks'][-1]['x'], shown['blocks'][-1]['kind']), (40, 'power'))
        [link] = shown['links']
        self.assertEqual((link['from_block'], link['to_block'], link['kind']), (block, self.sensors, 'i2c'))

    def test_a_copy_of_the_project_has_its_own_diagram(self):
        self.drop(self.power, 'A', 2)
        self.post(f'{self.path}/links', {'from_block': self.power, 'to_block': self.sensors, 'label': 'IRQ'})
        copy = self.post(f'projects/{self.project}/copy')['id']
        [line] = self.show(project=copy)['lines']
        self.assertEqual(self.parts(copy), {'Power': {line['id']: 2}, 'Sensors': {}})
        shown = self.get(f'projects/{copy}/blocks')
        [link] = shown['links']
        ids = [block['id'] for block in shown['blocks']]
        self.assertEqual([link['from_block'], link['to_block'], link['label']], [*ids, 'IRQ'])
        self.assertNotIn(self.power, ids)


class LinkTests(BlockTestCase):
    def test_lines_are_drawn_changed_and_deleted(self):
        ends = {'from_block': self.power, 'to_block': self.sensors}
        link = self.post(f'{self.path}/links', {**ends, 'kind': 'spi'})['id']
        self.call('PATCH', f'{self.path}/links/{link}', data={'label': 'Fast'})
        self.assertEqual(self.get(self.path)['links'], [{'id': link, **ends, 'kind': 'spi', 'label': 'Fast'}])
        self.refused('PATCH', f'{self.path}/links/{link}', {'kind': 'rope'})
        self.refused('POST', f'{self.path}/links', {**ends, 'to_block': self.power})
        self.refused('POST', f'{self.path}/links', {**ends, 'to_block': 99}, status=404)
        self.delete(f'{self.path}/links/{link}')
        self.refused('DELETE', f'{self.path}/links/{link}', status=404)
        self.assertEqual(self.get(self.path)['links'], [])

    def test_power_is_drawn_from_the_block_of_the_regulator(self):
        regulator, sensor = self.drop(self.power, 'A'), self.drop(self.sensors, 'B')
        base = f'projects/{self.project}/power'
        rail = self.post(f'{base}/rails', {'name': '3.3 V', 'kind': 'source', 'voltage_v': '3.3'})['id']
        self.call('PATCH', f'{base}/loads/{sensor}', data={'rail_id': rail})
        # As long as no part makes the rail, it is a block of its own.
        shown = self.get(self.path)
        [supply] = shown['supplies']
        self.assertEqual((supply['id'], supply['name'], supply['x']), (-rail, '3.3 V', None))
        self.assertEqual([(row['from_block'], row['to_block']) for row in shown['power']], [(-rail, self.sensors)])
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('UPDATE project_rails SET line_id = ? WHERE id = ?', (regulator, rail))
            db.commit()
        [power] = self.get(self.path)['power']
        self.assertEqual((power['name'], power['from_block'], power['to_block']), ('3.3 V', self.power, self.sensors))
        self.assertEqual(self.get(self.path)['supplies'], [])

    def test_a_supply_without_a_part_is_moved_and_feeds_what_is_behind_it(self):
        regulator, sensor = self.drop(self.power, 'A'), self.drop(self.sensors, 'B')
        base = f'projects/{self.project}/power'
        usb = self.post(f'{base}/rails', {'name': 'USB', 'kind': 'source', 'voltage_v': '5'})['id']
        other = self.post(f'{base}/rails', {'name': '3 V', 'kind': 'linear', 'voltage_v': '3', 'fed_by': str(usb)})[
            'id'
        ]
        self.call('PATCH', f'{base}/loads/{regulator}', data={'rail_id': str(usb)})
        self.call('PATCH', f'{base}/loads/{sensor}', data={'rail_id': str(other)})
        power = self.get(self.path)['power']
        self.assertEqual(
            {(row['name'], row['from_block'], row['to_block']) for row in power},
            {('USB', -usb, self.power), ('USB', -usb, -other), ('3 V', -other, self.sensors)},
        )
        self.call('PATCH', f'{self.path}/supplies/{usb}', data={'x': 20, 'y': 300})
        self.assertEqual([(row['x'], row['y']) for row in self.get(self.path)['supplies']], [(20, 300), (None, None)])
        self.refused('PATCH', f'{self.path}/supplies/{usb}', {'x': -20, 'y': 300})
        self.refused('PATCH', f'{self.path}/supplies/{usb}', {'x': 20})
        self.refused('PATCH', f'{self.path}/supplies/999', {'x': 20, 'y': 300}, status=404)
        copy = self.post(f'projects/{self.project}/copy')['id']
        self.assertEqual(self.get(f'projects/{copy}/blocks')['supplies'][0]['y'], 300)


if __name__ == '__main__':
    unittest.main()
