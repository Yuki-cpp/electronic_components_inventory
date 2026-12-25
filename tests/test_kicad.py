"""KiCad files: reading them, merging them into a library, and adding them to parts."""

import base64
import hashlib
import io
import os
import re
import time
import unittest
import zipfile
from unittest.mock import patch

import zstandard
from helpers import AppTestCase

from component_inventory import kicad
from component_inventory.app import HEADER
from component_inventory.database import save_settings

FONT = '(effects (font (size 1.27 1.27)))'
STEP = b'ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n'


def symbol(name, extra='', value=None):
    return (
        f'(symbol "{name}" (in_bom yes) (property "Reference" "U" (at 0 0 0) {FONT})'
        f' (property "Value" "{value or name}" (at 0 0 0) {FONT}) {extra}'
        f' (symbol "{name}_1_1" (pin passive line (at 0 0 0) (length 2.54) (name "~" {FONT}) (number "1" {FONT}))))'
    )


def library(*symbols, version='20251024'):
    return f'(kicad_symbol_lib (version {version}) (generator "test") {" ".join(symbols)})'.encode()


def footprint(name, extra=''):
    pad = '(pad "1" smd rect (at 0 0) (size 1 1))'
    return f'(footprint "{name}" (version 20241229) (layer "F.Cu") {pad} {extra})'.encode()


def make_zip(*files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name, content in files:
            archive.writestr(name, content)
    return data.getvalue()


class KicadFileTests(unittest.TestCase):
    def merge(self, *parts):
        archive = zipfile.ZipFile(
            io.BytesIO(
                kicad.build_library(
                    'Lib',
                    [{'id': part_id, 'description': f'About {part_id}', 'files': files} for part_id, files in parts],
                )
            )
        )
        return {name: archive.read(name).decode() for name in archive.namelist()}

    def test_parse_and_dump_keep_every_token(self):
        text = '(a "x \\"(quoted)\\" ; |" (b 1.50 |QUJD\n REVG|) (c))'
        node = kicad.parse(text.encode())
        self.assertEqual(kicad.parse(kicad.dump(node).encode()), node)
        self.assertEqual(kicad.name_of(node), 'x "(quoted)" ; |')

    def test_damaged_or_wrong_files_are_rejected(self):
        for kind, data in (
            ('symbol', b''),
            ('symbol', b'(kicad_symbol_lib'),
            ('symbol', b'(kicad_symbol_lib))'),
            ('symbol', library()),
            ('symbol', footprint('F')),
            ('symbol', b'(' * 5000),
            ('symbol', b'\xff\xfe'),
            ('symbol', b'(a "open)'),
            ('footprint', library(symbol('S'))),
            ('footprint', b'(footprint)'),
            ('model', b'solid stl'),
        ):
            with self.subTest(kind=kind, data=data[:20]), self.assertRaises(kicad.KicadError):
                kicad.read_file(kind, data)

    def test_derived_symbol_is_completed_from_its_parent(self):
        child = f'(symbol "CHILD" (extends "BASE") (property "Value" "CHILD" (at 1 1 0) {FONT}))'
        result = kicad.read_symbol(library(symbol('BASE'), child), 'child').decode()
        self.assertIn('(symbol "CHILD_1_1"', result)
        self.assertIn('"Reference" "U"', result)
        self.assertNotIn('BASE', result)
        with self.assertRaises(kicad.ChoiceNeeded) as choice:
            kicad.read_symbol(library(symbol('BASE'), child), 'other')
        self.assertEqual(choice.exception.options, ['BASE', 'CHILD'])
        looped = library('(symbol "A" (extends "B"))', '(symbol "B" (extends "A"))')
        with self.assertRaises(kicad.KicadError):
            kicad.read_symbol(looped, 'A')

    def test_merge_names_symbols_after_parts_and_links_footprints(self):
        files = self.merge(
            (
                'MCP2551-I/SN',
                {'symbol': ('s', library(symbol('X'), version='20211014')), 'footprint': ('f', footprint('SOIC-8'))},
            ),
            ('MCP2551-I_SN', {'symbol': ('s', library(symbol('Y', value='custom')))}),
        )
        self.assertEqual(set(files), {'Lib.kicad_sym', 'Lib.pretty/SOIC-8.kicad_mod'})
        merged = files['Lib.kicad_sym']
        self.assertIn('(version 20211014)', merged)
        self.assertEqual(re.findall(r'^\t\(symbol "(.*?)"', merged, re.M), ['MCP2551-I_SN', 'MCP2551-I_SN_2'])
        self.assertIn('"Value" "MCP2551-I/SN"', merged)
        self.assertIn('"Value" "custom"', merged)
        self.assertIn('"Footprint" "Lib:SOIC-8"', merged)
        self.assertIn('"Description" "About MCP2551-I/SN"', merged)

    def test_same_footprint_is_shared_and_different_ones_are_kept_apart(self):
        files = self.merge(
            ('A', {'footprint': ('f', footprint('R'))}),
            ('B', {'footprint': ('f', footprint('R'))}),
            ('C', {'footprint': ('f', footprint('r', '(attr smd)'))}),
        )
        self.assertEqual(set(files), {'Lib.pretty/R.kicad_mod', 'Lib.pretty/r_C.kicad_mod'})
        self.assertIn('(footprint "r_C"', files['Lib.pretty/r_C.kicad_mod'])

    def test_step_model_is_embedded_and_keeps_its_placement(self):
        placed = footprint('F', '(model "C:/old/body.step" (offset (xyz 1 2 3)) (rotate (xyz 0 0 90)))')
        text = self.merge(('A', {'footprint': ('f', placed), 'model': ('new body.step', STEP)}))[
            'Lib.pretty/F.kicad_mod'
        ]
        self.assertIn('(model "kicad-embed://new_body.step"', text)
        self.assertIn('(xyz 1 2 3)', text)
        self.assertNotIn('C:/old', text)
        packed = re.search(r'\(data \|(.*?)\|', text).group(1)
        self.assertEqual(zstandard.ZstdDecompressor().decompress(base64.b64decode(packed)), STEP)
        self.assertIn(f'(checksum "{hashlib.sha256(STEP).hexdigest()}")', text)
        unplaced = self.merge(('A', {'footprint': ('f', footprint('F')), 'model': ('m.step', STEP)}))
        self.assertIn('kicad-embed://m.step', unplaced['Lib.pretty/F.kicad_mod'])

    def test_unplaced_models_that_use_y_as_up_are_turned_upright(self):
        def box(*sizes):
            corners = [(x, y, z) for x in sizes[0] for y in sizes[1] for z in sizes[2]]
            return (
                STEP
                + ''.join(
                    f"#{index} = CARTESIAN_POINT ( 'NONE', ( {x}, {y}, {z}E0 ) ) ;\n"
                    f"#9{index} = VERTEX_POINT('',#{index});\n"
                    for index, (x, y, z) in enumerate(corners, start=1)
                ).encode()
            )

        y_up = box((-1.0, 1.0), (0.0, 1.45), (-0.62, 0.62))
        for data, extra, expected in (
            (y_up, '', '-90 0 0'),
            (box((-1.0, 1.0), (-0.62, 0.62), (0.0, 1.45)), '', '0 0 0'),
            (y_up, '(model "a.step" (rotate (xyz 0 0 90)))', '0 0 90'),
            (STEP, '', '0 0 0'),
        ):
            files = self.merge(('A', {'footprint': ('f', footprint('F', extra)), 'model': ('m.step', data)}))
            rotation = re.search(r'\(rotate\s+\(xyz (.*?)\)', files['Lib.pretty/F.kicad_mod']).group(1)
            self.assertEqual(rotation, expected)


class KicadRouteTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('PART/1', description='About PART/1')

    def upload(self, *files, status=None, part='PART/1', **fields):
        data = {'files': [(io.BytesIO(data), name) for name, data in files], **fields}
        return self.call('POST', 'part/files', status, files=data, id=part)

    def export(self, name, status=200):
        response = self.client.post('/api/library/export', json={'name': name}, headers={HEADER: '1'})
        self.assertEqual(response.status_code, status)
        return response

    def test_files_are_added_replaced_and_removed(self):
        added = self.upload(('a.kicad_sym', library(symbol('S'))), ('b.kicad_mod', footprint('F')), ('C.STEP', STEP))
        self.assertEqual(
            added['files']['cad'], {'symbol': 'a.kicad_sym', 'footprint': 'b.kicad_mod', 'model': 'C.STEP'}
        )
        self.assertEqual(self.upload(('d.stp', STEP))['files']['cad']['model'], 'd.stp')
        removed = self.delete('part/files', id='PART/1', kind='model')
        self.assertEqual(removed['files']['cad'], {'symbol': 'a.kicad_sym', 'footprint': 'b.kicad_mod'})
        self.assertEqual(self.part('PART/1')['cad'], removed['files']['cad'])
        self.delete('part/files', 400, id='PART/1', kind='other')

    def test_bad_uploads_change_nothing(self):
        for files, status in (
            ([('a.kicad_mod', footprint('F')), ('b.txt', b'x')], 400),
            ([('a.kicad_mod', footprint('F')), ('b.kicad_mod', footprint('G'))], 409),
            ([('a.kicad_mod', footprint('F')), ('b.pdf', b'<html>')], 400),
            ([('a.pdf', b'%PDF-1'), ('b.pdf', b'%PDF-1')], 400),
            ([('a.zip', b'PK nope')], 400),
            ([('a.zip', make_zip(('readme.txt', b'x')))], 400),
            ([('a.kicad_mod', footprint('F')), ('b.step', b'nope')], 400),
            ([], 400),
        ):
            self.upload(*files, status=status)
        self.upload(('d.stp', STEP), part='NOPE', status=404)
        self.assertEqual(self.part('PART/1')['cad'], {})

    def test_library_with_several_symbols_asks_which_one(self):
        data = library(symbol('ONE'), symbol('TWO'))
        asked = self.upload(('a.kicad_sym', data), status=409)
        self.assertEqual(asked['choice'], {'field': 'symbol_name', 'options': ['ONE', 'TWO']})
        self.upload(('a.kicad_sym', data), symbol_name='TWO')

    def test_vendor_zip_is_sorted_out(self):
        package = make_zip(
            ('part.step', STEP),
            ('readme.txt', b'x'),
            ('__MACOSX/._part.kicad_sym', b'junk'),
            ('KiCADv6/part.kicad_sym', library(symbol('S'))),
            ('KiCAD/fp.pretty/SOT.kicad_mod', b'old format'),
            *((f'KiCADv6/fp.pretty/SOT{end}.kicad_mod', footprint(f'SOT{end}')) for end in ('', '-L', '-M')),
        )
        added = self.upload(('ul_PART.zip', package))
        self.assertEqual(
            added['files']['cad'],
            {'symbol': 'part.kicad_sym', 'footprint': 'SOT.kicad_mod', 'model': 'part.step'},
        )
        self.assertEqual(self.listed(kicad='complete'), ['PART/1'])
        self.assertEqual(self.listed(kicad='missing'), [])

    def test_new_vendor_zips_in_downloads_are_offered_and_added(self):
        package = make_zip(('KiCADv6/P.kicad_sym', library(symbol('P'))), ('KiCADv6/P.kicad_mod', footprint('P')))
        old = self.downloads / 'old.zip'
        old.write_bytes(package)
        later = int(time.time() * 1000) + 60_000
        self.assertEqual(self.get('downloads', since=later)['files'], [])

        for name, data in (
            ('ul_P.zip', package),
            ('photos.zip', make_zip(('a.jpg', b'x'))),
            ('half.zip', package[:40]),
            ('P.txt', b'x'),
        ):
            (self.downloads / name).write_bytes(data)
        os.utime(self.downloads / 'ul_P.zip', (later / 1000, later / 1000))
        self.assertEqual(self.get('downloads', since=later)['files'], ['ul_P.zip'])
        self.get('downloads', 400)

        added = self.upload(download='ul_P.zip')
        self.assertEqual(added['files']['cad'], {'symbol': 'P.kicad_sym', 'footprint': 'P.kicad_mod'})
        for name in ('gone.zip', 'photos.zip', '../ul_P.zip', str(old)):
            with self.subTest(name=name):
                self.upload(download=name, status=400)
        # The user's downloads stay as they are.
        self.assertEqual(len(list(self.downloads.iterdir())), 5)

    def test_product_page_opens_the_exact_part_or_a_search(self):
        self.assertIn('digikey.com', self.get('part/product-page', id='PART/1')['url'])
        with self.app.app_context():
            save_settings(digikey_client_id='ID')
        exact = 'https://www.digikey.com/en/products/detail/x/1'
        with (
            patch('component_inventory.suppliers.connect_digikey', return_value=('ID', 'T', 'US')),
            patch('component_inventory.digikey.find_product', return_value={'url': exact}),
        ):
            self.assertEqual(self.get('part/product-page', id='PART/1')['url'], exact)

    def test_chosen_library_name_is_used_everywhere_and_remembered(self):
        self.upload(('a.kicad_sym', library(symbol('S'))), ('b.kicad_mod', footprint('F')))
        self.post('library/items', {'id': 'PART/1'})
        self.assertEqual(self.get('library')['name'], 'MyParts')
        exported = self.export("Ana's motor board: v2")
        name = "Ana's_motor_board_v2"
        self.assertIn(f'{name}.zip', exported.headers['Content-Disposition'])
        archive = zipfile.ZipFile(io.BytesIO(exported.data))
        self.assertEqual(sorted(archive.namelist()), [f'{name}.kicad_sym', f'{name}.pretty/F.kicad_mod'])
        self.assertIn(f'"{name}:F"', archive.read(f'{name}.kicad_sym').decode())
        self.assertEqual(self.get('library')['name'], name)
        self.restart()
        self.assertEqual(self.get('library')['name'], name)

    def test_several_choices_are_asked_one_by_one(self):
        files = (
            ('A.kicad_mod', footprint('A')),
            ('B.kicad_mod', footprint('B')),
            ('x.step', STEP),
            ('y.step', STEP),
        )
        self.assertEqual(self.upload(*files, status=409)['choice']['field'], 'footprint_file')
        choices = {'footprint_file': 'B.kicad_mod'}
        self.assertEqual(self.upload(*files, status=409, **choices)['choice']['field'], 'model_file')
        added = self.upload(*files, model_file='y.step', **choices)
        self.assertEqual(added['files']['cad'], {'footprint': 'B.kicad_mod', 'model': 'y.step'})

    def test_zip_that_unpacks_to_too_much_is_rejected(self):
        with patch.object(kicad, 'MAX_UNZIPPED', 100):
            reply = self.upload(('a.zip', make_zip(('a.step', STEP + b' ' * 200))), status=400)
        self.assertIn('too large', reply['error'])

    def test_upload_that_is_too_large_is_explained(self):
        with patch('component_inventory.api.files.MAX_CAD_UPLOAD', 1024 * 1024):
            reply = self.upload(('a.step', STEP + b' ' * 2_000_000), status=413)
        self.assertIn('files must be smaller than 1 MB', reply['error'])

    def test_datasheet_link_comes_from_the_symbol_and_goes_into_the_library(self):
        link = 'https://example.com/ds.pdf'
        with_link = library(symbol('S', f'(property "Datasheet" "{link}" (at 0 0 0) {FONT})'))
        self.assertEqual(self.upload(('a.kicad_sym', with_link))['files']['datasheet_url'], link)
        other = library(symbol('S', f'(property "Datasheet" "https://example.com/other" (at 0 0 0) {FONT})'))
        self.assertEqual(self.upload(('a.kicad_sym', other))['files']['datasheet_url'], link)
        self.post('library/items', {'id': 'PART/1'})
        archive = zipfile.ZipFile(io.BytesIO(self.export('L').data))
        self.assertIn(f'"Datasheet" "{link}"'.encode(), archive.read('L.kicad_sym'))

    def test_selection_and_export(self):
        self.add_part('PART2')
        for part_id, count in (('PART/1', 1), ('PART2', 2), ('PART2', 2)):
            self.assertEqual(self.post('library/items', {'id': part_id})['count'], count)
        self.post('library/items', {'id': 'NOPE'}, 404)
        self.assertFalse(self.get('library')['can_export'])
        self.export('Mine', 400)

        self.upload(('a.kicad_sym', library(symbol('S'))), ('b.kicad_mod', footprint('F')), ('c.step', STEP))
        # Renaming a part must keep its files and its place in the selection.
        data = {'id': 'RENAMED', 'component_type': 'Others', 'quantity': '1', 'description': 'New'}
        self.call('PUT', 'part', data=data, id='PART/1')
        self.assertTrue(self.get('library')['can_export'])
        exported = self.export('My parts')
        self.assertIn('My_parts.zip', exported.headers['Content-Disposition'])
        archive = zipfile.ZipFile(io.BytesIO(exported.data))
        self.assertEqual(set(archive.namelist()), {'My_parts.kicad_sym', 'My_parts.pretty/F.kicad_mod'})
        self.assertIn(b'(symbol "RENAMED"', archive.read('My_parts.kicad_sym'))

        self.export(' ', 400)
        self.delete('part', id='RENAMED')
        self.assertEqual([part['id'] for part in self.get('library')['parts']], ['PART2'])
        self.assertEqual(self.delete('library/items', id='PART2'), {'count': 0})
        self.post('library/items', {'id': 'PART2'})
        self.assertEqual(self.delete('library/items', all=1), {'count': 0})


if __name__ == '__main__':
    unittest.main()
