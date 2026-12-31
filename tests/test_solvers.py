"""The calculators the other way round: any value of the circuit from the others."""

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory.calculators import CALCULATORS
from component_inventory.solvers import MODELS, TARGETS


class SolverTests(AppTestCase):
    def add_resistors(self, *values, **fields):
        for value in values:
            self.add_part(f'R{value}', **{**RESISTOR, 'resistance_ohm': value, **fields})

    def solve(self, kind, solve, **fields):
        return self.get(f'calculators/{kind}', solve=solve, **fields)

    def test_led_current_from_its_resistor(self):
        found = self.solve('led', 'current', supply='5', forward='2', count='1', r='150')
        self.assertEqual(found['errors'], [])
        self.assertEqual(
            (found['solved']['text'], found['outcome'], found['places']), ('20 mA', '20 mA', {'R': '150 Ω'})
        )
        self.assertIn(['Power in the resistor', '60 mW'], found['details'])
        self.assertEqual(found['choices'], [])
        # Two LEDs in a row leave less voltage for the resistor.
        self.assertEqual(
            self.solve('led', 'current', supply='5', forward='2', count='2', r='100')['solved']['text'], '10 mA'
        )

    def test_led_supply_for_a_current(self):
        found = self.solve('led', 'supply', forward='3.2', count='1', current='10m', r='180')
        self.assertEqual(found['solved']['text'], '5 V')

    def test_divider_any_way_round(self):
        self.assertEqual(self.solve('divider', 'vout', vin='5', r1='10k', r2='20k')['solved']['text'], '3.333 V')
        self.assertEqual(self.solve('divider', 'vin', vout='2.5', r1='10k', r2='10k')['solved']['text'], '5 V')
        self.assertEqual(self.solve('divider', 'r1', vin='5', vout='2.5', r2='4.7k')['solved']['text'], '4.7 kΩ')
        self.assertIn('below the input voltage', self.solve('divider', 'r2', vin='3', vout='5', r1='1k')['errors'][0])

    def test_a_part_lists_the_nearest_values_in_stock(self):
        self.add_resistors('18k', '22k', '1M')
        self.add_resistors('20k', power_w='0.0001')
        found = self.solve('divider', 'r2', vin='5', vout='3.3', r1='10k')
        self.assertEqual(found['solved']['text'], '19.41 kΩ')
        stocked = [choice for choice in found['choices'] if choice['is_stock']]
        # Best first: 20k is closest, but too weak for its 556 µW.
        self.assertEqual([choice['text'] for choice in stocked], ['20 kΩ', '18 kΩ', '22 kΩ', '1 MΩ'])
        weak, eighteen = stocked[:2]
        self.assertTrue(weak['is_too_weak'])
        self.assertEqual(weak['parts'], [])
        self.assertEqual((eighteen['output'], eighteen['parts'][0]['id']), ('3.214 V', 'R18k'))
        self.assertAlmostEqual(eighteen['error'], -2.597, 2)
        self.assertEqual(found['problem'], '')

    def test_stock_that_cannot_take_the_power(self):
        self.add_resistors('10', power_w='0.05')
        found = self.solve('led', 'current', supply='5', forward='2', r='10')
        self.assertEqual(found['solved']['text'], '300 mA')
        found = self.solve('divider', 'r2', vin='12', vout='6', r1='10')
        (weak,) = [choice for choice in found['choices'] if choice['is_stock']]
        self.assertTrue(weak['is_too_weak'])
        self.assertEqual(found['problem'], 'Your resistors near this value cannot take the power.')
        # The same value to buy, which can take it.
        self.assertIn('10 Ω', [choice['text'] for choice in found['choices'] if not choice['is_stock']])

    def test_a_filter_capacitor_is_not_chosen_by_the_size_of_the_resistors(self):
        self.add_part('C100n', **CAPACITOR)
        found = self.solve('filter', 'c', frequency='1k', r='10k', size='0805')
        self.assertEqual((found['problem'], found['choices'][0]['text']), ('', '0.1 μF'))

    def test_a_closer_standard_value_is_offered_to_buy(self):
        self.add_resistors('15k')
        found = self.solve('divider', 'r2', vin='5', vout='3.3', r1='10k')
        bought = [choice for choice in found['choices'] if not choice['is_stock']]
        self.assertEqual(
            [(choice['text'], choice['search']['resistance_ohm']) for choice in bought], [('20 kΩ', '20000')]
        )

    def test_no_standard_value_far_off(self):
        self.add_resistors('10M')
        found = self.solve('divider', 'r1', vin='100', vout='0.01', r2='10M')
        self.assertEqual([choice['is_stock'] for choice in found['choices']], [True])

    def test_without_stock_it_says_so(self):
        found = self.solve('filter', 'c', frequency='1k', r='10k')
        self.assertEqual(found['solved']['text'], '15.92 nF')
        self.assertEqual(found['problem'], 'You have no capacitors in stock.')
        self.add_part('C100n', **CAPACITOR)
        found = self.solve('filter', 'c', frequency='1k', r='10k')
        self.assertEqual(found['choices'][0]['text'], '0.1 μF')
        self.assertEqual(found['choices'][0]['output'], '159.2 Hz')

    def test_filter_and_feedback(self):
        self.assertEqual(self.solve('filter', 'frequency', r='1k', c='100n')['solved']['text'], '1.592 kHz')
        self.assertEqual(self.solve('filter', 'frequency', r='1k', c='0.1uF')['solved']['text'], '1.592 kHz')
        self.assertEqual(self.solve('filter', 'r', frequency='1k', c='100')['solved']['text'], '1.592 kΩ')
        lm317 = {'vref': '1.25', 'reference': 'output', 'r1': '240', 'r2': '390'}
        self.assertEqual(self.solve('feedback', 'vout', **lm317)['solved']['text'], '3.281 V')
        lower = {'vref': '0.8', 'vout': '3.3', 'r2': '10k'}
        self.assertEqual(self.solve('feedback', 'r1', **lower)['solved']['text'], '31.25 kΩ')
        self.assertEqual(
            self.solve('feedback', 'r2', vref='1.25', reference='output', vout='5', r1='240')['solved']['text'], '720 Ω'
        )
        self.assertIn('above the reference', self.solve('feedback', 'r1', vref='1', vout='0.5', r2='1k')['errors'][0])

    def test_crystal(self):
        self.assertEqual(self.solve('crystal', 'load', stray='4', c1='22', c2='22')['solved']['text'], '15 pF')
        self.assertEqual(self.solve('crystal', 'c2', load='18', stray='4', c1='27')['solved']['text'], '29.08 pF')
        self.assertIn('C1 must be above 14 pF', self.solve('crystal', 'c2', load='18', stray='4', c1='10')['errors'][0])

    def test_wrong_entries_are_explained(self):
        self.assertIn('Choose what to work out', self.solve('led', 'forward', supply='5')['errors'][0])
        self.assertIn(
            'Enter the resistance, such as 4.7k.',
            self.solve('led', 'current', supply='5', forward='2', r='x')['errors'],
        )
        self.assertIn(
            'Enter the capacitance, such as 100n', ' '.join(self.solve('filter', 'r', frequency='1k', c='')['errors'])
        )
        # An empty choice still chooses parts from the stock, as before.
        self.assertIn('results', self.get('calculators/led', solve='parts', supply='5', forward='2', current='10m'))

    def test_every_calculator_can_work_out_its_output(self):
        for kind in CALCULATORS:
            with self.subTest(kind=kind):
                self.assertIn(MODELS[kind].goal, TARGETS[kind])
                self.assertLessEqual(set(TARGETS[kind]), set(MODELS[kind].variables))
