"""The calculators that choose from the values in stock."""

import sqlite3
import unittest
from contextlib import closing

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory.calculators import read_amount, show

DIVIDER = {'vin': '5', 'vout': '3.3', 'min': '1k', 'max': '100k'}
LED = {'supply': '5', 'forward': '2', 'current': '20m', 'count': '1'}
FILTER = {'frequency': '1k', 'min': '1k', 'max': '100k'}
FEEDBACK = {'vref': '0.8', 'vout': '3.3', 'min': '1k', 'max': '100k'}


class CalculatorTests(AppTestCase):
    def add_resistors(self, *values, **fields):
        for value in values:
            self.add_part(f'R{value}', **{**RESISTOR, 'resistance_ohm': value, **fields})

    def forget(self, part_id, column):
        """Leave out a specification that the form asks for, as in parts from elsewhere."""
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(f'UPDATE components SET {column} = NULL WHERE id = ?', (part_id,))

    def calculate(self, kind, defaults, **fields):
        return self.get(f'calculators/{kind}', **{**defaults, **fields})

    def choices(self, kind, defaults, **fields):
        """Return the values of each result, best first."""
        results = self.calculate(kind, defaults, **fields)['results']
        return [[branch['text'] for branch in result['branches']] for result in results]

    def test_divider(self):
        self.add_resistors('1k', '4.7k', '9.1k', '10k')
        reply = self.calculate('divider', DIVIDER)
        best = reply['results'][0]
        self.assertEqual([branch['text'] for branch in best['branches']], ['4.7 kΩ', '9.1 kΩ'])
        self.assertEqual(best['output'], '3.297 V')
        self.assertAlmostEqual(best['error'], -0.0878, 3)
        self.assertEqual(best['range'], ['3.275 V', '3.319 V'])
        self.assertIn(['Current through both', '362.3 μA'], best['details'])
        self.assertEqual(best['branches'][0]['pieces'][0]['parts'][0]['id'], 'R4.7k')
        errors = [round(abs(result['error']), 1) for result in reply['results']]
        self.assertEqual(errors, sorted(errors))
        # Nothing standard is better than what is there.
        self.assertIsNone(reply['better'])

    def test_the_total_of_a_divider_stays_within_the_limits(self):
        self.add_resistors('100', '1k', '10k')
        self.assertIn(['100 Ω', '100 Ω'], self.choices('divider', DIVIDER, vout='2.5', min='1'))
        self.assertEqual(
            self.choices('divider', DIVIDER, vout='2.5', min='2k', max='20k'), [['1 kΩ', '1 kΩ'], ['10 kΩ', '10 kΩ']]
        )

    def test_a_part_is_only_used_as_often_as_there_are_pieces(self):
        self.add_resistors('10k', quantity=1)
        self.assertEqual(self.choices('divider', DIVIDER, vout='2.5'), [])
        self.assertEqual(self.choices('led', LED, current='0.1m', pairs='1'), [])
        # Pieces of another part with the same value count too.
        self.add_part('OTHER', **{**RESISTOR, 'quantity': 1})
        self.assertEqual(self.choices('divider', DIVIDER, vout='2.5'), [['10 kΩ', '10 kΩ']])
        self.add_resistors('1k', quantity=0)
        self.assertEqual(self.choices('divider', DIVIDER, vout='2.5'), [['10 kΩ', '10 kΩ']])

    def test_two_resistors_in_place_of_one(self):
        self.add_resistors('1k', '2.2k', '10k')
        self.assertNotEqual(self.choices('feedback', FEEDBACK)[0], ['10 kΩ', '1 kΩ + 2.2 kΩ'])
        best = self.calculate('feedback', FEEDBACK, pairs='1')['results'][0]
        self.assertEqual(best['output'], '3.3 V')
        self.assertEqual([branch['text'] for branch in best['branches']], ['10 kΩ', '1 kΩ + 2.2 kΩ'])
        self.assertEqual(len(best['branches'][1]['pieces']), 2)
        self.assertIn(['1 kΩ ∥ 1 kΩ'], self.choices('led', LED, current='6m', pairs='1'))

    def test_the_led_gets_no_more_current_than_wanted(self):
        self.add_resistors('120', '148', '150', '180')
        reply = self.calculate('led', LED)
        self.assertEqual([r['branches'][0]['text'] for r in reply['results']], ['150 Ω', '148 Ω', '180 Ω'])
        self.assertEqual(reply['results'][0]['output'], '20 mA')
        self.assertEqual(self.choices('led', LED, supply='11.5', count='4')[0], ['180 Ω'])

    def test_resistors_that_cannot_take_the_power_are_left_out(self):
        # 22 V across 1.1 kΩ makes 440 mW.
        self.add_resistors('1.1k')
        reply = self.calculate('led', LED, supply='24')
        self.assertEqual(reply['results'], [])
        self.assertIn('power', reply['problem'])
        self.assertEqual(
            reply['better']['values'], [{'name': 'R', 'text': '1.1 kΩ', 'power': '440 mW', 'search': None}]
        )
        self.add_part('UNKNOWN', **{**RESISTOR, 'resistance_ohm': '1.1k', 'quantity': 900})
        self.forget('UNKNOWN', 'power_w')
        [piece] = self.calculate('led', LED, supply='24')['results'][0]['branches'][0]['pieces']
        self.assertTrue(piece['is_unchecked'])
        self.assertEqual((piece['power'], [part['id'] for part in piece['parts']]), ('440 mW', ['UNKNOWN']))
        self.add_part('STRONG', **{**RESISTOR, 'resistance_ohm': '1.1k', 'power_w': '0.5'})
        [piece] = self.calculate('led', LED, supply='24')['results'][0]['branches'][0]['pieces']
        self.assertFalse(piece['is_unchecked'])
        self.assertEqual([part['id'] for part in piece['parts']], ['STRONG', 'UNKNOWN'])

    def test_two_resistors_share_the_power(self):
        self.add_resistors('2.2k', power_w='0.25')
        self.assertEqual(self.choices('led', LED, supply='24', pairs='1')[0], ['2.2 kΩ ∥ 2.2 kΩ'])

    def test_filter(self):
        self.add_resistors('1.6k', '16k')
        self.add_part('C10n', **{**CAPACITOR, 'capacitance': '10'})
        best = self.calculate('filter', FILTER)['results'][0]
        self.assertEqual([branch['text'] for branch in best['branches']], ['16 kΩ', '10 nF'])
        self.assertEqual((best['output'], best['details']), ('994.7 Hz', [['Time constant', '160 μs']]))
        self.assertIsNone(best['branches'][1]['pieces'][0]['power'])

    def test_a_filter_has_the_numbers_for_its_curve(self):
        self.add_resistors('16k', tolerance_percent='1')
        self.add_part('C10n', **{**CAPACITOR, 'capacitance': '10', 'tolerance_percent': '10'})
        reply = self.calculate('filter', FILTER)
        best = reply['results'][0]
        self.assertEqual(reply['target'], 1000)
        self.assertAlmostEqual(best['value'], 994.718, 3)
        # The highest cutoff is with the smallest parts.
        self.assertAlmostEqual(best['value_range'][0], 994.718 / 1.01 / 1.1, 2)
        self.assertAlmostEqual(best['value_range'][1], 994.718 / 0.99 / 0.9, 2)
        self.forget('C10n', 'tolerance_percent')
        self.assertIsNone(self.calculate('filter', FILTER)['results'][0]['value_range'])
        self.assertIsNone(self.calculate('filter', FILTER, frequency='')['target'])

    def test_feedback_with_the_reference_voltage_across_the_upper_resistor(self):
        # The example of the LM317: 1.25 V across 240 Ω, and 720 Ω below it for 5 V.
        self.add_resistors('240', '720')
        fields = {'vref': '1.25', 'vout': '5', 'min': '100', 'max': '270', 'reference': 'output'}
        best = self.calculate('feedback', fields)['results'][0]
        self.assertEqual([branch['text'] for branch in best['branches']], ['240 Ω', '720 Ω'])
        self.assertEqual(best['output'], '5 V')

    def test_the_size_can_be_chosen(self):
        self.add_resistors('4.7k', '9.1k')
        self.add_resistors('10k', size_code='0402')
        reply = self.calculate('divider', DIVIDER, vout='2.5', size='0402')
        self.assertEqual(reply['sizes'], ['0402', '0603'])
        self.assertEqual([[b['text'] for b in r['branches']] for r in reply['results']], [['10 kΩ', '10 kΩ']])
        self.assertIn('0805', self.calculate('divider', DIVIDER, size='0805')['problem'])

    def test_the_range_needs_every_tolerance(self):
        self.add_resistors('10k')
        self.forget('R10k', 'tolerance_percent')
        self.assertIsNone(self.calculate('divider', DIVIDER, vout='2.5')['results'][0]['range'])

    def test_standard_values_that_are_closer(self):
        self.add_resistors('4.7k', '10k')
        better = self.calculate('divider', DIVIDER)['better']
        self.assertEqual(better['output'], '3.297 V')
        self.assertEqual([value['text'] for value in better['values']], ['4.7 kΩ', '9.1 kΩ'])
        self.assertIsNone(better['values'][0]['search'])
        self.assertEqual(better['values'][1]['search'], {'component_type': 'Resistors', 'resistance_ohm': '9100'})
        values = self.calculate('filter', FILTER)['better']['values']
        self.assertEqual(values[1]['search']['component_type'], 'Capacitors')
        self.assertEqual(set(values[1]['search']), {'component_type', 'capacitance', 'capacitance_unit'})

    def test_without_parts(self):
        self.assertIn('no resistors', self.calculate('divider', DIVIDER)['problem'])
        self.add_resistors('0')
        self.assertIn('no resistors', self.calculate('divider', DIVIDER)['problem'])
        self.add_resistors('10k')
        self.assertIn('no capacitors', self.calculate('filter', FILTER)['problem'])

    def test_wrong_entries_are_explained(self):
        for kind, defaults, changes, word in (
            ('divider', DIVIDER, {'vin': ''}, 'input voltage'),
            ('divider', DIVIDER, {'vout': '5'}, 'below'),
            ('divider', DIVIDER, {'min': '200k'}, 'lowest'),
            ('led', LED, {'forward': '6'}, 'above'),
            ('led', LED, {'count': '3'}, 'above'),
            ('led', LED, {'count': '0'}, 'LEDs'),
            ('led', LED, {'count': '²'}, 'LEDs'),
            ('led', LED, {'current': '0'}, 'current'),
            ('filter', FILTER, {'frequency': 'fast'}, 'frequency'),
            ('feedback', FEEDBACK, {'vout': '0.8'}, 'above'),
        ):
            with self.subTest(kind=kind, **changes):
                reply = self.calculate(kind, defaults, **changes)
                self.assertEqual(reply['results'], [])
                self.assertIn(word, ' '.join(reply['errors']))
        self.refused('GET', 'calculators/none', status=404)


class AmountTests(unittest.TestCase):
    def test_reading(self):
        for text, unit, value in (
            ('3.3', 'V', 3.3),
            ('3,3 V', 'V', 3.3),
            ('3V3', 'V', 3.3),
            ('800m', 'V', 0.8),
            ('20 mA', 'A', 0.02),
            ('20MA', 'A', 0.02),
            ('4k7', 'Ω', 4700),
            ('4R7', 'Ω', 4.7),
            ('10 kΩ', 'Ω', 10000),
            ('1M', 'Ω', 1e6),
            ('100 kHz', 'Hz', 1e5),
            ('1MHz', 'Hz', 1e6),
        ):
            with self.subTest(text=text):
                self.assertAlmostEqual(read_amount(text, unit), value)
        for text in ('', '0', '-5', '1x', '5 A', 'k', '9' * 400):
            with self.subTest(text=text):
                self.assertIsNone(read_amount(text, 'V'))

    def test_showing(self):
        for value, unit, text in (
            (3.29710, 'V', '3.297 V'),
            (0.0150, 'A', '15 mA'),
            (0.99999, 'A', '1 A'),
            (1591.5, 'Hz', '1.592 kHz'),
            (0, 'W', '0 W'),
        ):
            self.assertEqual(show(value, unit), text)


class CrystalTests(AppTestCase):
    def test_a_crystal_gets_two_equal_capacitors(self):
        crystal = {'load': '18', 'stray': '4p'}

        def calculate(**fields):
            return self.get('calculators/crystal', **{**crystal, **fields})

        self.assertIn('no capacitors', calculate()['problem'])
        small = {**CAPACITOR, 'capacitance_unit': 'pF', 'capacitor_type': 'C0G', 'tolerance_percent': '5'}
        # Far too large.
        self.add_part('C100', **CAPACITOR)
        self.assertIn('two capacitors', calculate()['problem'])
        self.add_part('C22', **{**small, 'capacitance': '22'}, quantity=2)
        self.add_part('C27', **{**small, 'capacitance': '27'}, quantity=2)
        # One is not enough.
        self.add_part('C28', **{**small, 'capacitance': '28'}, quantity=1)
        reply = calculate()
        self.assertEqual(len(reply['results']), 2)
        best = reply['results'][0]
        self.assertEqual([branch['text'] for branch in best['branches']], ['27 pF', '27 pF'])
        self.assertEqual((best['output'], best['details'][0][1]), ('17.5 pF', '28 pF'))
        self.assertEqual((reply['sizes'], reply['better']), (['0402'], None))
        self.assertEqual(calculate(size='0603')['results'], [])
        self.assertIn('below the load', calculate(load='4')['errors'][0])
        self.assertIn('in pF', calculate(load='18u')['errors'][0])
