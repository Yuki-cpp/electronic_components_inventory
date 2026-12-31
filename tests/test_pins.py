"""The pin planner: the pins of a symbol, what each does in a project, and what is wrong with that."""

import io
import unittest

from helpers import RESISTOR
from made_up_cad import FONT, chip_symbol
from test_agents import AgentTestCase

from component_inventory import kicad_preview

NAMES = ['VCC', 'PB6', 'PB7', '~{RESET}', 'PB8/SCL', 'GND', 'GND', 'PA1']
ALTERNATES = {'PB6': ['I2C1_SCL', 'TIM4_CH1'], 'PB7': ['I2C1_SDA'], 'PB8/SCL': ['I2C1_SCL']}


def pin(number, name='A', kind='input', at='0 0 0', extra=''):
    return f'(pin {kind} line (at {at}) (length 2.54) {extra} (name "{name}" {FONT}) (number "{number}" {FONT}))'


def symbol(content):
    return f'(kicad_symbol_lib (version 20241209) (symbol "X" {content}))'.encode()


class SymbolPinTests(unittest.TestCase):
    def test_pins_have_their_names_places_and_functions(self):
        pins = kicad_preview.read_pins(chip_symbol('CHIP', NAMES, ALTERNATES))
        self.assertEqual([entry['number'] for entry in pins], [str(number + 1) for number in range(8)])
        self.assertEqual(pins[3]['name'], 'RESET')
        self.assertEqual(pins[1]['can_be'], ['I2C1_SCL', 'TIM4_CH1'])
        self.assertEqual(pins[4]['can_be'], ['I2C1_SCL', 'PB8', 'SCL'])
        (first,), (last,) = pins[0]['places'], pins[7]['places']
        self.assertEqual((first['side'], first['tip'][0], first['end'][0]), ('left', -15.24, -12.7))
        self.assertEqual((last['side'], last['tip'][0], last['end'][0]), ('right', 15.24, 12.7))
        # Symbols count upwards, and screens downwards.
        self.assertLess(first['tip'][1], 0)

    def test_units_hidden_pins_and_odd_numbers(self):
        pins = kicad_preview.read_pins(
            symbol(
                f'(symbol "X_0_1" {pin("9", at="0 5 270")})'
                f' (symbol "X_1_1" {pin("A10")} {pin("A2", "~", at="0 0 90")} {pin("")})'
                f' (symbol "X_2_1" {pin("3", "GND", "power_in", extra="hide")}) (symbol "X_1_2" {pin("77")})'
            )
        )
        self.assertEqual([entry['number'] for entry in pins], ['3', '9', 'A2', 'A10'])
        hidden, shared, unnamed, _other = pins
        self.assertEqual((hidden['places'], hidden['type']), ([], 'power_in'))
        # What belongs to every unit is drawn on each.
        self.assertEqual([(place['view'], place['side']) for place in shared['places']], [(0, 'top'), (1, 'top')])
        self.assertEqual((unnamed['name'], unnamed['places'][0]['side']), ('', 'bottom'))


class PinPlanTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('MCU')
        self.add_symbol('MCU', chip_symbol('MCU', NAMES, ALTERNATES))
        self.add_part('BARE')
        self.add_part('R1', **RESISTOR)
        self.project = self.post('projects', {'name': 'Board'})['id']
        parts = [{'component_id': 'BARE', 'quantity': 1}, {'component_id': 'MCU', 'quantity': 2}]
        parts.append({'component_id': 'R1', 'quantity': 1})
        _bare, self.mcu, self.resistor = self.post(f'projects/{self.project}/parts', {'parts': parts})['ids']

    def add_symbol(self, part, content):
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(content), 'chip.kicad_sym')]}, id=part)

    def path(self, line=None, project=None):
        return f'projects/{project or self.project}/pins/{line or self.mcu}'

    def plan(self, line=None, status=None, piece=1, **pins):
        """Set functions by the number of the pin, given as p1 for pin 1."""
        rows = [{'pin': name[1:], 'functions': functions} for name, functions in pins.items()]
        return self.call('PUT', self.path(line), status, {'piece': piece, 'pins': rows})

    def functions(self, line=None, piece=1, project=None):
        pins = self.get(self.path(line, project), piece=piece)['pins']
        return {entry['number']: entry['functions'] for entry in pins if entry['functions']}

    def chips(self):
        return self.get(f'projects/{self.project}/pins')['chips']

    def warnings(self, reply):
        return [row['text'] for row in reply['checks'] if row['is_warning']]

    def test_chips_are_listed_without_resistors(self):
        self.assertEqual([(chip['part_number'], chip['pins']) for chip in self.chips()], [('MCU', 8), ('BARE', 0)])
        self.assertFalse(self.chips()[1]['has_symbol'])
        self.assertEqual(self.get(self.path(self.chips()[1]['line_id']))['pins'], [])

    def test_a_pin_that_is_used_twice_is_saved_with_a_warning(self):
        self.assertEqual(self.plan(p8=['Red LED'])['checks'], [])
        reply = self.plan(p8=['Red LED', ' Button ', 'red led', ''])
        self.assertEqual(self.functions(), {'8': ['Red LED', 'Button']})
        self.assertEqual(self.warnings(reply), ['PA1 (pin 8) is used twice: Red LED, Button.'])
        self.assertEqual((self.chips()[0]['planned'], self.chips()[0]['warnings']), (1, 1))
        self.plan(p8=[])
        self.assertEqual((self.functions(), self.chips()[0]['warnings']), ({}, 0))

    def test_a_function_that_the_pin_does_not_have(self):
        reply = self.plan(p3=['i2c1_scl'], p8=['Something else'])
        expected = 'PB7 (pin 3) cannot be i2c1_scl. The symbol has that on PB6, PB8/SCL.'
        self.assertEqual(self.warnings(reply), [expected])
        self.assertEqual(self.warnings(self.plan(p3=['I2C1_SDA'], p2=['I2C1_SCL'])), [])

    def test_the_same_function_on_two_pins_is_only_worth_knowing(self):
        reply = self.plan(p2=['Buzzer'], p3=['buzzer'])
        self.assertEqual(self.warnings(reply), [])
        self.assertEqual([row['pins'] for row in reply['checks']], [['2', '3']])

    def test_supply_pins_may_share_a_function_and_others_stay_free(self):
        kinds = pin('1', 'GND', 'power_in') + pin('2', 'GND', 'power_in') + pin('3', 'NC', 'no_connect')
        self.add_symbol('MCU', symbol(f'(symbol "X_1_1" {kinds})'))
        reply = self.plan(p1=['Ground'], p2=['Ground'], p3=['LED'])
        self.assertEqual([row['text'] for row in reply['checks']], ['NC (pin 3) must not be connected.'])

    def test_each_piece_has_a_plan_of_its_own(self):
        self.plan(p8=['LED'])
        self.plan(piece=2, p8=['LED', 'Fan'])
        self.assertEqual((self.functions(), self.functions(piece=2)), ({'8': ['LED']}, {'8': ['LED', 'Fan']}))
        self.assertEqual((self.chips()[0]['planned'], self.chips()[0]['warnings']), (2, 1))
        # With fewer pieces, the plan of the second one no longer counts, but it is kept.
        line = f'projects/{self.project}/parts/{self.mcu}'
        self.call('PATCH', line, data={'quantity': 1})
        self.assertEqual((self.chips()[0]['planned'], self.chips()[0]['warnings']), (1, 0))
        self.plan(status=400, piece=2, p8=['LED'])
        self.get(self.path(), 400, piece=2)
        self.call('PATCH', line, data={'quantity': 2})
        self.assertEqual(self.functions(piece=2), {'8': ['LED', 'Fan']})

    def test_another_symbol_shows_what_no_longer_fits(self):
        self.plan(p2=['I2C1_SCL'], p8=['LED'])
        self.add_symbol('MCU', chip_symbol('MCU', ['VCC', 'PA5', 'GND']))
        reply = self.get(self.path())
        self.assertEqual(
            self.warnings(reply),
            ['Pin 2 was PB6 when you planned it, and is PA5 now.', 'PA1 (pin 8) is not on the symbol any more.'],
        )
        self.assertTrue(next(entry for entry in reply['pins'] if entry['number'] == '8')['is_missing'])
        # Saving a pin again says that it is right, and one that is gone can still be freed.
        self.assertEqual(self.warnings(self.plan(p2=['I2C1_SCL'], p8=[])), [])

    def test_the_plan_stays_when_the_symbol_is_deleted(self):
        self.plan(p8=['LED'])
        self.delete('part/files', id='MCU', kind='symbol')
        reply = self.get(self.path())
        self.assertEqual((reply['views'], self.functions(), reply['checks']), ([], {'8': ['LED']}, []))

    def test_what_cannot_be_saved(self):
        self.assertIn('no pin 99', self.plan(status=400, p8=['LED'], p99=['LED'])['error'])
        self.assertEqual(self.functions(), {})
        self.plan(status=400, p8=['x' * 61])
        self.plan(status=400, p8=[str(number) for number in range(11)])
        self.plan(status=400)
        self.plan(status=400, line=self.chips()[1]['line_id'], p1=['LED'])
        self.plan(status=404, line=999, p1=['LED'])
        self.refused('PUT', self.path(), {'pins': [{'pin': '1', 'functions': 'LED'}]})

    def test_undo_a_copy_and_a_deletion(self):
        self.plan(p2=['I2C1_SCL'])
        self.plan(piece=2, p8=['LED', 'Fan'])
        copied = self.post(f'projects/{self.project}/copy')['id']
        line = next(chip for chip in self.get(f'projects/{copied}/pins')['chips'] if chip['part_number'] == 'MCU')
        self.assertEqual(self.functions(line['line_id'], 2, copied), {'8': ['LED', 'Fan']})
        removed = self.delete(f'projects/{self.project}/parts/{self.mcu}')
        self.assertEqual(self.rows('SELECT * FROM project_pins WHERE line_id = ?', self.mcu), [])
        restore = removed['restore']
        restore['pins'] += [None, {'piece': 'x'}, {'piece': 1, 'pin': 5, 'pin_name': '', 'function': 'A'}]
        parts = [{'component_id': 'MCU', 'quantity': 2, 'restore': restore}]
        (again,) = self.post(f'projects/{self.project}/parts', {'parts': parts})['ids']
        self.assertEqual(
            (self.functions(again), self.functions(again, 2)), ({'2': ['I2C1_SCL']}, {'8': ['LED', 'Fan']})
        )

    def test_agents_read_and_change_the_plan(self):
        listed = self.use('get_pin_plan', project_id=self.project)['chips']
        self.assertEqual([chip['part_number'] for chip in listed], ['MCU', 'BARE'])
        # A pin by its name, and one by its number.
        rows = [{'pin': 'pb6', 'functions': ['I2C1_SCL']}, {'pin': '8', 'functions': ['LED', 'Fan']}]
        reply = self.use('set_pin_functions', project_id=self.project, line_id=self.mcu, pins=rows)
        self.assertEqual([row['is_warning'] for row in reply['checks']], [True])
        shown = self.use('get_pin_plan', project_id=self.project, line_id=self.mcu)
        self.assertEqual(shown['pins'][1]['functions'], ['I2C1_SCL'])
        self.assertNotIn('places', shown['pins'][1])
        rows = [{'pin': 'GND', 'functions': ['Ground']}]
        problem = self.use_wrongly('set_pin_functions', project_id=self.project, line_id=self.mcu, pins=rows)
        self.assertIn('6, 7', problem)


if __name__ == '__main__':
    unittest.main()
