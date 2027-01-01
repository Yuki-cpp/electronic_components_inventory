"""Changing the pins of a symbol: their names, types and functions."""

import io
import json
import unittest
import zipfile

from made_up_cad import chip_symbol
from test_agents import AgentTestCase

from component_inventory import kicad_preview

NAMES = ['VCC', 'PB6', 'PB7', '~{RESET}', 'PB8/SCL', 'GND', 'GND', 'PA1']


class SymbolPinTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('MCU')
        self.add_symbol(chip_symbol('MCU', NAMES, {'PB6': ['I2C1_SCL']}))

    def add_symbol(self, content, part='MCU', **form):
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(content), 'chip.kicad_sym')], **form}, id=part)

    def pins(self, reply=None):
        return {pin['number']: pin for pin in (reply or self.get('part/pins', id='MCU'))['pins']}

    def change(self, status=None, part='MCU', **pins):
        """Change pins by their number, given as p1 for pin 1."""
        rows = [{'pin': name[1:], **fields} for name, fields in pins.items()]
        return self.call('PUT', 'part/pins', status, {'pins': rows}, id=part)

    def source(self):
        [source] = self.get('part', id='MCU')['part']['cad_sources']
        return source

    def plan(self):
        """Make a project with the part, and return the address of its pins."""
        project = self.post('projects', {'name': 'Board'})['id']
        [line] = self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'MCU', 'quantity': 1}]})['ids']
        return f'projects/{project}/pins/{line}'

    def exported(self):
        self.post('library/items', {'id': 'MCU'})
        reply = self.client.post('/api/library/export', json={'name': 'Mine'}, headers={'X-Inventory': '1'})
        with zipfile.ZipFile(io.BytesIO(reply.data)) as archive:
            return archive.read('Mine.kicad_sym')

    def test_functions_are_added_and_the_drawing_stays(self):
        before = self.get('part/drawing', id='MCU', kind='symbol')
        reply = self.change(p3={'functions': ['I2C1_SDA', ' TIM4_CH2 ', 'i2c1_sda', '']})
        pin = self.pins(reply)['3']
        self.assertEqual(pin['can_be'], ['I2C1_SDA', 'TIM4_CH2'])
        self.assertEqual(pin['original'], {'name': 'PB7', 'type': 'bidirectional', 'alternates': []})
        self.assertIsNone(self.pins(reply)['2']['original'])
        self.assertEqual(self.get('part/drawing', id='MCU', kind='symbol'), before)
        self.assertEqual(self.source()['edited_pins'], 1)

    def test_the_planner_offers_and_checks_them(self):
        path = self.plan()
        self.change(p3={'functions': ['I2C1_SDA']}, p2={'functions': ['I2C1_SCL', 'USART1_TX']})
        self.assertEqual([pin['can_be'] for pin in self.get(path)['pins'][1:3]][0], ['I2C1_SCL', 'USART1_TX'])
        reply = self.call('PUT', path, data={'pins': [{'pin': '8', 'functions': ['USART1_TX']}]})
        self.assertIn('cannot be USART1_TX', reply['checks'][0]['text'])

    def test_a_new_name_is_drawn_and_plans_follow_it(self):
        path = self.plan()
        self.call('PUT', path, data={'pins': [{'pin': '8', 'functions': ['LED']}]})
        self.change(p8={'name': 'PA0', 'type': 'output'}, p1={'name': ''})
        drawn = self.get('part/drawing', id='MCU', kind='symbol')['views'][0]['texts']
        self.assertIn('PA0', [text['runs'][0][0] for text in drawn])
        pins = self.pins()
        self.assertEqual((pins['8']['name'], pins['8']['type'], pins['1']['name']), ('PA0', 'output', ''))
        self.assertEqual(self.get(path)['checks'], [])
        self.delete('part/pins', id='MCU', pin='8')
        self.assertEqual((self.pins()['8']['name'], self.get(path)['checks']), ('PA1', []))

    def test_a_name_with_a_bar_keeps_it(self):
        self.change(p4={'name': 'RESET', 'functions': ['GPIO']}, p3={'name': '~{CS}', 'functions': ['~{SS}']})
        self.change(p3={'name': 'CS', 'functions': ['SS', 'MISO']})
        content = self.exported().decode()
        for text in ('(name "~{RESET}"', '(name "~{CS}"', '(alternate "~{SS}"'):
            self.assertIn(text, content)

    def test_what_is_as_in_the_file_is_no_change(self):
        self.change(p2={'functions': ['I2C1_SCL', 'X'], 'name': 'A', 'type': 'input'})
        self.change(p2={'functions': ['I2C1_SCL'], 'name': 'PB6', 'type': 'bidirectional'})
        self.assertEqual(self.rows('SELECT * FROM symbol_pins'), [])

    def test_the_exported_library_has_the_changes(self):
        self.change(p2={'functions': ['USART1_TX', 'I2C1_SCL']}, p3={'name': 'B "7"', 'type': 'input'})
        pins = {pin['number']: pin for pin in kicad_preview.read_pins(self.exported())}
        self.assertEqual(pins['2']['alternates'], ['USART1_TX', 'I2C1_SCL'])
        self.assertEqual((pins['3']['name'], pins['3']['type']), ('B "7"', 'input'))

    def test_changes_stay_with_their_pin_when_the_symbol_is_replaced(self):
        self.change(p2={'functions': ['USART1_TX']}, p3={'functions': ['I2C1_SDA']})
        self.add_symbol(chip_symbol('MCU', ['VCC', 'PB6', 'PC1', 'GND']))
        pins = self.pins()
        self.assertEqual((pins['2']['can_be'], pins['3']['can_be']), (['USART1_TX'], []))
        # Each source has changes of its own.
        self.add_symbol(chip_symbol('MCU', NAMES), source='Other')
        self.assertEqual(self.pins()['2']['can_be'], [])
        self.assertEqual(self.pins(self.get('part/pins', id='MCU', source='My files'))['2']['can_be'], ['USART1_TX'])

    def test_resetting_and_removing(self):
        self.change(p2={'name': 'A'}, p3={'name': 'B'})
        self.delete('part/pins', id='MCU')
        self.assertEqual([self.pins()[number]['name'] for number in '23'], ['PB6', 'PB7'])
        self.change(p2={'name': 'A'})
        self.delete('part/files', id='MCU', kind='symbol')
        self.assertEqual(self.rows('SELECT * FROM symbol_pins'), [])
        self.get('part/pins', 404, id='MCU')

    def test_what_cannot_be_saved(self):
        self.change(400, p2={'name': 'A'}, p99={'name': 'B'})
        self.assertIsNone(self.pins()['2']['original'])
        self.change(400, p2={'type': 'magic'})
        self.change(400, p2={'functions': ['x' * 61]})
        self.change(400, p2={'functions': [str(number) for number in range(61)]})
        self.change(400, p2={'functions': 'LED'})
        self.change(400, p2={})
        self.change(400)
        self.change(400, pGND={'name': 'A'})
        self.change(400, p2={'name': 'A'}, pPB6={'name': 'B'})
        self.add_part('BARE')
        self.change(404, part='BARE', p1={'name': 'A'})
        self.change(404, part='NONE', p1={'name': 'A'})

    def test_a_deleted_part_and_a_file_of_parts_keep_the_changes(self):
        self.change(p2={'functions': ['USART1_TX']})
        file = self.client.post('/api/exchange/export', json={'files': True}, headers={'X-Inventory': '1'}).data
        self.post('deleted/restore', {'ids': self.delete('part', id='MCU')['deleted']})
        self.assertEqual(self.pins()['2']['can_be'], ['USART1_TX'])

        # What the app could not have saved is left out.
        data = json.loads(file)
        edits = data['parts'][0]['symbol_pins']
        good = edits[0]
        wrong = [{'type': 'magic'}, {'functions': '{'}, {'functions': '[1]'}, {'name': 5}, {'source': 'Nowhere'}]
        edits += [{**good, 'pin': str(number), **fields} for number, fields in enumerate(wrong, 3)]
        self.delete('part', id='MCU')
        files = {'file': (io.BytesIO(json.dumps(data).encode()), 'parts.json'), 'choices': '{}'}
        self.call('POST', 'exchange/import', files=files)
        self.assertEqual([row['pin'] for row in self.rows('SELECT * FROM symbol_pins')], ['2'])
        self.assertEqual(self.pins()['2']['can_be'], ['USART1_TX'])

    def test_agents_fill_in_functions_and_keep_what_the_user_typed(self):
        self.change(p2={'functions': ['MINE']}, p3={'name': 'SDA'})
        rows = [
            {'pin': 'PB6', 'functions': ['USART1_TX']},
            {'pin': '3', 'functions': ['I2C1_SDA'], 'name': 'X'},
            {'pin': 'PA1', 'functions': ['ADC1_IN1']},
        ]
        reply = self.use('set_symbol_pins', part='MCU', pins=rows)
        self.assertEqual(reply['kept'], [{'pin': '2', 'field': 'functions'}, {'pin': '3', 'field': 'name'}])
        pins = self.pins()
        self.assertEqual([pins[number]['agent'] for number in '238'], ['', 'Claude Code', 'Claude Code'])
        self.assertEqual((pins['3']['name'], pins['3']['can_be']), ('SDA', ['I2C1_SDA']))
        # It can correct itself, until the user has checked it.
        rows = [{'pin': '8', 'functions': ['ADC1_IN1', 'TIM2_CH2']}]
        self.assertNotIn('kept', self.use('set_symbol_pins', part='MCU', pins=rows))
        self.post('part/pins/checked', id='MCU')
        self.assertEqual({pin['agent'] for pin in self.pins().values()}, {''})
        rows = [{'pin': '8', 'functions': ['DAC']}]
        self.assertEqual(len(self.use('set_symbol_pins', part='MCU', pins=rows)['kept']), 1)
        shown = {pin['number']: pin for pin in self.use('get_symbol_pins', part='MCU')['pins']}
        self.assertEqual(shown['8']['functions'], ['ADC1_IN1', 'TIM2_CH2'])
        self.assertEqual(shown['8']['original'], {'name': 'PA1', 'type': 'bidirectional'})
        self.add_part('BARE')
        self.assertIn('no KiCad symbol', self.use_wrongly('get_symbol_pins', part='BARE'))


if __name__ == '__main__':
    unittest.main()
