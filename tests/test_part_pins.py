"""The pin table of a part, companion notes, and taking only the datasheet data of a file."""

import io
import json

from helpers import RESISTOR
from made_up_cad import chip_symbol
from test_agents import AgentTestCase

from component_inventory.part_pins import with_table

NAMES = ['VCC', 'PB6', 'PB7', 'GND']
TABLE = [
    {'pin': '1', 'name': 'VDD', 'type': 'power_in', 'note': '2.0 V to 3.6 V'},
    {'pin': '2', 'name': 'PB6', 'type': 'bidirectional', 'functions': ['USART1_TX', 'I2C1_SCL'], 'structure': 'FT'},
    {'pin': '3', 'name': 'PB7/PC14', 'type': 'bidirectional', 'functions': 'USART1_RX, I2C1_SDA', 'structure': 'FTa'},
    {'pin': '4', 'name': 'VSS', 'type': 'power_in'},
]
ORIGIN = {'source': 'Table 12, SO8N column', 'page': 30}


class PinTableTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('MCU')

    def table(self, part='MCU'):
        return self.get('part/pin-table', id=part)

    def save(self, pins, status=None, part='MCU'):
        return self.call('PUT', 'part/pin-table', status, {'pins': pins}, id=part)

    def add_symbol(self, part='MCU', kind='bidirectional', alternates=None):
        content = chip_symbol(part, NAMES, alternates).replace(b'(pin bidirectional', f'(pin {kind}'.encode())
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(content), 'chip.kicad_sym')]}, id=part)

    def plan_path(self):
        project = self.post('projects', {'name': 'Board'})['id']
        [line] = self.post(f'projects/{project}/parts', {'parts': [{'component_id': 'MCU', 'quantity': 1}]})['ids']
        return project, f'projects/{project}/pins/{line}'

    def test_the_user_saves_a_table_and_it_is_theirs(self):
        reply = self.save(TABLE)
        pins = reply['pins']
        self.assertEqual([pin['pin'] for pin in pins], ['1', '2', '3', '4'])
        self.assertEqual(pins[2]['functions'], ['USART1_RX', 'I2C1_SDA'])
        self.assertEqual((pins[1]['structure'], pins[0]['note']), ('FT', '2.0 V to 3.6 V'))
        self.assertTrue(all(pin['is_checked'] for pin in pins))
        self.assertEqual((reply['unchecked_by'], reply['has_symbol']), ([], False))
        self.assertIn('power_in', [kind['key'] for kind in reply['types']])
        self.assertEqual(self.save([])['pins'], [])

    def test_wrong_tables_are_refused(self):
        self.assertIn('twice', self.save([{'pin': '1'}, {'pin': '1'}], 400)['error'])
        self.assertIn('needs its number', self.save([{'name': 'VDD'}], 400)['error'])
        self.assertIn('type must be one of', self.save([{'pin': '1', 'type': 'power'}], 400)['error'])
        self.assertIn('at most 500', self.save([{'pin': '1', 'note': 'x' * 501}], 400)['error'])
        self.assertIn('must be a list', self.save('1', 400)['error'])
        self.assertEqual(self.table()['pins'], [])

    def test_an_agent_fills_it_in_and_keeps_what_the_user_checked(self):
        self.save([{'pin': '1', 'name': 'VDD', 'type': 'power_in'}])
        self.assertIn('source', self.use_wrongly('set_pin_table', part='MCU', pins=TABLE))
        reply = self.use('set_pin_table', part='MCU', pins=[{**TABLE[0], 'name': 'VCC'}, *TABLE[1:]], **ORIGIN)
        self.assertEqual(reply['kept'], ['1'])
        self.assertEqual([pin['name'] for pin in reply['pins']], ['VDD', 'PB6', 'PB7/PC14', 'VSS'])
        self.assertEqual(reply['pins'][1]['filled_in_by'], 'Claude Code')
        self.assertNotIn('filled_in_by', reply['pins'][0])
        table = self.table()
        self.assertEqual(table['unchecked_by'], ['Claude Code'])
        self.assertEqual((table['pins'][1]['source'], table['pins'][1]['page']), ('Table 12, SO8N column', 30))
        # A second go replaces what the agent filled in before.
        again = self.use('set_pin_table', part='MCU', pins=TABLE[:2], **ORIGIN)
        self.assertEqual([pin['pin'] for pin in again['pins']], ['1', '2'])
        # New pins come last.
        again = self.use('set_pin_table', part='MCU', pins=[TABLE[3], *TABLE[:3]], **ORIGIN)
        self.assertEqual([pin['pin'] for pin in again['pins']], ['1', '2', '4', '3'])
        # Saving the table keeps the pins that the user left as they were unchecked.
        table = self.table()['pins']
        rows = [{key: pin[key] for key in ('pin', 'name', 'type', 'functions', 'structure', 'note')} for pin in table]
        rows[1]['note'] = 'Checked'
        saved = self.save(rows)
        self.assertEqual([pin['is_checked'] for pin in saved['pins']], [True, True, False, False])
        self.assertEqual(saved['unchecked_by'], ['Claude Code'])
        self.post('part/pin-table/checked', id='MCU')
        self.assertEqual(self.table()['unchecked_by'], [])
        self.assertTrue(self.use('get_pin_table', part='MCU')['checked_by_user'])

    def test_the_planner_uses_the_table_without_a_symbol(self):
        self.save(TABLE)
        project, path = self.plan_path()
        [chip] = self.get(f'projects/{project}/pins')['chips']
        self.assertEqual((chip['pins'], chip['has_symbol'], chip['has_pin_table']), (4, False, True))
        pins = self.get(path)['pins']
        self.assertEqual(pins[1]['can_be'], ['USART1_TX', 'I2C1_SCL'])
        self.assertIn('PC14', pins[2]['can_be'])
        reply = self.call('PUT', path, data={'pins': [{'pin': '2', 'functions': ['USART1_RX']}]})
        self.assertEqual(reply['checks'][0]['text'], 'PB6 (pin 2) cannot be USART1_RX. Only PB7/PC14 can.')
        reply = self.call('PUT', path, data={'pins': [{'pin': '2', 'functions': ['USART1_TX']}]})
        self.assertEqual(reply['checks'], [])

    def test_the_planner_adds_the_table_to_the_symbol(self):
        self.add_symbol()
        self.save(TABLE)
        _project, path = self.plan_path()
        pins = {pin['number']: pin for pin in self.get(path)['pins']}
        self.assertEqual(pins['2']['can_be'], ['USART1_TX', 'I2C1_SCL'])
        # The symbol keeps its own names.
        self.assertEqual(pins['1']['name'], 'VCC')

    def test_the_table_goes_into_the_symbol(self):
        self.save([*TABLE, {'pin': '9', 'name': 'NC'}])
        self.assertIn('no KiCad symbol', self.refused('POST', 'part/pin-table/to-symbol', status=404, id='MCU'))
        self.add_symbol(kind='unspecified', alternates={'PB6': ['TIM4_CH1']})
        reply = self.post('part/pin-table/to-symbol', id='MCU')
        self.assertEqual((reply['changed'], reply['not_on_symbol']), (4, ['9']))
        symbol = {pin['number']: pin for pin in self.get('part/pins', id='MCU')['pins']}
        self.assertEqual((symbol['1']['type'], symbol['1']['name']), ('power_in', 'VCC'))
        # The functions of the symbol stay, and those of the table come after them.
        self.assertEqual(symbol['2']['can_be'], ['TIM4_CH1', 'USART1_TX', 'I2C1_SCL'])
        answer = self.use('set_symbol_pins_from_table', part='MCU')
        self.assertEqual(answer['not_on_symbol'], ['9'])

    def test_a_clear_type_and_what_the_user_changed_in_the_symbol_stay(self):
        self.add_symbol()
        self.call('PUT', 'part/pins', data={'pins': [{'pin': '2', 'functions': ['SPI1_SCK']}]}, id='MCU')
        self.save([{'pin': '1', 'type': 'power_in'}, {'pin': '2', 'functions': ['USART1_TX']}, {'pin': '3'}])
        reply = self.post('part/pin-table/to-symbol', id='MCU')
        self.assertEqual((reply['changed'], reply['kept']), (0, [{'pin': '2', 'field': 'functions'}]))
        symbol = {pin['number']: pin for pin in self.get('part/pins', id='MCU')['pins']}
        self.assertEqual((symbol['1']['type'], symbol['2']['can_be']), ('bidirectional', ['SPI1_SCK']))

    def test_a_table_that_does_not_know_a_type_does_not_make_the_symbol_vaguer(self):
        self.add_symbol(kind='passive')
        self.save([{'pin': '2', 'name': 'PB6', 'type': 'unspecified'}])
        _project, path = self.plan_path()
        self.assertEqual({pin['number']: pin['type'] for pin in self.get(path)['pins']}['2'], 'passive')
        self.assertEqual(self.post('part/pin-table/to-symbol', id='MCU')['changed'], 0)

    def test_the_symbol_keeps_its_functions_up_to_the_limit(self):
        self.add_symbol(alternates={'PB6': [f'OLD{index}' for index in range(40)]})
        self.save([{'pin': '2', 'functions': [f'NEW{index}' for index in range(30)]}])
        reply = self.post('part/pin-table/to-symbol', id='MCU')
        self.assertEqual((reply['changed'], reply['cut']), (1, ['2']))
        self.assertIn('too many functions', reply['message'])
        can_be = {pin['number']: pin for pin in self.get('part/pins', id='MCU')['pins']}['2']['can_be']
        self.assertEqual((len(can_be), can_be[0], can_be[-1]), (60, 'OLD0', 'NEW19'))
        # Nothing new, nothing changed.
        self.save([{'pin': '2', 'functions': ['old0']}])
        self.assertEqual(self.post('part/pin-table/to-symbol', id='MCU')['changed'], 0)

    def test_a_change_to_a_pin_that_the_file_renamed_no_longer_holds_it_back(self):
        self.add_symbol()
        self.call('PUT', 'part/pins', data={'pins': [{'pin': '2', 'functions': ['SPI1_SCK']}]}, id='MCU')
        renamed = chip_symbol('MCU', ['VCC', 'PB6/SCL', *NAMES[2:]])
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(renamed), 'chip.kicad_sym')]}, id='MCU')
        self.save([{'pin': '2', 'functions': ['USART1_TX']}])
        reply = self.post('part/pin-table/to-symbol', id='MCU')
        self.assertEqual((reply['changed'], reply['kept']), (1, []))

    def test_a_function_with_a_comma_is_refused(self):
        self.assertIn('comma', self.save([{'pin': '1', 'functions': ['ADC1_INP14,INN13']}], 400)['error'])

    def test_a_table_pin_goes_into_a_symbol_pin_of_another_case(self):
        content = chip_symbol('MCU', NAMES).replace(b'(number "1"', b'(number "A1"')
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(content), 'chip.kicad_sym')]}, id='MCU')
        self.save([{'pin': 'a1', 'functions': ['TIM2_CH1']}])
        reply = self.post('part/pin-table/to-symbol', id='MCU')
        self.assertEqual((reply['changed'], reply['not_on_symbol']), (1, []))

    def test_pin_numbers_match_in_any_case(self):
        pins = [{'number': 'A1', 'name': 'PA0', 'type': 'passive', 'can_be': [], 'places': []}]
        [pin] = with_table(pins, [{'pin': 'a1', 'name': '', 'type': 'bidirectional', 'functions': ['TIM2_CH1']}])
        self.assertEqual((pin['can_be'], pin['type']), (['TIM2_CH1'], 'bidirectional'))

    def test_a_deleted_part_takes_its_table(self):
        self.save(TABLE)
        self.delete('part', id='MCU')
        self.assertEqual(self.rows('SELECT COUNT(*) AS n FROM part_pins'), [{'n': 0}])

    def test_the_tools_are_listed(self):
        tools = self.tools()
        for name in ('get_pin_table', 'set_pin_table', 'set_symbol_pins_from_table'):
            self.assertIn(name, tools)


class CompanionNoteTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('CAN1')

    def test_a_note_says_how_to_choose_a_companion(self):
        note = 'Size it for the regulator that makes 5 V.\nAt least what its datasheet asks for.'
        form = {'type': 'Capacitors', 'value': '22uF', 'purpose': 'Bulk, on the 5 V rail', 'note': note + '  '}
        self.post('part/companions', form, id='CAN1')
        [row] = self.get('part/data', id='CAN1')['companions']
        self.assertEqual(row['note'], note)
        [told] = self.use('get_companion_parts', part='CAN1')['companions']
        self.assertEqual(told['how_to_choose'], note)
        refused = self.post('part/companions', {**form, 'note': 'x' * 2001}, 400, id='CAN1')
        self.assertIn('at most 2,000', refused['error'])

    def test_an_agent_adds_a_note(self):
        rows = [{'type': 'Capacitors', 'value': '22uF', 'purpose': 'Bulk', 'note': 'Depends on the regulator.'}]
        self.use('set_companion_parts', part='CAN1', companions=[{**rows[0], 'source': 'Figure 2-1', 'page': 9}])
        [row] = self.get('part/data', id='CAN1')['companions']
        self.assertEqual(row['note'], 'Depends on the regulator.')

    def test_a_project_used_as_a_part_has_notes_too(self):
        project = self.post('projects', {'name': 'Module'})['id']
        rows = [{'type': 'Capacitors', 'value': '10uF', 'purpose': 'Input', 'note': 'Low ESR.'}]
        self.use('add_project_companions', project_id=project, companions=rows)
        [row] = self.get(f'projects/{project}/own-companions')['companions']
        self.assertEqual((row['note'], row['form']['note']), ('Low ESR.', 'Low ESR.'))


class DataOnlyImportTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R1', **RESISTOR)
        self.add_part('U1', quantity=3, description='IC MCU', location='Box 2')
        self.call('PUT', 'part/pin-table', data={'pins': TABLE}, id='U1')
        companion = {'type': 'Capacitors', 'value': '100nF', 'purpose': 'Decoupling', 'note': 'One per VDD pin.'}
        self.post('part/companions', companion, id='U1')

    def export(self):
        response = self.client.post('/api/exchange/export', json={'ids': ['U1']}, headers={'X-Inventory': '1'})
        self.assertEqual(response.status_code, 200)
        return response.get_data()

    def send(self, path, content, status=None, choices=None):
        files = {'file': (io.BytesIO(content), 'parts.json')}
        if choices is not None:
            files['choices'] = json.dumps(choices)
        return self.call('POST', f'exchange/{path}', status, files=files)

    def test_the_file_carries_the_table_and_the_note(self):
        content = self.export()
        data = json.loads(content)
        [part] = data['parts']
        self.assertEqual([row['pin'] for row in part['part_pins']], ['1', '2', '3', '4'])
        self.assertEqual(part['part_companions'][0]['note'], 'One per VDD pin.')
        self.database = self.folder / 'other.sqlite3'
        self.restart()
        self.send('import', content, choices={})
        self.assertEqual(len(self.get('part/pin-table', id='U1')['pins']), 4)
        self.assertEqual(self.get('part/data', id='U1')['companions'][0]['note'], 'One per VDD pin.')

    def test_only_the_datasheet_data_of_the_file_is_taken(self):
        content = self.export()
        # Mine has another description, place, stock, pin table and companion by now.
        self.call(
            'PUT',
            'part',
            data={'id': 'U1', 'component_type': 'Others', 'description': 'Mine', 'location': 'Shelf', 'quantity': '7'},
            id='U1',
        )
        self.call('PUT', 'part/pin-table', data={'pins': [{'pin': '1', 'name': 'WRONG'}]}, id='U1')
        self.post('part/companions', {'type': 'Resistors', 'value': '10k', 'purpose': 'Wrong'}, id='U1')
        [reviewed] = self.send('review', content)['parts']
        self.assertIn('Pin table', [row['field'] for row in reviewed['differences']])
        self.send('import', content, choices={'U1': {'action': 'data', 'stock': 'replace'}})
        part = self.part('U1')
        self.assertEqual((part['description'], part['location'], part['quantity']), ('Mine', 'Shelf', 7))
        self.assertEqual([pin['name'] for pin in self.get('part/pin-table', id='U1')['pins']][0], 'VDD')
        companions = self.get('part/data', id='U1')['companions']
        self.assertEqual([row['purpose'] for row in companions], ['Decoupling'])

    def test_a_file_without_a_table_leaves_mine(self):
        data = json.loads(self.export())
        del data['parts'][0]['part_pins']
        data['parts'][0]['part_companions'] = []
        self.call(
            'PUT',
            'part',
            data={'id': 'U1', 'component_type': 'Others', 'description': 'Mine', 'quantity': '3'},
            id='U1',
        )
        self.send('import', json.dumps(data).encode(), choices={'U1': {'action': 'data'}})
        self.assertEqual(len(self.get('part/pin-table', id='U1')['pins']), 4)
        # An empty list is a table without rows.
        self.assertEqual(self.get('part/data', id='U1')['companions'], [])

    def test_a_file_without_a_table_is_no_conflict_and_replacing_keeps_mine(self):
        data = json.loads(self.export())
        del data['parts'][0]['part_pins']
        [reviewed] = self.send('review', json.dumps(data).encode())['parts']
        self.assertEqual(reviewed['status'], 'same')
        self.send('import', json.dumps(data).encode(), choices={'U1': {'action': 'replace', 'stock': 'keep'}})
        self.assertEqual(len(self.get('part/pin-table', id='U1')['pins']), 4)

    def test_a_file_has_at_most_as_many_pins_as_a_table(self):
        data = json.loads(self.export())
        data['parts'][0]['part_pins'] = [{'pin': str(number), 'name': 'P'} for number in range(1, 1100)]
        self.database = self.folder / 'other.sqlite3'
        self.restart()
        self.send('import', json.dumps(data).encode(), choices={})
        self.assertEqual(len(self.get('part/pin-table', id='U1')['pins']), 1000)

    def test_a_new_part_cannot_take_only_the_data(self):
        content = self.export()
        self.database = self.folder / 'other.sqlite3'
        self.restart()
        reply = self.send('import', content, 400, choices={'U1': {'action': 'data'}})
        self.assertIn('can only be added or skipped', reply['error'])

    def test_broken_pins_of_a_file_are_left_out(self):
        data = json.loads(self.export())
        pins = data['parts'][0]['part_pins']
        pins.append({**pins[0]})
        pins.append({'pin': '', 'name': 'x'})
        pins.append({'pin': '9', 'type': 'nonsense'})
        pins.append({'pin': '8', 'functions': 'not json', 'page': -3, 'agent': 'A' * 300})
        pins.append({'pin': '7', 'functions': 5})
        data['parts'][0]['part_companions'][0]['note'] = None
        self.database = self.folder / 'other.sqlite3'
        self.restart()
        self.send('import', json.dumps(data).encode(), choices={})
        table = self.get('part/pin-table', id='U1')
        self.assertEqual([pin['pin'] for pin in table['pins']], ['1', '2', '3', '4', '8', '7'])
        self.assertEqual(self.get('part/data', id='U1')['companions'][0]['note'], '')
        self.assertEqual((table['pins'][4]['functions'], table['pins'][4]['page']), ([], None))
