"""The 3D tray: how large the parts of a project are, and where they are on the board."""

import io
import unittest

from helpers import CAPACITOR, RESISTOR, AppTestCase
from made_up_cad import chip_footprint

from component_inventory.kicad import KicadError
from component_inventory.kicad_preview import measure_footprint
from component_inventory.packages import find_package

BOARD = {'shape': 'rectangle', 'width': 80, 'height': 50}


def size_of(*texts, kind='Others', size=''):
    found = find_package(kind, size, *texts)
    return found and (found['name'], found['width'], found['depth'])


class PackageTests(unittest.TestCase):
    def test_reads_the_package_from_a_description(self):
        for text, expected in {
            'RES 10K OHM 1% 1/10W 0603': ('0603', 1.6, 0.8),
            '0603 (1608 Metric)': ('0603', 1.6, 0.8),
            'IC MCU 32BIT 64KB FLASH 48LQFP': ('LQFP-48', 9, 9),
            'IC TRANSCEIVER HALF 1/1 8SOIC': ('SOIC-8', 6.0, 4.98),
            'SOIC-8': ('SOIC-8', 6.0, 4.98),
            '20-TSSOP (0.173", 4.40mm Width)': ('TSSOP-20', 6.4, 6.9),
            'IC REG LINEAR 3.3V 1A SOT223': ('SOT-223', 6.5, 7.0),
            'IC REG LIN 3.3V 600MA SOT-23-5': ('SOT-23-5', 2.9, 2.8),
            'TRANS NPN 40V SOT-23': ('SOT-23', 2.9, 2.4),
            'DIODE GEN PURP 1000V 1A DO41': ('DO-41', 10.7, 2.7),
            'MCU QFN-20 3.5x3.5mm': ('QFN-20', 3.5, 3.5),
            'IC OPAMP 8-DIP': ('DIP-8', 7.9, 10.36),
            'ESP32-WROOM-32E': ('ESP32-WROOM', 18.0, 25.5),
            'CRYSTAL 8MHZ SMD 3.2 x 2.5 mm': ('3.2 × 2.5 mm', 3.2, 2.5),
            'FIXED IND 6.0x6.0x4.5mm': ('6 × 6 × 4.5 mm', 6, 6),
        }.items():
            with self.subTest(text):
                self.assertEqual(size_of(text), expected)

    def test_does_not_guess(self):
        for text in ('SD card socket', 'RC0603FR-0710KL', 'IC FROM 2010', 'RES 10.0402', 'SOIC', 'QFP-33', 'SMART'):
            with self.subTest(text):
                self.assertIsNone(size_of(text))

    def test_the_size_of_the_part_wins(self):
        self.assertEqual(size_of('RES 1K 0603', size='2010')[0], '2010')
        self.assertEqual(size_of('Reel in SOT-23', size='SOD-123')[0], 'SOD-123')

    def test_leds_and_capacitors(self):
        self.assertEqual(size_of(size='5 mm', kind='LEDs'), ('5 mm LED', 5.9, 5.9))
        self.assertEqual(find_package('LEDs', '0603')['look'], 'chip-led')
        resistor, capacitor = (find_package(kind, '0805')['height'] for kind in ('Resistors', 'Capacitors'))
        self.assertGreater(capacitor, resistor)


class FootprintTests(unittest.TestCase):
    def test_measures_the_courtyard(self):
        box = measure_footprint(chip_footprint('LQFP48'))
        self.assertAlmostEqual(box['width'], 10.35)
        self.assertAlmostEqual(box['x'], -10.35 / 2)

    def test_without_a_courtyard_measures_pads_and_body(self):
        pad = '(pad "1" smd rect (at {} 0) (size 1 2) (layers "F.Cu"))'
        silk = '(fp_line (start -50 0) (end 50 0) (stroke (width 0.1)) (layer "F.SilkS"))'
        box = measure_footprint(f'(footprint "X" (layer "F.Cu") {pad.format(-2)} {pad.format(4)} {silk})'.encode())
        self.assertEqual(box, {'x': -2.5, 'y': -1, 'width': 7, 'height': 2})

    def test_refuses_what_it_cannot_measure(self):
        for content in (b'(footprint "X")', b'(footprint "X" (pad))', b'nothing'):
            with self.subTest(content), self.assertRaises(KicadError):
                measure_footprint(content)


class TrayTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R1', **RESISTOR)
        self.add_part('C1', **CAPACITOR)
        self.add_part('CHIP', description='IC MCU 48LQFP')
        self.project = self.add_project('Lamp', ('R1', 3), ('CHIP', 1))
        self.keys = [part['key'] for part in self.tray()['parts']]

    def add_project(self, name, *parts, **module):
        project = self.post('projects', {'name': name})['id']
        rows = [{'component_id': part, 'quantity': quantity} for part, quantity in parts]
        rows += [{'module_id': str(other), 'quantity': quantity} for other, quantity in module.get('modules', ())]
        self.post(f'projects/{project}/parts', {'parts': rows})
        return project

    def tray(self, project=None):
        return self.get(f'projects/{project or self.project}/tray')

    def save(self, **layout):
        return self.call('PUT', f'projects/{self.project}/tray', data=layout)

    def add_footprint(self, part, content):
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(content), 'part.kicad_mod')]}, id=part)

    def test_lists_the_parts_with_their_sizes(self):
        self.post(f'projects/{self.project}/parts', {'parts': [{'part_number': 'SD socket', 'quantity': 1}]})
        resistor, chip, socket = self.tray()['parts']
        self.assertEqual((resistor['quantity'], resistor['package']['name']), (3, '0603'))
        self.assertEqual((chip['package']['name'], chip['footprint']), ('LQFP-48', None))
        self.assertEqual((socket['component'], socket['package'], socket['footprint']), (None, None, None))
        self.add_footprint('CHIP', chip_footprint('LQFP48'))
        self.assertAlmostEqual(self.tray()['parts'][1]['footprint']['width'], 10.35)

    def test_a_footprint_that_cannot_be_measured_leaves_the_package(self):
        self.add_footprint('CHIP', b'(footprint "X" (layer "F.Cu"))')
        chip = self.tray()['parts'][1]
        self.assertEqual((chip['footprint'], chip['package']['name']), (None, 'LQFP-48'))

    def test_shows_the_parts_of_projects_inside(self):
        inner = self.add_project('Filter', ('C1', 2))
        middle = self.add_project('Supply', ('R1', 1), modules=[(inner, 2)])
        outer = self.add_project('Radio', modules=[(middle, 3), (inner, 1)])
        parts = self.tray(outer)['parts']
        self.assertEqual(
            [(part['part_number'], part['quantity'], part['module']) for part in parts],
            [('R1', 3, 'Supply'), ('C1', 12, 'Supply'), ('C1', 2, 'Filter')],
        )
        self.assertEqual(len({part['key'] for part in parts}), 3)

    def test_adds_up_a_project_that_comes_in_twice(self):
        inner = self.add_project('Filter', ('C1', 2))
        middle = self.add_project('Supply', modules=[(inner, 1)])
        both = self.add_project('Both', modules=[(inner, 1), (middle, 1)])
        (part,) = self.tray(self.add_project('Radio', modules=[(both, 1)]))['parts']
        self.assertEqual(part['quantity'], 4)

    def test_saves_the_layout(self):
        self.assertEqual(self.tray()['layout'], {'board': None, 'pieces': {}, 'sizes': {}})
        resistor, chip = self.keys
        self.save(board=BOARD, pieces={f'{resistor}.2': [1.234, -5, 90]}, sizes={chip: [7, 8, 1]})
        layout = self.tray()['layout']
        self.assertEqual(layout['board'], BOARD)
        self.assertEqual(layout['pieces'], {f'{resistor}.2': [1.23, -5, 90]})
        self.assertEqual(layout['sizes'], {chip: [7, 8, 1]})
        self.save(board={'shape': 'round', 'width': 40, 'height': 90})
        self.assertEqual(self.tray()['layout']['board']['height'], 40)

    def test_forgets_parts_that_left_the_project(self):
        resistor, chip = self.keys
        self.delete(f'projects/{self.project}/parts/{chip}')
        self.save(board=BOARD, pieces={f'{chip}.0': [0, 0, 0], f'{resistor}.0': [0, 0, 0]}, sizes={chip: [1, 1, 1]})
        layout = self.tray()['layout']
        self.assertEqual((list(layout['pieces']), layout['sizes']), ([f'{resistor}.0'], {}))

    def test_refuses_other_layouts(self):
        key = self.keys[0]
        for layout in (
            {'board': {'shape': 'star', 'width': 50, 'height': 50}},
            {'board': {'shape': 'round', 'width': 1, 'height': 1}},
            {'board': {'shape': 'round', 'width': '50', 'height': 50}},
            {'board': [80, 50]},
            {'pieces': {f'{key}.0': [0, 0]}},
            {'pieces': {f'{key}.0': [0, True, 0]}},
            {'pieces': {key: [0, 0, 0]}},
            {'pieces': [[0, 0, 0]]},
            {'sizes': {key: [0, 5, 5]}},
            {'sizes': {'../x': [5, 5, 5]}},
        ):
            with self.subTest(layout):
                self.refused('PUT', f'projects/{self.project}/tray', layout)
        self.refused('GET', 'projects/99/tray', status=404)
        self.refused('PUT', 'projects/99/tray', {}, status=404)

    def test_a_copy_keeps_the_layout(self):
        inner = self.add_project('Filter', ('C1', 2))
        self.post(f'projects/{self.project}/parts', {'parts': [{'module_id': str(inner), 'quantity': 1}]})
        keys = [part['key'] for part in self.tray()['parts']]
        self.save(board=BOARD, pieces={f'{key}.0': [1, 2, 0] for key in keys}, sizes={keys[1]: [7, 8, 1]})
        copied = self.tray(self.post(f'projects/{self.project}/copy')['id'])
        new = [part['key'] for part in copied['parts']]
        self.assertFalse(set(new) & set(keys))
        self.assertEqual(set(copied['layout']['pieces']), {f'{key}.0' for key in new})
        self.assertEqual(copied['layout']['sizes'], {new[1]: [7, 8, 1]})


if __name__ == '__main__':
    unittest.main()
