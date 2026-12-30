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

    def changed(self, edit, ids=None):
        """A file of parts as another inventory saved it, after a change."""
        data = json.loads(self.export(**({'ids': ids} if ids else {})))
        edit(data)
        return json.dumps(data).encode()

    def test_values_from_a_file_are_read_as_a_form_reads_them(self):
        def edit(data):
            component = data['parts'][0]['components'][0]
            component.update(resistance_ohm='1e3')
            data['parts'][0]['part_values'] = [{'name': 'source_v', 'value': 'not a number', 'changed_at': 'x'}]

        content = self.changed(edit, ['R1'])
        self.fresh()
        self.send('import', content, choices={})
        self.assertEqual(self.part('R1')['resistance_ohm'], '1000')
        self.assertEqual(self.rows('SELECT * FROM part_values'), [])
        # A value too large to show breaks nothing.
        huge = self.changed(lambda data: data['parts'][0]['components'][0].update(resistance_ohm='1e999999999'), ['R1'])
        self.assertIn('not a number', self.send('review', huge, 400)['error'])
        self.assertEqual(self.get('parts')['total'], 1)

    def test_broken_rows_are_left_out_and_a_damaged_file_changes_nothing(self):
        def edit(data):
            part = data['parts'][0]
            part['part_companions'].append({'type': 'Resistors', 'purpose': 'x', 'quantity': 1, 'formula': '1 +'})
            part['stock_changes'] = [{'changed_at': 'x', 'delta': 'abc', 'quantity': 1, 'reason': 'step'}]
            part['part_files'] = [{'filename': '../../x.svg', 'content': {'base64': 'PHN2Zz4='}}]
            part['component_cad'] = [{'source': 'Nowhere', 'kind': 'symbol', 'filename': 'a', 'content': 'b'}]

        content = self.changed(edit, ['U1'])
        self.fresh()
        self.send('import', content, choices={})
        self.assertEqual(len(self.rows('SELECT * FROM part_companions')), 1)
        self.assertEqual(self.rows("SELECT reason FROM stock_changes WHERE reason = 'earlier'"), [])
        self.assertEqual(self.rows('SELECT filename FROM part_files'), [{'filename': 'x.svg'}])
        self.assertEqual(self.rows('SELECT * FROM component_cad'), [])

    def test_copies_get_ids_that_are_free_in_the_file_too(self):
        def edit(data):
            second = json.loads(json.dumps(data['parts'][0]))
            second['components'][0]['id'] = 'U1 (2)'
            data['parts'].append(second)

        content = self.changed(edit, ['U1'])
        self.call(
            'PUT',
            'part',
            data={'id': 'U1', 'component_type': 'Others', 'description': 'Other', 'quantity': '1'},
            id='U1',
        )
        self.send('import', content, choices={'U1': {'action': 'copy'}})
        self.assertEqual(self.part('U1 (3)')['description'], 'IC MCU')
        self.assertEqual(self.part('U1 (2)')['description'], 'IC MCU')

    def test_a_failed_import_keeps_no_backup(self):
        content = self.changed(lambda data: data['parts'][0]['components'][0].update(description='Changed'), ['R1'])
        self.send('import', content, 400, choices={})
        with self.app.app_context():
            self.assertEqual([row for row in backups.list_backups() if row['reason'] == 'before-import'], [])

    def test_taking_the_part_of_the_file_keeps_what_projects_decided(self):
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'U1', 'quantity': 1}]})
        line = self.get(f'projects/{project}')['lines'][0]['id']
        key = str(self.rows('SELECT id FROM part_companions')[0]['id'])
        self.call(
            'PUT', f'projects/{project}/companions/skipped', data={'line_id': line, 'key': key, 'is_skipped': True}
        )
        content = self.changed(lambda data: data['parts'][0]['components'][0].update(description='New'), ['U1'])
        self.send('import', content, choices={'U1': {'action': 'replace', 'stock': 'keep'}})
        new = str(self.rows('SELECT id FROM part_companions')[0]['id'])
        self.assertNotEqual(new, key)
        self.assertEqual(self.rows('SELECT companion_key FROM skipped_companions'), [{'companion_key': new}])

    def test_a_file_that_fails_on_the_way_keeps_no_backup(self):
        def edit(data):
            component = data['parts'][0]['components'][0]
            component.update(id='R9', description=None)

        self.send('import', self.changed(edit, ['R1']), 400, choices={})
        with self.app.app_context():
            self.assertEqual([row for row in backups.list_backups() if row['reason'] == 'before-import'], [])
        self.assertEqual(self.get('parts')['total'], 2)

    def test_equal_companions_keep_their_own_decisions(self):
        for quantity, condition in ((1, 'inputs.VDD.voltage > 12'), (2, '')):
            self.post(
                'part/companions',
                {
                    'type': 'Capacitors',
                    'purpose': 'Decoupling',
                    'value': '100n',
                    'quantity': quantity,
                    'condition': condition,
                },
                id='U1',
            )
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'U1', 'quantity': 1}]})
        line = self.get(f'projects/{project}')['lines'][0]['id']
        two = self.rows('SELECT id FROM part_companions WHERE quantity = 2')[0]['id']
        self.call(
            'PUT', f'projects/{project}/companions/skipped', data={'line_id': line, 'key': str(two), 'is_skipped': True}
        )

        def edit(data):
            part = data['parts'][0]
            part['components'][0]['description'] = 'New'
            part['part_companions'].reverse()

        self.send('import', self.changed(edit, ['U1']), choices={'U1': {'action': 'replace', 'stock': 'keep'}})
        two = self.rows('SELECT id FROM part_companions WHERE quantity = 2')[0]['id']
        self.assertEqual(self.rows('SELECT companion_key FROM skipped_companions'), [{'companion_key': str(two)}])

    def test_an_old_broken_row_does_not_stop_an_import(self):
        content = self.export(ids=['R1'])
        with self.app.app_context():
            from component_inventory.database import get_db

            db = get_db()
            db.execute('PRAGMA foreign_keys = OFF')
            db.execute("INSERT INTO part_tags (component_id, tag) VALUES ('GHOST', 'x')")
            db.commit()
            db.execute('PRAGMA foreign_keys = ON')
        self.send('import', content, choices={'R1': {'action': 'keep', 'stock': 'keep'}})

    def test_a_companion_whose_part_is_missing_keeps_its_decision(self):
        content = self.export(ids=['U1'])
        self.fresh()
        self.send('import', content, choices={})
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'U1', 'quantity': 1}]})
        line = self.get(f'projects/{project}')['lines'][0]['id']
        old = str(self.rows('SELECT id FROM part_companions')[0]['id'])
        self.call(
            'PUT', f'projects/{project}/companions/skipped', data={'line_id': line, 'key': old, 'is_skipped': True}
        )
        changed = json.loads(content)
        changed['parts'][0]['components'][0]['description'] = 'New'
        self.send('import', json.dumps(changed).encode(), choices={'U1': {'action': 'replace', 'stock': 'keep'}})
        new = str(self.rows('SELECT id FROM part_companions')[0]['id'])
        self.assertEqual(self.rows('SELECT companion_key FROM skipped_companions'), [{'companion_key': new}])

    def test_a_number_too_large_to_work_with_is_left_out(self):
        def edit(data):
            data['parts'][0]['part_companions'][0]['value'] = '9e1000000'

        content = self.changed(edit, ['U1'])
        self.fresh()
        self.send('import', content, choices={})
        self.assertEqual(self.rows('SELECT * FROM part_companions'), [])

    def test_companions_alike_but_for_their_part_keep_their_own_decisions(self):
        self.add_part('R2', **RESISTOR)
        self.post(
            'part/companions', {'type': 'Resistors', 'purpose': 'Pull-up', 'value': '10k', 'part_id': 'R2'}, id='U1'
        )
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'U1', 'quantity': 1}]})
        line = self.get(f'projects/{project}')['lines'][0]['id']
        first = self.rows("SELECT id FROM part_companions WHERE part_id = 'R1'")[0]['id']
        self.call(
            'PUT',
            f'projects/{project}/companions/skipped',
            data={'line_id': line, 'key': str(first), 'is_skipped': True},
        )

        def edit(data):
            part = data['parts'][0]
            part['components'][0]['description'] = 'New'
            part['part_companions'].reverse()

        self.send('import', self.changed(edit, ['U1']), choices={'U1': {'action': 'replace', 'stock': 'keep'}})
        first = self.rows("SELECT id FROM part_companions WHERE part_id = 'R1'")[0]['id']
        self.assertEqual(self.rows('SELECT companion_key FROM skipped_companions'), [{'companion_key': str(first)}])
