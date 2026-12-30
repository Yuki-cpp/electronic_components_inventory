"""Saving parts to a file, and adding the parts of such a file to an inventory, with its conflicts."""

import io
import json

from helpers import RESISTOR, AppTestCase

from component_inventory import backups

PDF = b'%PDF-1.4 made up'


class ExchangeTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part(
            'R1', **RESISTOR, quantity=100, location='Drawer 1', custom_fields=[{'name': 'Maker', 'value': 'A'}]
        )
        self.add_part('U1', quantity=3, description='IC MCU')
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(PDF), 'u1.pdf')]}, id='U1')
        self.post(
            'part/companions', {'type': 'Resistors', 'purpose': 'Pull-up', 'value': '10k', 'part_id': 'R1'}, id='U1'
        )

    def export(self, **form):
        response = self.client.post('/api/exchange/export', json=form, headers={'X-Inventory': '1'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[:300])
        self.assertIn('attachment', response.headers['Content-Disposition'])
        return response.get_data()

    def send(self, path, content, status=None, choices=None, name='parts.json'):
        files = {'file': (io.BytesIO(content), name)}
        if choices is not None:
            files['choices'] = json.dumps(choices)
        return self.call('POST', f'exchange/{path}', status, files=files)

    def fresh(self):
        """Start again with an empty inventory in another folder."""
        self.database = self.folder / 'other.sqlite3'
        self.restart()

    def test_everything_goes_into_another_inventory(self):
        content = self.export(files=True, history=True)
        data = json.loads(content)
        self.assertEqual((data['format'], len(data['parts'])), ('component-inventory-parts', 2))
        self.fresh()
        reviewed = self.send('review', content)
        self.assertEqual(reviewed['counts'], {'new': 2, 'same': 0, 'conflict': 0})
        result = self.send('import', content, choices={})
        self.assertEqual((result['added'], result['message']), (2, '2 parts added.'))
        resistor = self.part('R1')
        self.assertEqual(
            (resistor['quantity'], resistor['location'], resistor['resistance_ohm']), (100, 'Drawer 1', '10000')
        )
        self.assertEqual(resistor['custom_fields'], [{'name': 'Maker', 'value': 'A'}])
        self.assertTrue(self.part('U1')['has_datasheet'])
        companions = self.rows('SELECT part_id, purpose FROM part_companions')
        self.assertEqual(companions, [{'part_id': 'R1', 'purpose': 'Pull-up'}])
        history = self.rows("SELECT reason, note FROM stock_changes WHERE component_id = 'R1' ORDER BY id")
        self.assertEqual([row['reason'] for row in history], ['earlier', 'added'])
        self.assertEqual(history[-1]['note'], 'From parts.json')
        self.assertEqual([backup['reason'] for backup in self.get('settings/backups')['backups']], ['before-import'])

    def test_only_the_chosen_parts_and_no_files_unless_asked(self):
        data = json.loads(self.export(ids=['U1']))
        self.assertEqual([part['components'][0]['id'] for part in data['parts']], ['U1'])
        self.assertEqual(data['parts'][0].get('component_datasheet'), None)
        found = json.loads(self.export(filters={'component_type': 'Resistors'}))
        self.assertEqual([part['components'][0]['id'] for part in found['parts']], ['R1'])
        self.assertIn('Choose the parts', self.refused('POST', 'exchange/export', {'ids': []}))

    def test_a_part_that_is_the_same_adds_its_stock(self):
        content = self.export()
        reviewed = self.send('review', content)
        self.assertEqual(reviewed['counts'], {'new': 0, 'same': 2, 'conflict': 0})
        self.send('import', content, choices={'U1': {'action': 'skip'}})
        self.assertEqual((self.part('R1')['quantity'], self.part('U1')['quantity']), (200, 3))
        change = self.get('part', id='R1')['changes'][0]
        self.assertEqual((change['reason'], change['delta'], change['can_undo']), ('import', 100, True))
        self.post('part/stock/undo', {'change': change['id']}, id='R1')
        self.assertEqual(self.part('R1')['quantity'], 100)

    def test_a_conflict_is_shown_and_must_be_decided(self):
        content = self.export()
        self.call('PUT', 'part', data={**RESISTOR, 'id': 'R1', 'description': 'Mine', 'quantity': '5'}, id='R1')
        reviewed = self.send('review', content)
        conflict = next(part for part in reviewed['parts'] if part['id'] == 'R1')
        self.assertEqual(conflict['status'], 'conflict')
        fields = {row['field']: (row['mine'], row['theirs']) for row in conflict['differences']}
        self.assertEqual(fields['Description'], ('Mine', 'Part R1'))
        self.assertIn('Storage location', fields)
        self.assertIn('differs from yours', self.send('import', content, 400, choices={})['error'])
        # Nothing was added while the choice was missing.
        self.assertEqual(self.part('R1')['quantity'], 5)
        self.send('import', content, choices={'R1': {'action': 'keep', 'stock': 'keep'}})
        self.assertEqual((self.part('R1')['description'], self.part('R1')['quantity']), ('Mine', 5))
        self.send('import', content, choices={'R1': {'action': 'replace', 'stock': 'replace'}})
        replaced = self.part('R1')
        self.assertEqual(
            (replaced['description'], replaced['quantity'], replaced['location']), ('Part R1', 100, 'Drawer 1')
        )
        self.assertEqual(replaced['custom_fields'], [{'name': 'Maker', 'value': 'A'}])

    def test_a_part_can_come_in_under_a_new_id(self):
        content = self.export(ids=['U1'], files=True)
        self.call(
            'PUT',
            'part',
            data={'id': 'U1', 'component_type': 'Others', 'description': 'Other', 'quantity': '1'},
            id='U1',
        )
        self.send('import', content, choices={'U1': {'action': 'copy'}})
        copy = self.part('U1 (2)')
        self.assertEqual((copy['description'], copy['quantity'], copy['has_datasheet']), ('IC MCU', 3, True))
        self.assertEqual(self.part('U1')['description'], 'Other')

    def test_keeping_mine_adds_what_only_the_file_has(self):
        content = self.export(ids=['U1'], files=True)
        self.delete('part/datasheet', id='U1')
        self.assertFalse(self.part('U1')['has_datasheet'])
        self.send('import', content, choices={'U1': {'action': 'keep', 'stock': 'keep'}})
        self.assertTrue(self.part('U1')['has_datasheet'])

    def test_a_companion_of_a_part_that_is_not_there_is_kept_without_it(self):
        content = self.export(ids=['U1'])
        self.fresh()
        self.send('import', content, choices={})
        self.assertEqual(self.rows('SELECT part_id, value FROM part_companions'), [{'part_id': None, 'value': '10000'}])

    def test_wrong_files_change_nothing(self):
        for content, message in (
            (b'not json', 'not a file of parts'),
            (json.dumps({'format': 'other'}).encode(), 'not a file of parts'),
            (json.dumps({'format': 'component-inventory-parts', 'version': 99, 'parts': []}).encode(), 'newer version'),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.send('review', content, 400)['error'])
        data = json.loads(self.export())
        for change, message in (
            (lambda part: part['components'][0].update(quantity=-1), 'whole number'),
            (lambda part: part['components'][0].update(component_type='Tubes'), 'type the app does not know'),
            (lambda part: part['components'][0].update(resistance_ohm='lots'), 'not a number'),
            (lambda part: part['components'][0].update(id=''), 'no usable ID'),
        ):
            broken = json.loads(json.dumps(data))
            change(broken['parts'][0])
            with self.subTest(message=message):
                self.assertIn(message, self.send('import', json.dumps(broken).encode(), 400, choices={})['error'])
        twice = {**data, 'parts': [data['parts'][0], data['parts'][0]]}
        self.assertIn('twice in the file', self.send('review', json.dumps(twice).encode(), 400)['error'])
        self.assertIn('Choose a file', self.call('POST', 'exchange/review', 400, files={})['error'])
        self.assertEqual(self.part('R1')['quantity'], 100)
        self.assertEqual(backups.BEFORE_IMPORT, 'before-import')
