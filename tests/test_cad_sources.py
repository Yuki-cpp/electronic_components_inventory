"""KiCad files from several sources, and fetching them from websites."""

import io
import json
import re
import sqlite3
import time
import unittest
import zipfile
from contextlib import closing
from email.message import Message
from unittest.mock import patch
from urllib.error import HTTPError

from fake_cad_sites import HOSTS, MODEL_ID, FakeCadSites, easyeda_component
from helpers import AppTestCase
from test_kicad import STEP, footprint, library, make_zip, symbol

from component_inventory import easyeda_convert, kicad, web
from component_inventory.app import HEADER

PART = 'CHIP-8'
MOVED = {'offset': [1.0, 2.0, 3.0], 'scale': [1.0, 1.0, 1.0], 'rotate': [0.0, 0.0, 90.0]}


class SourceTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part(PART)

    def upload(self, *files, status=None, **fields):
        data = {'files': [(io.BytesIO(content), name) for name, content in files], **fields}
        return self.call('POST', 'part/files', status, files=data, id=PART)

    def use(self, source, status=None):
        return self.call('PUT', 'part/source', status, {'source': source}, id=PART)

    def sources(self):
        """Return {name: kinds of files}, and the name of the one in use."""
        sources = self.part(PART)['cad_sources']
        used = [source['name'] for source in sources if source['is_used']]
        self.assertEqual(len(used), 1 if sources else 0)
        return {source['name']: set(source['files']) for source in sources}, *used

    def exported(self):
        self.post('library/items', {'id': PART})
        reply = self.client.post('/api/library/export', json={'name': 'L'}, headers={HEADER: '1'})
        self.assertEqual(reply.status_code, 200)
        archive = zipfile.ZipFile(io.BytesIO(reply.data))
        return {name: archive.read(name).decode() for name in archive.namelist()}


class SourceTests(SourceTestCase):
    def test_files_of_two_sources_are_never_mixed(self):
        self.upload(('a.kicad_sym', library(symbol('A'))), ('a.kicad_mod', footprint('A')), source='Site A')
        self.upload(('b.kicad_mod', footprint('B')), ('b.step', STEP), source='Site B')
        self.assertEqual(
            self.sources(), ({'Site A': {'symbol', 'footprint'}, 'Site B': {'footprint', 'model'}}, 'Site B')
        )
        self.assertEqual(self.part(PART)['cad'], {'footprint': 'b.kicad_mod', 'model': 'b.step'})
        # The symbol of the other source is left out, not borrowed.
        self.assertEqual(set(self.exported()), {'L.pretty/B.kicad_mod'})
        self.assertEqual(self.use('site a')['files']['cad'], {'symbol': 'a.kicad_sym', 'footprint': 'a.kicad_mod'})
        self.assertEqual(set(self.exported()), {'L.kicad_sym', 'L.pretty/A.kicad_mod'})
        self.use('Nowhere', 404)
        self.assertEqual(self.sources()[1], 'Site A')

    def test_a_drawing_can_be_asked_of_a_source_that_is_not_in_use(self):
        self.upload(('a.kicad_sym', library(symbol('A'))), source='Site A')
        self.upload(('b.kicad_mod', footprint('B')), source='Site B')
        self.get('part/drawing', id=PART, kind='symbol', source='Site A')
        self.get('part/drawing', 404, id=PART, kind='symbol')

    def test_each_source_keeps_its_own_placement(self):
        for name in 'AB':
            files = ((f'{name}.kicad_mod', footprint(name)), (f'{name}.step', STEP))
            self.upload(*files, source=name)
        self.call('PUT', 'part/placement', data=MOVED, id=PART)
        self.use('A')
        self.assertNotEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.assertNotIn('(xyz 1 2 3)', self.exported()['L.pretty/A.kicad_mod'])
        self.use('B')
        self.assertEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.assertIn('(xyz 1 2 3)', self.exported()['L.pretty/B.kicad_mod'])

    def test_removing_a_source_or_its_last_file_uses_another(self):
        self.upload(('a.kicad_mod', footprint('A')), source='A')
        self.upload(('b.kicad_mod', footprint('B')), source='B')
        self.delete('part/files', id=PART, kind='footprint')
        self.assertEqual(self.sources(), ({'A': {'footprint'}}, 'A'))
        self.delete('part/source', id=PART, source='A')
        self.assertEqual(self.sources(), ({},))
        self.delete('part/source', 404, id=PART)
        self.assertEqual(self.rows('SELECT * FROM component_cad'), [])

    def test_the_website_of_a_zip_is_recognized(self):
        files = (('KiCad/p.kicad_mod', footprint('F')),)
        for name, extra, expected in (
            ('ul_CHIP.zip', (), 'Ultra Librarian'),
            ('part.zip', (('KiCADv6/x.txt', b''),), 'Ultra Librarian'),
            ('LIB_CHIP-8.zip', (), 'Component Search Engine'),
            ('CHIP-8.zip', (('how-to-import.htm', b''),), 'SnapMagic'),
            ('CHIP-8.zip', (), 'My files'),
        ):
            with self.subTest(name=name, extra=extra):
                self.upload((name, make_zip(*files, *extra)))
                self.assertEqual(self.sources()[1], expected)
        self.upload(('x.step', STEP), source='x' * 61, status=400)

    def test_deleted_and_renamed_parts_keep_their_sources(self):
        self.upload(('a.kicad_mod', footprint('A')), ('a.step', STEP), source='A')
        self.call('PUT', 'part/placement', data=MOVED, id=PART)
        self.upload(('b.kicad_mod', footprint('B')), source='B')
        before = self.part(PART)['cad_sources']
        self.post('deleted/restore', {'ids': self.delete('part', id=PART)['deleted']})
        self.assertEqual(self.part(PART)['cad_sources'], before)
        data = {'id': 'NEW', 'component_type': 'Others', 'quantity': '1', 'description': 'New'}
        self.call('PUT', 'part', data=data, id=PART)
        self.assertEqual(self.part('NEW')['cad_sources'], before)
        self.assertEqual(self.get('part/placement', id='NEW', source='A')['placement'], MOVED)


class UpgradeTests(SourceTestCase):
    def test_files_from_version_1_1_become_one_source(self):
        self.upload(('a.kicad_mod', footprint('A')), ('a.step', STEP))
        self.call('PUT', 'part/placement', data=MOVED, id=PART)
        self.add_part('GONE')
        data = {'files': [(io.BytesIO(footprint('G')), 'g.kicad_mod')]}
        self.call('POST', 'part/files', files=data, id='GONE')
        deleted = self.delete('part', id='GONE')['deleted']
        # Turn the database back into one of version 1.1.0.
        with closing(sqlite3.connect(self.database)) as db:
            old = json.loads(db.execute('SELECT data FROM deleted_parts').fetchone()[0])
            del old['cad_sources'], old['component_cad'][0]['source']
            db.execute('UPDATE deleted_parts SET data = ?', (json.dumps(old),))
            db.executescript(
                """
                CREATE TABLE cad (
                    component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
                    kind TEXT NOT NULL CHECK (kind IN ('symbol', 'footprint', 'model')),
                    filename TEXT NOT NULL, content BLOB NOT NULL, PRIMARY KEY (component_id, kind)
                );
                INSERT INTO cad SELECT component_id, kind, filename, content FROM component_cad;
                CREATE TABLE placement (
                    component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
                    placement TEXT NOT NULL
                );
                INSERT INTO placement SELECT component_id, placement FROM component_placement;
                DROP TABLE component_cad; DROP TABLE component_placement; DROP TABLE cad_sources;
                ALTER TABLE cad RENAME TO component_cad; ALTER TABLE placement RENAME TO component_placement;
                """
            )
        self.restart()
        self.restart()
        self.assertEqual(self.sources(), ({'My files': {'footprint', 'model'}}, 'My files'))
        self.assertEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.post('deleted/restore', {'ids': deleted})
        self.assertEqual(self.part('GONE')['cad'], {'footprint': 'g.kicad_mod'})
        self.assertEqual(self.rows('PRAGMA foreign_key_check'), [])


class FetchTests(SourceTestCase):
    def setUp(self):
        super().setUp()
        self.sites = FakeCadSites()
        patcher = patch.object(web, 'urlopen', self.sites)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fetch(self, part=PART):
        return {site['name']: site for site in self.post('part/files/fetch', id=part)['sites']}

    def test_every_library_becomes_a_source_and_the_fullest_is_used(self):
        sites = self.fetch()
        self.assertEqual(sites['PartReel']['added'], ['PartReel: CERN', 'PartReel: Antmicro'])
        self.assertEqual(sites['EasyEDA']['added'], ['EasyEDA'])
        everything = {'symbol', 'footprint', 'model'}
        self.assertEqual(
            self.sources(),
            (
                {'PartReel: CERN': everything, 'PartReel: Antmicro': {'symbol', 'footprint'}, 'EasyEDA': everything},
                'PartReel: CERN',
            ),
        )
        by_name = {source['name']: source for source in self.part(PART)['cad_sources']}
        self.assertEqual(by_name['PartReel: CERN']['license'], 'CC-BY-4.0')
        self.assertEqual(by_name['EasyEDA']['details'], 'Example, SOP-8, LCSC C1234')
        self.assertEqual(by_name['EasyEDA']['url'], 'https://www.lcsc.com/product-detail/C1234.html')
        # Only the part number is sent.
        self.assertFalse([url for url in self.sites.asked if 'Part%20' in url or 'localhost' in url])

    def test_fetching_leaves_the_users_files_and_choice_alone(self):
        self.upload(('a.kicad_mod', footprint('A')), ('a.step', STEP))
        self.call('PUT', 'part/placement', data=MOVED, id=PART)
        self.fetch()
        self.assertEqual(self.sources()[1], 'My files')
        self.assertEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.assertIn('were fetched', self.upload(('b.step', STEP), source='easyeda', status=400)['error'])
        self.upload(('b.kicad_sym', library(symbol('B'))))
        self.assertEqual(self.sources()[0]['My files'], {'symbol', 'footprint', 'model'})

    def test_fetching_again_only_replaces_what_changed(self):
        self.fetch()
        self.use('PartReel: CERN')
        self.call('PUT', 'part/placement', data=MOVED, id=PART)
        asked = len(self.sites.asked)
        again = self.fetch()
        self.assertEqual((again['PartReel']['found'], again['PartReel']['added'])[1], [])
        self.assertEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.assertNotIn('https://partreel.com/api/v1/parts.json', self.sites.asked[asked:])
        self.sites.pages['partreel.com/library/cern_chip.kicad_mod'] = footprint('NEW')
        del self.sites.pages['partreel.com/library/cern_chip.kicad_sym']
        self.assertEqual(self.fetch()['PartReel']['added'], ['PartReel: CERN'])
        self.assertNotEqual(self.get('part/placement', id=PART)['placement'], MOVED)
        self.assertEqual(self.sources()[0]['PartReel: CERN'], {'footprint', 'model'})

    def test_only_the_exact_part_number_counts(self):
        for part in ('CHIP-8T', 'CHIP8'):
            self.add_part(part)
            self.assertEqual(
                {name: site['found'] for name, site in self.fetch(part).items()}, {'PartReel': [], 'EasyEDA': []}
            )
            self.assertEqual(self.part(part)['cad_sources'], [])
        self.add_part('Drawer chip', custom_fields=[{'name': 'Manufacturer Part Number', 'value': 'chip-8'}])
        self.assertTrue(self.fetch('Drawer chip')['PartReel']['found'])

    def test_a_known_lcsc_number_needs_no_search(self):
        self.add_part('MINE', custom_fields=[{'name': 'LCSC Part Number', 'value': 'c1234'}])
        self.assertEqual(self.fetch('MINE')['EasyEDA']['found'], ['EasyEDA'])
        self.assertFalse([url for url in self.sites.asked if 'jlcsearch' in url])

    def test_the_manufacturer_decides_between_equal_part_numbers(self):
        self.sites.numbers.append({'lcsc': 77, 'mfr': PART, 'stock': 1})
        self.sites.components['C77'] = easyeda_component('C77', maker='Texas Instruments(德州仪器)')
        self.add_part(
            'TI',
            custom_fields=[
                {'name': 'Manufacturer Part Number', 'value': PART},
                {'name': 'Manufacturer', 'value': 'Texas Instruments'},
            ],
        )
        self.fetch('TI')
        source = next(source for source in self.part('TI')['cad_sources'] if source['name'] == 'EasyEDA')
        self.assertIn('C77', source['details'])

    def test_one_website_that_fails_does_not_stop_the_other(self):
        for error, text in (
            (OSError('no route'), 'could not be reached'),
            (HTTPError('', 403, '', Message(), None), 'Wait a few minutes'),
            (HTTPError('', 500, '', Message(), None), 'error 500'),
        ):
            self.sites.failing = {'easyeda.com': error}
            sites = self.fetch()
            self.assertIn(text, sites['EasyEDA']['problem'])
            self.assertTrue(sites['PartReel']['found'])
        self.sites.failing = {}
        self.sites.components['C1234'] = {'dataStr': 5, 'packageDetail': 7}
        self.assertIn('cannot be used', self.fetch()['EasyEDA']['problem'])

    def wait_for_job(self):
        for _attempt in range(500):
            job = self.overview()['cad_job']
            if not job['running']:
                return job
            time.sleep(0.02)
        self.fail('The search did not finish.')

    def test_every_part_without_a_footprint_is_looked_up(self):
        self.add_part('UNKNOWN')
        self.add_part('DRAWN')
        self.add_part('ONLY-SYMBOL')
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(footprint('D')), 'd.kicad_mod')]}, id='DRAWN')
        symbols = {'files': [(io.BytesIO(library(symbol('S'))), 's.kicad_sym')]}
        self.call('POST', 'part/files', files=symbols, id='ONLY-SYMBOL')
        self.assertEqual(self.get('cad-files'), {'missing': 3})
        self.post('cad-files')
        job = self.wait_for_job()
        self.assertEqual((job['total'], job['saved'], job['seen']), (3, [PART], False))
        self.assertEqual({failure['id'] for failure in job['failed']}, {'UNKNOWN', 'ONLY-SYMBOL'})
        self.assertIn('exactly this part number', job['failed'][0]['error'])
        self.assertFalse([url for url in self.sites.asked if 'DRAWN' in url])
        self.assertEqual(self.get('cad-files'), {'missing': 2})
        self.post('cad-files/seen')
        self.assertTrue(self.overview()['cad_job']['seen'])

    def test_chosen_parts_are_looked_up_even_if_they_have_files(self):
        self.upload(('a.kicad_mod', footprint('A')))
        self.assertIn('no KiCad files to fetch', self.post('cad-files', status=400)['error'])
        self.post('cad-files', {'ids': [PART, PART]})
        job = self.wait_for_job()
        self.assertEqual((job['total'], job['saved']), (1, [PART]))
        self.assertEqual(self.sources()[1], 'My files')
        for ids in ('CHIP-8', [5]):
            self.post('cad-files', {'ids': ids}, status=400)

    def test_websites_that_do_not_answer_are_left_alone(self):
        for number in range(6):
            self.add_part(f'P{number}')
        self.sites.failing = {host: OSError('no route') for host in HOSTS}
        self.post('cad-files')
        job = self.wait_for_job()
        self.assertEqual((job['total'], job['saved'], len(job['failed'])), (7, [], 7))
        self.assertEqual([('Not tried' in failure['error']) for failure in job['failed']], [False] * 3 + [True] * 4)
        # Once they answer again, the same button goes on with what is missing.
        self.sites.failing = {}
        self.post('cad-files')
        self.assertEqual(self.wait_for_job()['saved'], [PART])

    def test_a_new_part_can_get_its_files_right_away(self):
        self.delete('part', id=PART)
        form = {'id': PART, 'description': 'Chip', 'component_type': 'Others', 'quantity': 1}
        self.post('parts', {**form, 'fetch_cad_files': True})
        self.assertEqual(self.wait_for_job()['saved'], [PART])
        self.assertEqual(self.sources()[1], 'PartReel: CERN')

    def test_addresses_outside_the_website_are_not_followed(self):
        page = 'partreel.com/api/v1/parts/cern_chip.json'
        self.sites.pages[page] = self.sites.pages[page].replace(b'https://partreel.com/library', b'http://127.0.0.1/x')
        self.fetch()
        self.assertFalse([url for url in self.sites.asked if '127.0.0.1' in url])

    def test_the_library_holds_the_fetched_files(self):
        self.fetch()
        self.use('EasyEDA')
        files = self.exported()
        self.assertEqual(set(files), {'L.kicad_sym', 'L.pretty/SOP-8.kicad_mod'})
        self.assertIn('"L:SOP-8"', files['L.kicad_sym'])
        self.assertIn('kicad-embed://CHIP-8.step', files['L.pretty/SOP-8.kicad_mod'])


class ConvertTests(unittest.TestCase):
    def footprint(self, *shapes):
        return easyeda_convert.convert_footprint({'head': {'x': 4000, 'y': 3000}, 'shape': list(shapes)}).decode()

    def symbol(self, *shapes):
        text = easyeda_convert.convert_symbol('X', [{'head': {'x': 400, 'y': 300}, 'shape': list(shapes)}])
        kicad.read_file('symbol', text)
        return text.decode()

    def pin(self, x, y, path, more='^^0~1~1^^0~M 1 1', kind=1):
        ends = f'^^1~0~0~0~A~start^^1~0~0~0~1~end{more}'
        return f'P~show~{kind}~1~{x}~{y}~0~gge1~0^^{x}~{y}^^{path}~#880000{ends}'

    def test_a_part_becomes_files_that_kicad_reads(self):
        units, package = easyeda_convert.read_component(easyeda_component())
        symbol = easyeda_convert.convert_symbol('CHIP/8', units)
        self.assertEqual(symbol.count(b'(pin '), 8)
        self.assertIn(b'(symbol "CHIP_8_1_1"', symbol)
        self.assertIn(b'"Value" "CHIP/8"', symbol)
        kicad.read_file('symbol', symbol)
        footprint = easyeda_convert.convert_footprint(package)
        kicad.read_file('footprint', footprint)
        self.assertEqual(footprint.count(b'(pad "'), 9)
        self.assertIn(
            b'(pad "1" smd oval (at -3.048 -1.905 0) (size 1.524 0.508) (layers "F.Cu" "F.Mask" "F.Paste"))', footprint
        )
        self.assertIn(b'(pad "" np_thru_hole circle (at 0 0) (size 1.016 1.016) (drill 1.016)', footprint)

    def test_pins_point_from_their_end_to_the_body(self):
        for path, angle in (('M 1 1 h 10', 0), ('M 1 1 h -10', 180), ('M 1 1 v 10', 270), ('M1,1V-9', 90)):
            text = self.symbol(self.pin(1, 1, path))
            self.assertIn(f'(pin input line (at 0 0 {angle}) (length 2.54)', text)
        self.assertIn('inverted_clock', self.symbol(self.pin(1, 1, 'M 1 1 h 10', '^^1~1~1^^1~M 1 1')))

    def test_turned_pads_and_slots(self):
        text = self.footprint(
            'PAD~RECT~4000~3000~10~20~11~~1~2~~306~g~8~4002.4 2998.2 3997.6 3001.8~Y~0~0~0.2',
            'PAD~ELLIPSE~4010~3000~10~10~11~~2~2~~0~g~0~~N~0~0~0.2',
        )
        self.assertIn(
            '(pad "1" thru_hole rect (at 0 0 306) (size 2.54 5.08) (layers "*.Cu" "*.Mask") (drill oval 1.016 2.032))',
            text,
        )
        self.assertIn('(pad "2" np_thru_hole circle', text)

    def test_polygon_pads_stand_inside_their_outline(self):
        text = self.footprint(
            'PAD~POLYGON~4005~3005~10~10~1~~1~0~'
            '4000 3000 4010 3000 4010 3002 4002 3002 4002 3010 4000 3010~0~g~0~~Y~0~0~0.2'
        )
        x, y = map(float, re.search(r'custom \(at (\S+) (\S+) 0\)', text).groups())
        self.assertTrue(0 <= x <= 2.54 and 0 <= y <= 0.508 or 0 <= x <= 0.508 and 0 <= y <= 2.54)

    def test_paste_is_not_added_twice(self):
        pad = 'PAD~RECT~4000~3000~10~10~1~~1~0~~0~g~0~~Y~0~{}~0.2'
        self.assertIn('"F.Paste"', self.footprint(pad.format(0)))
        self.assertNotIn('"F.Paste"', self.footprint(pad.format(-393.7)))
        drawn = self.footprint(
            pad.format(0), 'SOLIDREGION~5~~M 3999 2999 L 4001 2999 L 4001 3001 L 3999 3001 Z~solid~g'
        )
        self.assertEqual(drawn.count('F.Paste'), 1)

    def test_paths(self):
        (run,) = easyeda_convert.read_path('M 0 0 A 1 1 0 0 1 2 0')
        start, middle, end = run[0]
        self.assertEqual((start, end), ((0, 0), (2, 0)))
        self.assertAlmostEqual(middle[0], 1)
        self.assertAlmostEqual(middle[1], -1)
        self.assertEqual(
            easyeda_convert.flatten(easyeda_convert.read_path('m1 1 2 0v2z')[0]), [(1, 1), (3, 1), (3, 3), (1, 1)]
        )
        curve = easyeda_convert.flatten(easyeda_convert.read_path('M0 0C0 1 1 1 1 0')[0])
        self.assertAlmostEqual(curve[6][1], 0.75)
        for wrong in ('M 0', '5 5', 'M 0 0 L 1e99 0', 'M 0 0 Z 5'):
            with self.subTest(path=wrong), self.assertRaises(kicad.KicadError):
                easyeda_convert.read_path(wrong)

    def test_the_model_stands_where_easyeda_has_it(self):
        _units, package = easyeda_convert.read_component(easyeda_component())
        where = easyeda_convert.find_model(package)
        self.assertEqual((where['id'], where['turn']), (MODEL_ID, [0, 0, 90]))
        # The model's own origin is at one of its corners.
        placement = easyeda_convert.place_model({**where, 'bottom': -1.0, 'center': (5, 6)}, (0, 0, 0), (4, 2, 1))
        self.assertEqual(placement['rotate'], [0, 0, 270])
        for value, expected in zip(placement['offset'], (6, 4, -1), strict=True):
            self.assertAlmostEqual(value, expected)

    def test_damaged_parts_are_refused(self):
        good = easyeda_component()
        for wrong in (
            {},
            {**good, 'dataStr': None},
            {**good, 'packageDetail': {'dataStr': {'shape': [1], 'head': {}}}},
        ):
            with self.assertRaises(kicad.KicadError):
                easyeda_convert.read_component(wrong)
        with self.assertRaises(kicad.KicadError):
            self.footprint('TRACK~1~3~~1 1 2 2')
        with self.assertRaises(kicad.KicadError):
            self.symbol('R~1~1~0~0~5~5')
        with self.assertRaises(kicad.KicadError):
            self.symbol('P~show')


if __name__ == '__main__':
    unittest.main()
