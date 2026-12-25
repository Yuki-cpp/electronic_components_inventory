"""Previews of KiCad files: what is drawn, who may see it, and what happens with files that are broken or huge."""

import io
import re
import unittest
import zipfile
from unittest.mock import patch

from helpers import AppTestCase
from made_up_cad import chip_footprint, chip_model, chip_symbol
from test_kicad import FONT, STEP, library, symbol

from component_inventory import kicad, kicad_preview
from component_inventory.api import files
from component_inventory.app import HEADER
from component_inventory.database import get_db
from component_inventory.parts import move_to_deleted

PATH_RE = re.compile(r'[MLACZ0-9 .\-]+')


def draw_symbol(content):
    return kicad_preview.draw('symbol', f'(kicad_symbol_lib (version 20241209) (symbol "X" {content}))'.encode())


def draw_footprint(content):
    data = f'(footprint "X" (version 20241229) (layer "F.Cu") {content})'.encode()
    return kicad_preview.draw('footprint', data)['views'][0]


def pin(look='line', at='0 0 0', name='A', extra=''):
    return f'(pin input {look} (at {at}) (length 2.54) {extra} (name "{name}" {FONT}) (number "1" {FONT}))'


def texts(view):
    return [''.join(run for run, _bar in text['runs']) for text in view['texts']]


class SymbolDrawingTests(unittest.TestCase):
    def test_a_small_symbol_without_units_has_its_shapes_and_pins(self):
        line = '(polyline (pts (xy 1 2) (xy 1 -2)) (stroke (width 0.254)) (fill (type none)))'
        (view,) = draw_symbol(line + pin() + pin(at='5 0 180'))['views']
        self.assertEqual(['body', 'pin', 'pin'], sorted(shape['style'] for shape in view['shapes']))

    def test_a_chip_has_its_body_pins_and_names(self):
        (view,) = kicad_preview.draw('symbol', chip_symbol('CHIP', ['VCC', '~{RESET}', 'IN', 'GND']))['views']
        self.assertEqual(['background'], [shape['fill'] for shape in view['shapes'] if shape['style'] == 'body'])
        self.assertEqual(4, sum(shape['style'] == 'pin' for shape in view['shapes']))
        self.assertLessEqual({'U', 'CHIP', 'VCC', 'RESET', 'IN', 'GND', '1', '2', '3', '4'}, set(texts(view)))
        self.assertIn([['RESET', True]], [text['runs'] for text in view['texts']])
        # The first pin is at the top left, although symbols count upwards and screens downwards.
        first = next(text for text in view['texts'] if text['runs'] == [['1', False]])
        self.assertLess(first['x'], 0)
        self.assertLess(first['y'], 0)

    def test_everything_drawn_is_inside_the_picture(self):
        (view,) = draw_symbol(f'(symbol "X_1_1" (rectangle (start -5 7) (end 5 -9)) {pin(at="-10 0 0")})')['views']
        x, y, width, height = view['box']
        self.assertLess(x, -10)
        self.assertGreater(x + width, 5)
        self.assertLess(y, -7)
        self.assertGreater(y + height, 9)

    def test_units_are_separate_and_share_what_belongs_to_all(self):
        views = draw_symbol(
            f'(symbol "X_0_1" (circle (center 0 0) (radius 1))) (symbol "X_1_1" {pin(name="ONE")})'
            f' (symbol "X_2_1" {pin(name="TWO")} (unit_name "Power")) (symbol "X_1_2" {pin(name="OTHER_LOOK")})'
        )['views']
        self.assertEqual(['Unit A', 'Power'], [view['name'] for view in views])
        self.assertIn('ONE', texts(views[0]))
        self.assertNotIn('TWO', texts(views[0]))
        self.assertNotIn('OTHER_LOOK', texts(views[0]))
        self.assertEqual([1, 1], [sum(shape['style'] == 'body' for shape in view['shapes']) for view in views])
        self.assertEqual(['A', 'Z', 'AA', 'AB'], [kicad_preview.unit_letters(unit) for unit in (1, 26, 27, 28)])

    def test_hidden_things_stay_hidden(self):
        hidden_pin = pin(name='SECRET', extra='(hide yes)')
        old_property = '(property "Datasheet" "old" (at 0 0 0) (effects (font (size 1 1)) hide))'
        new_property = f'(property "Footprint" "new" (at 0 0 0) (hide yes) {FONT})'
        shown = f'(property "Value" "shown" (at 0 0 0) (hide no) {FONT})'
        (view,) = draw_symbol(f'{old_property} {new_property} {shown} (symbol "X_1_1" {pin()} {hidden_pin})')['views']
        self.assertEqual({'shown', 'A', '1'}, set(texts(view)))
        (view,) = draw_symbol(f'(pin_names (offset 1) hide) (pin_numbers (hide yes)) (symbol "X_1_1" {pin()})')['views']
        self.assertEqual([], texts(view))

    def test_every_shape_and_pin_look_is_drawn(self):
        shapes = (
            '(arc (start 0 1) (mid 1 0) (end 0 -1)) (arc (start 0 0) (mid 1 1) (end 2 2))'
            ' (circle (center 0 0) (radius 2))'
            ' (bezier (pts (xy 0 0) (xy 1 1) (xy 2 1) (xy 3 0)))'
            ' (polyline (pts (xy 0 0) (xy 1 1)) (fill (type outline)))'
            f' (text "Note{{slash}}x" (at 0 0 900) {FONT}) (text_box "Box" (at 0 0 0) (size 5 -5) {FONT})'
        )
        looks = ('inverted', 'clock', 'inverted_clock', 'input_low', 'clock_low', 'output_low', 'edge_clock_high')
        pins = ' '.join(pin(look, f'0 {index} {index * 90 % 360}') for index, look in enumerate((*looks, 'non_logic')))
        (view,) = draw_symbol(f'(symbol "X_1_1" {shapes} {pins})')['views']
        self.assertEqual(6, sum(shape['style'] == 'body' for shape in view['shapes']))
        self.assertGreater(sum(shape['style'] == 'pin' for shape in view['shapes']), 14)
        # Angles of texts in symbols are in tenths of a degree.
        self.assertEqual(-90, next(text['angle'] for text in view['texts'] if text['runs'] == [['Note/x', False]]))
        for shape in view['shapes']:
            self.assertRegex(shape['d'], f'^{PATH_RE.pattern}$')


class FootprintDrawingTests(unittest.TestCase):
    def test_a_chip_has_its_pads_with_numbers(self):
        (view,) = kicad_preview.draw('footprint', chip_footprint('LQFP48'))['views']
        self.assertEqual(48, sum(shape['style'] == 'pad' for shape in view['shapes']))
        self.assertEqual([str(number + 1) for number in range(48)], texts(view))
        self.assertEqual({'pad', 'fab', 'silk', 'courtyard'}, {shape['style'] for shape in view['shapes']})
        for shape in view['shapes']:
            self.assertRegex(shape['d'], f'^{PATH_RE.pattern}$')

    def test_pads_turn_counterclockwise(self):
        corners = '(options (anchor rect)) (primitives (gr_line (start 0 0) (end 2 0) (width 0.1)))'
        view = draw_footprint(f'(pad "1" smd custom (at 10 10 90) (size 1 1) (layers "F.Cu") {corners})')
        # What points to the right points up afterwards.
        self.assertIn('M10 10L10 8', [shape['d'] for shape in view['shapes']])

    def test_every_pad_shape_is_drawn(self):
        pads = (
            '(pad 1 smd rect (at 0 0) (size 1 2) (layers F.Cu F.Paste))',
            '(pad 2 smd circle (at 3 0) (size 1 1) (layers F.Cu))',
            '(pad 3 thru_hole oval (at 6 0 45) (size 1 2) (drill oval 0.5 1 (offset 0.1 0)) (layers *.Cu *.Mask))',
            '(pad 4 smd trapezoid (at 9 0) (size 2 2) (rect_delta 0 1) (layers F.Cu))',
            '(pad 5 smd roundrect (at 12 0) (size 2 2) (layers B.Cu) (roundrect_rratio 0.1) (chamfer_ratio 0.2)'
            ' (chamfer top_left))',
            '(pad "" np_thru_hole circle (at 15 0) (size 1 1) (drill 1) (layers *.Cu *.Mask))',
            '(pad "" smd rect (at 99 0) (size 1 1) (layers F.Paste))',
        )
        view = draw_footprint(' '.join(pads))
        styles = [shape['style'] for shape in view['shapes']]
        self.assertEqual(['back', 'pad', 'pad', 'pad', 'through', 'through', 'hole', 'hole'], styles)
        self.assertEqual(['1', '2', '3', '4', '5'], texts(view))
        # The opening for solder paste is not part of the picture.
        self.assertLess(view['box'][0] + view['box'][2], 20)

    def test_old_and_new_ways_to_write_shapes(self):
        shapes = (
            '(fp_arc (start 0 0) (end 1 0) (angle 90) (layer F.SilkS) (width 0.1))',
            '(fp_arc (start 1 0) (mid 0.7071 0.7071) (end 0 1) (stroke (width 0.1)) (layer "F.SilkS"))',
            '(fp_poly (pts (xy 0 0) (xy 1 0) (xy 1 1)) (layer F.SilkS) (width 0.1))',
            '(fp_rect (start 0 0) (end 1 1) (stroke (width 0.1)) (fill none) (layer "F.Fab"))',
            '(fp_circle (center 0 0) (end 1 0) (stroke (width 0.1)) (fill yes) (layer "Dwgs.User"))',
            '(fp_curve (pts (xy 0 0) (xy 1 0) (xy 1 1) (xy 2 2)) (width 0.1) (layer "Edge.Cuts"))',
            '(fp_line (start 0 0) (end 50 0) (width 0.1) (layer "F.Mask"))',
        )
        view = draw_footprint(' '.join(shapes))
        silk = [shape for shape in view['shapes'] if shape['style'] == 'silk']
        self.assertEqual('M1 0A1 1 0 0 1 0 1', silk[0]['d'])
        self.assertTrue(silk[1]['d'].startswith('M1 0A1 1 0 0 1 0 1'), silk[1]['d'])
        self.assertEqual('outline', silk[2]['fill'])
        self.assertEqual(['other', 'fab', 'edge'], [s['style'] for s in view['shapes'] if s['style'] != 'silk'])

    def test_names_that_would_cover_the_pads_are_left_out(self):
        names = (
            f'(fp_text reference "REF**" (at 0 0) (layer "F.SilkS") {FONT})'
            f' (fp_text value "A_VERY_LONG_NAME" (at 0 0) (layer "F.Fab") {FONT})'
            f' (fp_text user "${{REFERENCE}}" (at 0 0) (layer "F.Fab") {FONT})'
            f' (property "Value" "X" (at 0 0) (layer "F.Fab") {FONT})'
            f' (fp_text user "+" (at 0 0 180) (layer "F.SilkS") {FONT})'
        )
        self.assertEqual(['+'], texts(draw_footprint(names)))

    def test_an_embedded_model_does_not_count_as_too_large(self):
        data = chip_footprint('X')[:-1] + b' (embedded_files (file (name "a.step") (data |' + b'QUJD' * 100 + b'|))))'
        with patch.object(kicad_preview, 'MAX_SIZE', len(data) - 300):
            self.assertEqual(1, len(kicad_preview.draw('footprint', data)['views']))


class DamagedFileTests(unittest.TestCase):
    def test_damaged_files_give_a_message(self):
        for content in (
            '(pad "1" smd rect (at nan 0) (size 1 1) (layers F.Cu))',
            '(pad "1" smd rect (at 1e300 0) (size 1 1) (layers F.Cu))',
            '(pad "1" smd rect (size 1 1) (layers F.Cu))',
            '(pad "1")',
            '(fp_line (start x y) (end 1 1) (layer "F.SilkS"))',
            '(fp_poly (pts (xy 1)) (layer "F.SilkS"))',
            '',
        ):
            with self.subTest(content), self.assertRaises(kicad.KicadError):
                draw_footprint(content)
        with self.assertRaises(kicad.KicadError):
            draw_symbol('(symbol "X_1_1")')

    def test_text_from_the_file_never_becomes_a_style_or_path(self):
        (view,) = draw_symbol(
            '(symbol "X_1_1" (rectangle (start 0 0) (end 1 1) (fill (type "evil class")))'
            f' {pin(name="<script>alert(1)</script>")})'
        )['views']
        self.assertEqual('background', view['shapes'][0]['fill'])
        # It stays a text, which the interface shows as such.
        self.assertIn('<script>alert(1)</script>', texts(view))

    def test_too_many_details_are_refused(self):
        with patch.object(kicad_preview, 'MAX_SHAPES', 40), self.assertRaisesRegex(kicad.KicadError, 'details'):
            kicad_preview.draw('footprint', chip_footprint('X'))
        with patch.object(kicad_preview, 'MAX_SIZE', 100), self.assertRaisesRegex(kicad.KicadError, 'too large'):
            kicad_preview.draw('footprint', chip_footprint('X'))


class PlacementTests(AppTestCase):
    MOVED = {'offset': [1, -0.5, 0.25], 'scale': [1, 1, 2], 'rotate': [-90, 0, 180]}
    PLACED = chip_footprint('A').rstrip()[:-1] + b' (model "a.step" (at (xyz 0.1 0 0)) (rotate (xyz 0 0 90))))'

    def setUp(self):
        super().setUp()
        self.add_part('CHIP/1')
        self.upload(('a.kicad_mod', self.PLACED), ('a.step', chip_model()))

    def upload(self, *uploads):
        data = {'files': [(io.BytesIO(content), name) for name, content in uploads]}
        self.call('POST', 'part/files', files=data, id='CHIP/1')

    def shown(self):
        return self.get('part/placement', id='CHIP/1')

    def save(self, placement):
        self.call('PUT', 'part/placement', data=placement, id='CHIP/1')

    def exported(self):
        self.call('POST', 'library/items', data={'id': 'CHIP/1'})
        reply = self.client.post('/api/library/export', json={'name': 'Lib'}, headers={HEADER: '1'})
        with zipfile.ZipFile(io.BytesIO(reply.data)) as archive:
            name = next(name for name in archive.namelist() if name.endswith('.kicad_mod'))
            return kicad.read_placement(kicad.parse(archive.read(name)), 'a.step', b'')

    def test_the_footprint_says_where_the_model_is(self):
        placement = self.shown()['placement']
        # Old footprints count in inches.
        self.assertAlmostEqual(2.54, placement['offset'][0])
        self.assertEqual([0, 0, 90], placement['rotate'])
        self.assertEqual([1, 1, 1], placement['scale'])
        self.assertEqual(placement, self.exported())

    def test_a_saved_placement_is_shown_and_exported_until_it_is_reset(self):
        supplied = self.shown()['supplied']
        self.save(self.MOVED)
        self.assertEqual({'placement': self.MOVED, 'supplied': supplied}, self.shown())
        self.assertEqual(self.MOVED, self.exported())
        self.call('DELETE', 'part/placement', id='CHIP/1')
        self.assertEqual(supplied, self.shown()['placement'])
        self.assertEqual(supplied, self.exported())

    def test_a_placement_without_a_model_in_the_footprint(self):
        self.upload(('a.kicad_mod', chip_footprint('A')))
        self.assertEqual([0, 0, 0], self.shown()['placement']['rotate'])
        self.save(self.MOVED)
        self.assertEqual(self.MOVED, self.exported())

    def test_new_files_start_over_but_a_new_symbol_does_not(self):
        self.save(self.MOVED)
        self.upload(('a.kicad_sym', library(symbol('A'))))
        self.assertEqual(self.MOVED, self.shown()['placement'])
        for new in (('a.step', chip_model()), ('a.kicad_mod', self.PLACED)):
            self.save(self.MOVED)
            self.upload(new)
            with self.subTest(new=new[0]):
                self.assertEqual(self.shown()['supplied'], self.shown()['placement'])

    def test_a_deleted_part_comes_back_with_its_placement(self):
        self.save(self.MOVED)
        with self.app.app_context():
            db = get_db()
            copy = move_to_deleted(db, 'CHIP/1')
            db.commit()
            self.assertIsNone(db.execute('SELECT 1 FROM component_placement').fetchone())
        self.call('POST', 'deleted/restore', data={'ids': [copy]})
        self.assertEqual(self.MOVED, self.shown()['placement'])

    def test_wrong_numbers_and_missing_files_are_refused(self):
        for wrong in (
            {'offset': [0, 0]},
            {'offset': [0, 0, 1001]},
            {'offset': 'abc'},
            {'scale': [1, 0, 1]},
            {'scale': [1, True, 1]},
            {'rotate': [0, 0, '90']},
            {'rotate': [0, 0, 361]},
            {'rotate': None},
        ):
            with self.subTest(wrong=wrong):
                self.refused('PUT', 'part/placement', data={**self.MOVED, **wrong}, id='CHIP/1')
        self.add_part('EMPTY')
        self.refused('GET', 'part/placement', status=404, id='EMPTY')
        self.refused('PUT', 'part/placement', status=404, data=self.MOVED, id='EMPTY')
        self.refused('DELETE', 'part/placement', status=404, id='GONE')
        self.call('GET', 'part/placement', 401, client=self.app.test_client(), id='CHIP/1')


class PreviewApiTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('CHIP/1')

    def upload(self, *uploads):
        data = {'files': [(io.BytesIO(content), name) for name, content in uploads]}
        return self.call('POST', 'part/files', files=data, id='CHIP/1')

    def model(self, client=None):
        return (client or self.client).get('/api/part/model', query_string={'id': 'CHIP/1'}, headers={HEADER: '1'})

    def test_drawings_and_models_are_sent(self):
        self.upload(
            ('a.kicad_sym', library(symbol('A'))), ('a.kicad_mod', chip_footprint('A')), ('a.step', chip_model())
        )
        for kind in ('symbol', 'footprint'):
            self.assertEqual(1, len(self.get('part/drawing', id='CHIP/1', kind=kind)['views']))
        reply = self.model()
        self.assertEqual(chip_model(), reply.data)
        self.assertEqual('application/octet-stream', reply.mimetype)

    def test_nothing_is_sent_without_signing_in(self):
        self.upload(('a.kicad_mod', chip_footprint('A')), ('a.step', chip_model()))
        stranger = self.app.test_client()
        self.assertEqual(401, self.model(stranger).status_code)
        self.call('GET', 'part/drawing', 401, client=stranger, id='CHIP/1', kind='footprint')

    def test_missing_files_and_wrong_kinds(self):
        self.assertIn(
            'no symbol file', self.refused('GET', 'part/drawing', status=404, id='CHIP/1', kind='symbol').lower()
        )
        self.refused('GET', 'part/drawing', status=404, id='GONE', kind='symbol')
        self.refused('GET', 'part/drawing', id='CHIP/1', kind='model')
        self.assertEqual(404, self.model().status_code)

    def test_a_file_that_cannot_be_drawn_is_named(self):
        self.upload(('odd.kicad_mod', b'(footprint "X" (pad "1"))'))
        self.assertIn('odd.kicad_mod:', self.refused('GET', 'part/drawing', id='CHIP/1', kind='footprint'))

    def test_a_large_model_is_refused_before_it_is_sent(self):
        self.upload(('big.step', STEP))
        with patch.object(files, 'MAX_MODEL_PREVIEW', 10):
            reply = self.model()
        self.assertEqual(400, reply.status_code)
        self.assertIn('too large', reply.get_json()['error'])

    def test_only_the_worker_may_create_code_and_it_cannot_contact_anything(self):
        static = self.folder / 'static'
        (static / 'assets').mkdir(parents=True)
        (static / 'index.html').write_text('page')
        (static / 'assets' / 'model.worker-1.js').write_text('code')
        with patch('component_inventory.frontend.FOLDER', static):
            with self.client.get('/') as reply:
                page = reply.headers['Content-Security-Policy']
            with self.client.get('/assets/model.worker-1.js') as reply:
                worker = reply.headers['Content-Security-Policy']
        self.assertNotIn('unsafe-eval', page)
        self.assertIn("default-src 'none'", worker)
        self.assertNotIn('connect-src', worker)


if __name__ == '__main__':
    unittest.main()
