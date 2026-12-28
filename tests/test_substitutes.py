"""Parts of the inventory that can replace one that ran out or low."""

from helpers import CAPACITOR, RESISTOR, AppTestCase

INDUCTOR = {'component_type': 'Inductors', 'inductance': '10', 'inductance_unit': 'uH', 'size_code': '0805'}
LED = {'component_type': 'LEDs', 'led_color': 'Red', 'size_code': '0603'}
DIODE = {'component_type': 'Diodes', 'diode_type': 'Schottky', 'voltage_v': '40', 'current_a': '1', 'size_code': 'SMA'}
ZENER = {**DIODE, 'diode_type': 'Zener', 'voltage_v': '5.1', 'current_a': '', 'power_w': '0.5'}


class SubstituteTests(AppTestCase):
    def substitutes(self, part_id='GONE'):
        return self.get('part', id=part_id)['substitutes']

    def check(self, gone, fits=(), others=()):
        """Check which changes to a part that ran out still make a substitute for it."""
        self.add_part('GONE', **{**gone, 'quantity': 0})
        for index, change in enumerate((*fits, *others)):
            self.add_part(f'P{index}', **{**gone, **change})
        self.assertCountEqual([part['id'] for part in self.substitutes()], [f'P{index}' for index in range(len(fits))])

    def test_resistors(self):
        self.check(
            RESISTOR,
            [{}, {'power_w': '0.25'}, {'tolerance_percent': '0.1'}, {'resistance_ohm': '10000.0'}],
            [
                {'resistance_ohm': '11k'},
                {'size_code': '0402'},
                {'power_w': '0.0625'},
                {'tolerance_percent': '5'},
                {'quantity': 0},
            ],
        )

    def test_the_tolerance_of_a_jumper_does_not_count(self):
        jumper = {**RESISTOR, 'resistance_ohm': '0', 'tolerance_percent': ''}
        self.check(jumper, [{'tolerance_percent': '5'}], [{'power_w': '0.05'}])
        self.assertEqual(self.substitutes()[0]['unchecked'], [])

    def test_capacitors(self):
        self.check(
            CAPACITOR,
            [
                {'capacitance': '0.1', 'capacitance_unit': 'uF'},
                {'voltage_v': '100'},
                {'capacitor_type': 'C0G, NP0'},
                {'capacitor_type': 'x7r'},
                {'capacitor_type': 'X8R'},
            ],
            [
                {'voltage_v': '16'},
                {'tolerance_percent': '20'},
                {'capacitor_type': 'X5R'},
                {'capacitor_type': 'X7S'},
                {'capacitor_type': 'Y5V'},
                {'capacitor_type': 'Tantalum'},
            ],
        )

    def test_electrolytic_capacitors_only_replace_their_own_kind(self):
        tantalum = {**CAPACITOR, 'capacitor_type': 'Tantalum'}
        self.check(tantalum, [{}], [{'capacitor_type': 'X7R'}, {'capacitor_type': 'Aluminum Electrolytic'}])

    def test_leds(self):
        self.check(LED, [{'led_color': 'red'}], [{'led_color': 'Green'}, {'size_code': '0805'}])

    def test_diodes(self):
        self.check(
            DIODE,
            [{'voltage_v': '100'}, {'current_a': '3'}],
            [{'voltage_v': '20'}, {'current_a': '500m'}, {'diode_type': 'Rectifier'}],
        )

    def test_the_voltage_of_a_zener_diode_is_its_value(self):
        self.check(ZENER, [{'power_w': '1'}], [{'voltage_v': '6.2'}, {'power_w': '0.2'}])

    def test_missing_ratings_are_pointed_out_and_come_last(self):
        inductor = {**INDUCTOR, 'tolerance_percent': '20'}
        self.add_part('GONE', **{**inductor, 'current_a': '1', 'quantity': 0})
        self.add_part('UNKNOWN', **{**inductor, 'quantity': 900})
        self.add_part('FEW', **{**inductor, 'current_a': '2', 'quantity': 3})
        self.add_part('LOW', **{**inductor, 'current_a': '2', 'quantity': 50, 'minimum_quantity': '60'})
        self.add_part('MANY', **{**inductor, 'current_a': '1', 'quantity': 40})
        found = [(part['id'], part['unchecked']) for part in self.substitutes()]
        self.assertEqual(found, [('MANY', []), ('FEW', []), ('LOW', []), ('UNKNOWN', ['Current'])])

    def test_a_rating_that_neither_part_has_is_pointed_out(self):
        self.check({**INDUCTOR, 'tolerance_percent': '20'}, [{}])
        self.assertEqual(self.substitutes()[0]['unchecked'], ['Current'])

    def test_only_a_part_that_runs_out_or_low_has_substitutes(self):
        self.add_part('OTHER', **RESISTOR)
        self.add_part('PLENTY', **RESISTOR, quantity=10, minimum_quantity='10')
        self.assertEqual(self.substitutes('PLENTY'), [])
        self.post('part/stock', {'delta': -1}, id='PLENTY')
        self.assertEqual([part['id'] for part in self.substitutes('PLENTY')], ['OTHER'])
        # Without values, nothing tells whether two parts are alike.
        self.add_part('IC-1', quantity=0)
        self.add_part('IC-2')
        self.assertEqual(self.substitutes('IC-1'), [])
