"""Searching by value, minimum stock, and changing parts from the list."""

import csv
import io
import unittest

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory.values import read_value, split_search


class ValueTests(unittest.TestCase):
    def test_values_are_read_in_any_common_spelling(self):
        for text, column, value in (
            ('100nF 0.1uF .1UF 0,1µF 0.1μF 100000pF', 'capacitance_pf', '100000'),
            ('100n', 'capacitance_pf', '100000'),
            ('2n2 2.2nF', 'capacitance_pf', '2200'),
            ('4k7 4.7k 4.7K 4700ohm 4.7kΩ 4.7kOhms', 'resistance_ohm', '4700'),
            ('4R7 4.7Ω', 'resistance_ohm', '4.7'),
            ('1M 1MΩ 1000k', 'resistance_ohm', '1000000'),
            ('10mohm', 'resistance_ohm', '0.01'),
            ('10uH 10u', 'inductance_nh', '10000'),
            ('3V3 3.3V', 'voltage_v', '3.3'),
            ('250mW 0.25W', 'power_w', '0.25'),
            ('500mA 0.5A', 'current_a', '0.5'),
            ('1% ±1%', 'tolerance_percent', '1'),
        ):
            for word in split_search(text):
                with self.subTest(word=word):
                    self.assertEqual(read_value(word)[column], value)

    def test_other_words_are_not_values(self):
        for word in ('0603', 'stm32', 'LM358', '1m', 'A3', 'k', '%', '1.2.3k', 'RC0603FR-0710KL'):
            with self.subTest(word=word):
                self.assertEqual(read_value(word), {})

    def test_number_and_unit_stay_together(self):
        self.assertEqual(split_search('cap 100 nF 0603'), ['cap', '100nF', '0603'])
        self.assertEqual(split_search('10 kΩ'), ['10kohm'])
        self.assertEqual(split_search('drawer 2 A'), ['drawer', '2', 'A'])


class PartsListTests(AppTestCase):
    def add(self, part_id, quantity=1, **fields):
        self.add_part(part_id, **{'quantity': quantity, 'description': part_id, **fields})

    def add_resistor(self, part_id, value, **fields):
        self.add(part_id, **{**RESISTOR, 'resistance_ohm': value, **fields})

    def add_capacitor(self, part_id, value, unit, **fields):
        self.add(part_id, **{**CAPACITOR, 'capacitance': value, 'capacitance_unit': unit, **fields})

    def stored(self, column):
        return {row['id']: row[column] for row in self.rows(f'SELECT id, {column} FROM components')}

    def change(self, ids, status=None, **data):
        return self.post('parts/change', {'ids': ids, **data}, status)

    def test_search_box_finds_values_and_text(self):
        self.add_capacitor('CAP', '0.1', 'uF', description='CAP CER 0.1UF')
        self.add_capacitor('BIG', '10', 'uF')
        self.add_resistor('R47', '4700')
        self.add_resistor('R110', '110k', description='RES 110K OHM')
        self.add_resistor('R10', '10k', location='Box 2A')
        self.add('MODULE', description='BOARD WITH 10K POT, 5V')
        for query, expected in (
            ('100nF', ['CAP']),
            ('100 nf', ['CAP']),
            ('.1uF 50V', ['CAP']),
            ('.1uF 25V', []),
            ('4k7', ['R47']),
            ('4700', ['R47']),
            ('R47', ['R47']),
            ('10k', ['MODULE', 'R10']),
            ('resistor 10kΩ 0603', ['R10']),
            ('capacitors x7r 10uF', ['BIG']),
            ('5V', ['MODULE']),
            ('box 2A', ['R10']),
        ):
            with self.subTest(query=query):
                self.assertCountEqual(self.listed(q=query), expected)

    def test_typing_mistakes_lead_to_the_closest_match(self):
        self.add('SS14', description='DIODE SCHOTTKY 40V 1A SMA', location='Drawer B2')
        self.add('STM32F103C8T6', description='IC MCU')
        self.add_resistor('R10', '10k')
        for query, expected in (
            ('schotky', 'SCHOTTKY'),
            ('shottky drawer', 'SCHOTTKY drawer'),
            ('STM32F130C8', 'STM32F103C8T6'),
            ('schottky', ''),
            ('zzzzzz', ''),
            # Other values and sizes are other parts.
            ('11k', ''),
            ('0604', ''),
            # Each word is right, but no part has both.
            ('schottky mcu', ''),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.get('parts', q=query)['suggestion'], expected)
        self.assertEqual(self.get('parts', q='schotky', component_type='Resistors')['suggestion'], '')

    def test_values_sort_by_type_and_size(self):
        self.add_resistor('R1', '1M')
        self.add_resistor('R2', '0.1')
        self.add_resistor('R3', '47')
        self.add_capacitor('C1', '1', 'uF')
        self.add_capacitor('C2', '4.7', 'nF')
        self.add('X', description='A board')
        parts = sorted(self.get('parts')['parts'], key=lambda part: part['value_key'])
        self.assertEqual([part['id'] for part in parts], ['X', 'C2', 'C1', 'R2', 'R3', 'R1'])

    def export(self, **query):
        response = self.client.get('/api/parts/export', query_string=query)
        self.assertEqual(response.mimetype, 'text/csv')
        self.assertIn('parts.csv', response.headers['Content-Disposition'])
        text = response.get_data().decode('utf-8-sig')
        return list(csv.reader(io.StringIO(text), delimiter=query.get('separator', ',')))

    def test_listed_parts_are_downloaded_as_a_spreadsheet(self):
        self.add_resistor('R10', '10k', location='Box; 2', minimum_quantity='5', category='Resistors › Chip')
        self.add('=1+1', description='-5V, "reg"')
        titles, *rows = self.export()
        self.assertEqual(len(rows), 2)
        parts = {row[0]: dict(zip(titles, row, strict=True)) for row in rows}
        self.assertEqual(parts["'=1+1"]['Description'], '\'-5V, "reg"')
        resistor = parts['R10']
        self.assertEqual((resistor['Resistance'], resistor['Stock'], resistor['Minimum stock']), ('10 kΩ', '1', '5'))
        self.assertEqual((resistor['Location'], resistor['Category']), ('Box; 2', 'Resistors › Chip'))
        self.assertEqual([row[0] for row in self.export(q='10k', separator=';')[1:]], ['R10'])
        self.assertEqual([row[0] for row in self.export(group='Resistors - Chip')[1:]], ['R10'])
        self.refused('GET', 'parts/export', resistance_ohm='x')

    def test_parts_below_their_minimum_are_marked_and_listed(self):
        self.add('LOW', 4, minimum_quantity='5')
        self.add('ENOUGH', 5, minimum_quantity=5)
        self.add('NONE-SET', 0)
        self.add('ZERO', 0, minimum_quantity='0')
        self.assertEqual(self.listed(stock='low'), ['LOW'])
        self.assertEqual([part['id'] for part in self.get('parts')['parts'] if part['is_low']], ['LOW'])
        self.assertEqual(self.overview()['counts']['low'], 1)
        self.assertEqual(self.stored('minimum_quantity'), {'LOW': 5, 'ENOUGH': 5, 'NONE-SET': None, 'ZERO': None})
        self.assertEqual(self.get('part', id='LOW')['form']['minimum_quantity'], '5')
        for wrong in ('-1', 'x', '1.5', '9999999'):
            data = {'id': 'NEW', 'component_type': 'Others', 'description': 'x', 'quantity': '1'}
            error = self.refused('POST', 'parts', {**data, 'minimum_quantity': wrong})
            self.assertIn('Minimum stock must be', error)

    def test_stock_changes_by_a_number_of_pieces_only(self):
        self.add('A/1', 4)
        self.refused('POST', 'part/stock', {'quantity': 9}, id='A/1')
        self.assertEqual(self.stored('quantity'), {'A/1': 4})
        self.assertEqual(self.post('part/stock', {'delta': 246}, id='A/1')['quantity'], 250)
        for wrong in ('0', '', 'x', 1.5, None, True, '99999999999999999999', 99999999999999999999):
            with self.subTest(delta=wrong):
                self.assertIn('whole number', self.refused('POST', 'part/stock', {'delta': wrong}, id='A/1'))
        self.refused('POST', 'part/stock', {'delta': 1}, 404, id='X')

    def test_several_parts_are_changed_together(self):
        for part_id in ('A', 'B/2', 'C'):
            self.add(part_id)
        both = ['A', 'B/2', 'GONE']
        reply = self.change(both, action='location', value='D1')
        self.assertEqual(reply['message'], 'The storage location of 2 parts was changed.')
        self.assertEqual(self.stored('location'), {'A': 'D1', 'B/2': 'D1', 'C': None})
        self.change(both, action='category', value='ICs › Timers')
        self.assertEqual(self.stored('category'), {'A': 'ICs - Timers', 'B/2': 'ICs - Timers', 'C': None})
        self.change(both, action='minimum_quantity', value=9)
        self.assertEqual(self.stored('minimum_quantity'), {'A': 9, 'B/2': 9, 'C': None})
        self.assertIn('was removed', self.change(['A'], action='location', value=' ')['message'])
        self.assertEqual(self.stored('location'), {'A': None, 'B/2': 'D1', 'C': None})
        self.assertIn('added to the refill list', self.change(both, action='refill')['message'])
        self.assertIn('added to the KiCad library', self.change(both, action='library')['message'])
        counts = self.overview()['counts']
        self.assertEqual((counts['refill'], counts['library']), (2, 2))

    def test_wrong_changes_are_refused(self):
        self.add('A')
        before = self.rows('SELECT * FROM components')
        for ids, data, message in (
            ([], {'action': 'delete'}, 'Tick at least one part'),
            ('A', {'action': 'delete'}, 'Tick at least one part'),
            (['A'], {'action': 'quantity', 'value': '7'}, 'Choose what to change'),
            (['A'], {}, 'Choose what to change'),
            (['A'], {'action': {'x': 1}}, 'Choose what to change'),
            (['A'], {'action': 'minimum_quantity', 'value': '-3'}, 'Minimum stock must be'),
        ):
            with self.subTest(data=data):
                self.assertIn(message, self.change(ids, 400, **data)['error'])
        self.assertEqual(self.rows('SELECT * FROM components'), before)

    def test_deleting_several_parts_can_be_undone(self):
        everything = [f'P{number}' for number in range(21)]
        for part_id in everything:
            self.add(part_id, minimum_quantity='3')
        self.assertIn('at most 20 parts', self.change(everything, 400, action='delete')['error'])
        self.assertEqual(len(self.stored('id')), 21)
        reply = self.change(everything[:20], action='delete')
        self.assertEqual((reply['message'], len(reply['deleted'])), ('20 parts were deleted.', 20))
        self.assertEqual(list(self.stored('id')), ['P20'])
        self.add('P0')
        reply = self.post('deleted/restore', {'ids': reply['deleted']})
        self.assertIn('19 parts were restored.', reply['message'])
        self.assertIn('P0 was not restored', reply['message'])
        self.assertTrue(reply['is_problem'])
        self.assertEqual(len(self.stored('id')), 21)
        self.assertEqual(self.stored('minimum_quantity')['P1'], 3)


class PlaceFilterTests(AppTestCase):
    def test_a_place_is_matched_exactly(self):
        self.add_part('A', location='Drawer A1')
        self.add_part('B', location='Drawer A10')
        self.assertEqual(self.listed(place='drawer a1'), ['A'])
        self.assertEqual(self.listed(location='Drawer A1'), ['A', 'B'])
        self.assertIn(['Storage location', 'Drawer A1'], self.get('parts', place='Drawer A1')['filters'])

    def test_a_number_too_large_to_work_with_is_refused(self):
        self.assertEqual(
            self.get('parts', resistance_ohm='9e999999k')['errors'], ['Resistance must be a valid number.']
        )


if __name__ == '__main__':
    unittest.main()
