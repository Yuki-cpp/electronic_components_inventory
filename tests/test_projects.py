"""Projects: their parts, what is missing, building them and undoing that."""

import io
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory import projects
from component_inventory.app import HEADER

PNG = b'\x89PNG\r\n\x1a\nmade up'


class ProjectTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.post('projects', {'name': 'Lamp', 'description': 'For the desk'})['id']

    def show(self, units=1, project=None):
        return self.get(f'projects/{project or self.project}', units=units)

    def lines(self, units=1):
        return {line['part_number']: line for line in self.show(units)['lines']}

    def add(self, *parts, status=None):
        return self.post(f'projects/{self.project}/parts', {'parts': list(parts)}, status)

    def own(self, part_id, quantity=1, **fields):
        return {'component_id': part_id, 'quantity': quantity, **fields}

    def build(self, taken, units=1, status=None, **data):
        parts = [self.own(part_id, quantity) for part_id, quantity in taken.items()]
        return self.post(f'projects/{self.project}/builds', {'units': units, 'parts': parts, **data}, status)

    def undo(self, build, status=None):
        return self.post(f'projects/{self.project}/builds/{build}/undo', {}, status)

    def summary(self, project=None):
        return next(row for row in self.get('projects')['projects'] if row['id'] == (project or self.project))


class DetailsTests(ProjectTestCase):
    def test_details_are_saved_and_what_is_left_out_stays(self):
        path = f'projects/{self.project}'
        links = [{'title': 'Circuit', 'url': 'https://example.com/lamp'}, {'title': '', 'url': ''}]
        self.call('PUT', path, data={'status': 'building', 'notes': 'Use a\nfuse.', 'links': links})
        shown = self.show()['project']
        self.assertEqual((shown['name'], shown['description']), ('Lamp', 'For the desk'))
        self.assertEqual((shown['status'], shown['notes'], shown['links']), ('building', 'Use a\nfuse.', links[:1]))
        self.call('PUT', path, data={'name': 'Light'})
        self.assertEqual(self.show()['project']['links'], links[:1])
        for data, message in (
            ({'name': ' '}, 'Enter a name'),
            ({'name': 'x' * 81}, 'more than 80'),
            ({'status': 'lost'}, 'Choose a status'),
            ({'links': [{'title': 'Bad', 'url': 'javascript:alert(1)'}]}, 'http://'),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.refused('PUT', path, data))
        self.assertEqual(self.show()['project']['name'], 'Light')
        self.refused('GET', 'projects/99', status=404)

    def test_the_last_changed_project_comes_first_and_the_menu_counts_them(self):
        other = self.post('projects', {'name': 'Radio'})['id']
        self.assertEqual([row['id'] for row in self.get('projects')['projects']], [other, self.project])
        self.assertEqual(self.overview()['counts']['projects'], 2)
        self.assertIsNone(self.summary()['buildable'])

    def test_deleted_projects_come_back_and_only_the_last_ones_are_kept(self):
        self.add_part('A')
        self.add(self.own('A'))
        self.delete(f'projects/{self.project}')
        self.assertEqual(self.get('projects')['projects'], [])
        self.assertEqual([row['name'] for row in self.get('projects')['deleted']], ['Lamp'])
        self.assertEqual(self.get('part', id='A')['projects'], [])
        self.refused('GET', f'projects/{self.project}', status=404)
        self.post(f'projects/{self.project}/restore')
        self.assertEqual(list(self.lines()), ['A'])
        self.refused('POST', f'projects/{self.project}/restore', status=409)
        self.delete(f'projects/{self.project}')
        for number in range(projects.MAX_DELETED):
            self.delete(f'projects/{self.post("projects", {"name": f"P{number}"})["id"]}')
        self.refused('POST', f'projects/{self.project}/restore', status=409)
        self.assertEqual(self.rows('SELECT * FROM project_parts'), [])

    def test_reset_removes_projects(self):
        self.post('settings/reset', {'confirm': 'RESET'})
        self.assertEqual(self.get('projects')['projects'], [])

    def test_an_older_inventory_gets_projects(self):
        self.database = self.folder / 'version_1.sqlite3'
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript((Path(__file__).parent / 'version_1.sql').read_text(encoding='utf-8'))
        self.restart()
        self.project = self.post('projects', {'name': 'Lamp'})['id']
        self.add(self.own('MCU', 2), {'part_number': 'gone', 'quantity': 1})
        self.assertEqual(self.summary()['buildable'], 0)
        # A part deleted by an older version finds its project when it is restored.
        self.post('deleted/restore', {'ids': ['1']})
        self.assertEqual(self.summary()['buildable'], 2)


class FileTests(ProjectTestCase):
    def send(self, name, content, status=201):
        return self.call(
            'POST', f'projects/{self.project}/files', status, files={'files': [(io.BytesIO(content), name)]}
        )

    def fetch(self, file_id):
        response = self.client.get(f'/api/projects/{self.project}/files/{file_id}')
        self.addCleanup(response.close)
        return response

    def test_photos_and_files(self):
        self.send('notes.html', b'<script>alert(1)</script>')
        self.send('lamp.txt', PNG)
        self.send('circuit.pdf', b'%PDF-1.4 made up')
        page, photo, pdf = self.show()['files']
        self.assertEqual([file['is_photo'] for file in (page, photo, pdf)], [False, True, False])
        self.assertEqual(self.summary()['cover'], photo['id'])
        self.assertEqual((self.fetch(photo['id']).mimetype, self.fetch(photo['id']).data), ('image/png', PNG))
        self.assertEqual(self.fetch(pdf['id']).mimetype, 'application/pdf')
        # A web page could act as the app, so it is only ever downloaded.
        reply = self.fetch(page['id'])
        self.assertEqual(reply.mimetype, 'application/octet-stream')
        self.assertTrue(reply.headers['Content-Disposition'].startswith('attachment'))
        self.delete(f'projects/{self.project}/files/{photo["id"]}')
        self.assertIsNone(self.summary()['cover'])
        self.delete(f'projects/{self.project}/files/{photo["id"]}', 404)
        self.send('empty.txt', b'', 400)

    def test_files_belong_to_one_project(self):
        self.send('lamp.png', PNG)
        other = self.post('projects', {'name': 'Radio'})['id']
        file_id = self.show()['files'][0]['id']
        self.refused('GET', f'projects/{other}/files/{file_id}', status=404)
        self.delete(f'projects/{other}/files/{file_id}', 404)
        self.assertEqual(self.app.test_client().get(f'/api/projects/{self.project}/files/{file_id}').status_code, 401)
        response = self.client.post(f'/api/projects/{self.project}/files', data={}, headers={HEADER: '1'})
        self.assertEqual(response.status_code, 400)


class PartTests(ProjectTestCase):
    def test_what_is_missing_depends_on_the_units(self):
        self.add_part('A', quantity=10)
        self.add(self.own('A', 4, note='R1-R4'), {'part_number': 'NEW', 'description': 'Not owned', 'quantity': 1})
        for units, needed, missing in ((1, 4, 0), (3, 12, 2)):
            line = self.lines(units)['A']
            self.assertEqual((line['needed'], line['missing'], line['note']), (needed, missing, 'R1-R4'))
        new = self.lines(3)['NEW']
        self.assertEqual((new['component'], new['description'], new['missing']), (None, 'Not owned', 3))
        self.assertEqual(self.summary()['buildable'], 0)
        self.delete(f'projects/{self.project}/parts/{new["id"]}')
        self.assertEqual(self.summary()['buildable'], 2)
        for units in ('0', 'x', '10001'):
            self.refused('GET', f'projects/{self.project}', units=units)
        self.assertEqual(self.get('part', id='A')['projects'][0]['quantity'], 4)

    def test_adding_a_part_again_raises_its_quantity(self):
        self.add_part('A', custom_fields=[{'name': 'Manufacturer Part Number', 'value': 'MAKER-1'}])
        self.add(self.own('A', 2, note='R1'), {'part_number': 'new', 'quantity': 1})
        self.add({'part_number': 'maker-1', 'quantity': 3, 'note': 'R2'}, {'part_number': 'NEW', 'quantity': 1})
        shown = [(line['part_number'], line['quantity'], line['note']) for line in self.show()['lines']]
        self.assertEqual(shown, [('A', 5, 'R1, R2'), ('new', 2, '')])

    def test_wrong_parts_add_nothing(self):
        self.add_part('A')
        for bad in (self.own('GONE'), self.own('A', 0), {'quantity': 1}, self.own('A', note='x' * 201)):
            self.add(self.own('A'), bad, status={400, 404})
        self.add(status=400)
        self.assertEqual(self.show()['lines'], [])

    def test_a_line_is_changed(self):
        self.add_part('A')
        self.add_part('B')
        self.add(self.own('A'))
        path = f'projects/{self.project}/parts/{self.lines()["A"]["id"]}'
        self.call('PATCH', path, data={'quantity': 7, 'note': 'Spare'})
        self.call('PATCH', path, data={'component_id': 'B'})
        line = self.lines()['B']
        self.assertEqual((line['quantity'], line['note']), (7, 'Spare'))
        self.refused('PATCH', path, {'component_id': 'GONE'}, 404)
        self.refused('PATCH', path, {})
        other = self.post('projects', {'name': 'Radio'})['id']
        self.refused('PATCH', path.replace(f'projects/{self.project}', f'projects/{other}'), {'quantity': 1}, 404)

    def test_parts_stay_listed_when_they_are_renamed_deleted_or_bought(self):
        self.add_part('A', quantity=5)
        self.add(self.own('A'), {'part_number': 'maker-2', 'quantity': 1})
        self.call('PUT', 'part', data={**self.get('part', id='A')['form'], 'id': 'B'}, id='A')
        self.assertEqual(self.lines()['B']['missing'], 0)
        deleted = self.delete('part', id='B')['deleted']
        line = self.lines()['B']
        self.assertEqual((line['component'], line['description'], line['missing']), (None, 'Part A', 1))
        self.post('deleted/restore', {'ids': deleted})
        self.assertEqual(self.lines()['B']['component']['quantity'], 5)
        self.add_part('C', custom_fields=[{'name': 'MPN', 'value': 'MAKER-2'}])
        self.assertEqual(self.lines()['C']['missing'], 0)

    def test_substitutes_have_enough_for_the_whole_line(self):
        self.add_part('WANTED', quantity=1, **RESISTOR)
        self.add_part('FEW', quantity=5, **RESISTOR)
        self.add_part('BUSY', quantity=12, **RESISTOR)
        self.add_part('OTHER', quantity=99, **CAPACITOR)
        self.add(self.own('WANTED', 5), self.own('BUSY', 2))

        def offered(units):
            return [part['id'] for part in self.lines(units)['WANTED']['substitutes']]

        self.assertEqual(offered(1), ['BUSY', 'FEW'])
        # Twelve are not enough for ten here and four elsewhere in the project.
        self.assertEqual(offered(2), [])
        self.assertEqual(self.lines(1)['BUSY']['substitutes'], [])

    def test_missing_parts_go_on_the_refill_list(self):
        self.add_part('A', quantity=1)
        self.add_part('B', quantity=100)
        self.add(self.own('A', 5), self.own('B', 1), {'part_number': 'NEW', 'quantity': 2})
        for _press in range(2):
            self.assertEqual(self.post(f'projects/{self.project}/refill', {'units': 3})['count'], 2)
        listed = {item['part_number']: item['quantity'] for item in self.get('refill')['items']}
        self.assertEqual(listed, {'A': 14, 'NEW': 6})
        # Fewer units do not lower what is on the list.
        self.post(f'projects/{self.project}/refill', {'units': 1})
        self.assertEqual(self.get('refill')['items'][0]['quantity'], 14)

    def test_parts_on_order_are_not_bought_twice(self):
        self.add_part('A', quantity=1)
        self.add(self.own('A', 5))
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("INSERT INTO order_marks VALUES ('A', 4, 'digikey', '2026-12-29T10:00:00Z')")
            db.commit()
        self.assertEqual(self.post(f'projects/{self.project}/refill', {'units': 1})['count'], 0)
        self.post(f'projects/{self.project}/refill', {'units': 2})
        self.assertEqual(self.get('refill')['items'][0]['quantity'], 5)


class BuildTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('A', quantity=10)
        self.add_part('B', quantity=5)
        self.add(self.own('A', 2), self.own('B', 1))

    def stock(self):
        return self.part('A')['quantity'], self.part('B')['quantity']

    def test_a_build_takes_the_parts_and_is_undone_once(self):
        build = self.build({'A': 5, 'B': 2}, units=2, note='One spare')['id']
        self.assertEqual(self.stock(), (5, 3))
        self.assertEqual((self.summary()['built'], self.summary()['buildable']), (2, 2))
        (shown,) = self.show()['builds']
        self.assertEqual((shown['units'], shown['note'], shown['is_undone']), (2, 'One spare', False))
        self.assertEqual(shown['parts'], [{'part_number': 'A', 'quantity': 5}, {'part_number': 'B', 'quantity': 2}])
        change = self.get('part', id='A')['changes'][0]
        self.assertEqual((change['reason'], change['note'], change['delta']), ('build', 'Lamp, 2 units', -5))
        # Undoing it for one part only would count the pieces twice later.
        self.assertFalse(change['can_undo'])
        self.post('part/stock/undo', {'change': change['id']}, 409, id='A')
        self.undo(build)
        self.assertEqual((self.stock(), self.summary()['built']), ((10, 5), 0))
        self.assertTrue(self.get('part', id='A')['changes'][1]['is_undone'])
        self.undo(build, 409)
        self.assertEqual(self.stock(), (10, 5))

    def test_a_build_that_is_not_possible_takes_nothing(self):
        self.assertIn('B in stock', self.build({'A': 1, 'B': 6}, status=409)['error'])
        self.build({'A': 0}, status=400)
        self.build({'A': -1}, status=400)
        self.build({'A': 1}, units=0, status=400)
        self.add_part('ELSE')
        self.build({'ELSE': 1}, status=409)
        self.assertEqual((self.stock(), self.show()['builds']), ((10, 5), []))

    def test_undo_without_a_part_that_was_deleted(self):
        first, second = (self.build({'A': 1, 'B': 1})['id'] for _ in range(2))
        deleted = self.delete('part', id='B')['deleted']
        reply = self.undo(first)
        self.assertTrue(reply['is_problem'])
        self.assertIn('not put back: B', reply['message'])
        self.assertEqual(self.part('A')['quantity'], 9)
        self.post('deleted/restore', {'ids': deleted})
        self.assertFalse(self.undo(second)['is_problem'])
        self.assertEqual(self.stock(), (10, 4))


class ListTests(ProjectTestCase):
    def read(self, text):
        return [(row['part_number'], row['quantity']) for row in projects.read_list(text)]

    def test_typed_lists(self):
        for line, expected in (
            ('4 SS14', ('SS14', 4)),
            ('4x SS14', ('SS14', 4)),
            ('4 x SS14', ('SS14', 4)),
            ('10 pcs SS14', ('SS14', 10)),
            ('SS14 x4', ('SS14', 4)),
            ('SS14 4', ('SS14', 4)),
            ('SS14', ('SS14', 1)),
            ('1N4007', ('1N4007', 1)),
            ('100 nF 0402', ('100 nF 0402', 1)),
            ('2 100 nF 0402', ('100 nF 0402', 2)),
            ('10k 0603', ('10k 0603', 1)),
            ('LED 1206', ('LED 1206', 1)),
        ):
            with self.subTest(line=line):
                self.assertEqual(self.read(f'\n{line}\n'), [expected])

    def test_spreadsheets(self):
        table = 'Reference\tQty\tValue\tManufacturer Part Number\nR1, R2\t2\t10k\tRC0603\nU1\t\tMCU\t\n\t3\t\t\n'
        self.assertEqual(self.read(table), [('RC0603', 2), ('MCU', 1)])
        first = projects.read_list(table)[0]
        self.assertEqual((first['note'], first['description']), ('R1, R2', '10k'))
        self.assertEqual(self.read('SS14,4\n"A, B",2\n'), [('SS14', 4), ('A, B', 2)])
        self.assertEqual(self.read('4;SS14;Diode\n61300211121;2'), [('SS14', 4), ('61300211121', 2)])
        self.assertEqual(self.read('2x SS14, Schottky'), [('SS14', 2)])

    def test_the_parts_of_a_list_are_looked_up(self):
        self.add_part('R1', quantity=5, **RESISTOR)
        self.add_part('R2', quantity=50, **RESISTOR)
        self.add_part('SS14')
        rows = self.post('projects/read-list', {'text': '2 ss14\n4 10k 0603\nNOTHING'})['parts']
        found = [([part['id'] for part in row['matches']], row['is_exact']) for row in rows]
        self.assertEqual(found, [(['SS14'], True), (['R2', 'R1'], False), ([], False)])
        self.refused('POST', 'projects/read-list', {'text': ' \n'})
        self.refused('POST', 'projects/read-list', {'text': 'A\n' * 501})


if __name__ == '__main__':
    unittest.main()
