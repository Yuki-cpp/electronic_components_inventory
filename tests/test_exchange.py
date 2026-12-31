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

    def regulator(self, name, volts):
        """Add a source with datasheet values, which make a rail in the projects that use it."""
        self.add_part(name, description='CONN RCPT USB2.0 TYPE-C 24POS', category='Connectors - USB')
        self.call('PUT', 'part/values', data={'kind': 'source', 'values': {'source_v': volts}}, id=name)

    def rail_names(self, project):
        return [rail['name'] for rail in self.get(f'projects/{project}/power')['rails']]

    def test_the_rails_of_projects_follow_the_values_of_a_file(self):
        self.regulator('USB', '5')
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'USB', 'quantity': 1}]})
        self.assertEqual(self.rail_names(project), ['5 V'])

        def edit(data):
            for row in data['parts'][0]['part_values']:
                if row['name'] == 'source_v':
                    row['value'] = '9'

        content = self.changed(edit, ['USB'])
        self.send('import', content, choices={'USB': {'action': 'replace', 'stock': 'keep'}})
        self.assertEqual(self.rail_names(project), ['9 V'])

    def test_a_part_that_a_project_waits_for_makes_its_rail_when_it_is_added(self):
        self.regulator('USB', '5')
        content = self.export(ids=['USB'])
        self.fresh()
        project = self.post('projects', {'name': 'Board'})['id']
        self.post(f'projects/{project}/parts', {'parts': [{'part_number': 'USB', 'quantity': 1}]})
        self.assertEqual(self.rail_names(project), [])
        self.send('import', content, choices={})
        self.assertEqual(self.rail_names(project), ['5 V'])

    def test_a_large_file_can_have_a_choice_for_each_part(self):
        data = json.loads(self.export(ids=['R1']))
        [part] = data['parts']
        ids = [f'PART-WITH-A-LONG-NUMBER-{number:05d}' for number in range(6000)]
        # A choice for parts that are not in the file changes nothing, so that the test stays quick.
        choices = {name: {'action': 'add', 'stock': 'add'} for name in ids}
        self.assertGreater(len(json.dumps(choices)), 400_000)
        choices |= {f'{name}-B': {'action': 'add', 'stock': 'add'} for name in ids}
        part['components'][0]['id'] = 'NEW'
        self.assertEqual(self.send('import', json.dumps(data).encode(), choices=choices)['added'], 1)

    def test_damaged_files_are_refused_with_a_message(self):
        def set_id(data):
            data['parts'][0]['components'][0]['id'] = 'X\ud800'

        def set_description(data):
            data['parts'][0]['components'][0]['description'] = '\ud800'

        def set_field(data):
            data['parts'][0]['component_fields'] = [{'name': 'Maker', 'value': '\ud800'}]

        for edit in (set_id, set_description, set_field):
            with self.subTest(edit.__name__):
                content = self.changed(edit, ['R1'])
                self.assertIn('error', self.send('review', content, 400))
                self.assertIn('error', self.send('import', content, 400, choices={}))
        self.assertIn('not a file of parts', self.send('review', b'[' * 200_000, 400)['error'])

    def test_files_and_fields_that_the_app_could_not_read_are_left_out(self):
        def edit(data):
            [part] = data['parts']
            part['components'][0]['id'] = 'NEW'
            part['component_fields'] = [{'name': 1, 'value': 2}, {'name': 'Maker', 'value': 'B'}]
            part['component_datasheet'] = [{'content': 'text'}]
            part['cad_sources'] = [{'source': 'Mine', 'is_used': 1}]
            model = {'source': 'Mine', 'kind': 'model', 'filename': 'a.step', 'content': {'base64': 'YQ=='}}
            part['component_cad'] = [model, {**model, 'kind': 'symbol', 'content': 'text'}]
            part['component_placement'] = [{'source': 'Mine', 'placement': '{{'}]

        self.send('import', self.changed(edit, ['R1']), choices={})
        part = self.part('NEW')
        self.assertFalse(part['has_datasheet'])
        self.assertEqual(part['custom_fields'], [{'name': 'Maker', 'value': 'B'}])
        self.assertEqual(self.rows('SELECT kind FROM component_cad'), [{'kind': 'model'}])
        self.assertEqual(self.rows('SELECT * FROM component_placement'), [])

    def test_keeping_a_part_never_gives_it_more_tags_than_it_can_have(self):
        self.call('PUT', 'part/marks', data={'tags': [f'mine {number}' for number in range(18)]}, id='R1')

        def edit(data):
            data['parts'][0]['part_tags'] = [{'tag': 'MINE 1'}, *({'tag': f'new {number}'} for number in range(9))]

        self.send('import', self.changed(edit, ['R1']), choices={'R1': {'action': 'keep', 'stock': 'keep'}})
        tags = self.part('R1')['tags']
        self.assertEqual((len(tags), 'new 1' in tags, 'MINE 1' in tags), (20, True, False))
        self.call('PUT', 'part/marks', data={'tags': tags}, id='R1')

    def test_a_mark_that_differs_is_shown_as_yes_or_no(self):
        def edit(data):
            data['parts'][0]['components'][0]['is_favorite'] = 1

        [part] = self.send('review', self.changed(edit, ['R1']))['parts']
        self.assertEqual(part['differences'], [{'field': 'Favorite', 'mine': 'No', 'theirs': 'Yes'}])
