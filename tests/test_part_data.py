"""The datasheet values of a part and its companion parts, as the user fills them in."""

import unittest

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory.part_data import guess_kind

LED = {'component_type': 'LEDs', 'led_color': 'Red', 'size_code': '0603'}
REGULATOR = {'category': 'Integrated Circuits - Voltage Regulators - Linear'}


class KindTests(unittest.TestCase):
    def test_the_kind_is_guessed_from_the_category_and_description(self):
        for category, description, kind in (
            ('ICs - PMIC - Voltage Regulators - Linear, LDO Regulators', 'IC REG LIN 3.3V', 'regulator'),
            (None, 'IC REG BUCK ADJ 3A 8SOIC', 'regulator'),
            ('Integrated Circuits - Microcontrollers', 'STM32', 'chip'),
            (None, 'IC RTC WITH CRYSTAL', 'chip'),
            ('Crystals, Oscillators, Resonators - Crystals', '8MHZ', 'crystal'),
            ('Crystals, Oscillators, Resonators - Oscillators', '8MHZ', ''),
            ('Displays', 'LIQUID CRYSTAL DISPLAY', ''),
            ('Connectors - USB', 'CONN RCPT', 'source'),
        ):
            with self.subTest(category=category, description=description):
                part = {'component_type': 'Others', 'category': category, 'description': description}
                self.assertEqual(guess_kind(part), kind)


class ValueTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('LED1', **LED)
        self.add_part('U1', **REGULATOR)

    def save(self, part, kind='', status=None, **values):
        return self.call('PUT', 'part/values', status, {'kind': kind, 'values': values}, id=part)

    def values(self, part):
        return {row['name']: row['text'] for row in self.get('part/data', id=part)['values']}

    def test_values_are_saved_changed_and_removed(self):
        self.assertEqual(self.get('part/data', id='LED1')['kind'], 'led')
        self.save('LED1', forward_v='2V1', current_a='20m', max_current_a='30 mA')
        self.assertEqual(self.values('LED1'), {'forward_v': '2.1 V', 'current_a': '20 mA', 'max_current_a': '30 mA'})
        self.save('LED1', forward_v='2.1 V')
        self.assertEqual(self.values('LED1'), {'forward_v': '2.1 V'})
        self.save('U1', 'crystal', frequency_hz='32.768 kHz', load_f='12.5')
        self.assertEqual(self.values('U1'), {'frequency_hz': '32.768 kHz', 'load_f': '12.5 pF'})
        self.assertEqual(self.get('part/data', id='U1')['kind'], 'crystal')
        [crystal] = [row for row in self.get('calculators/parts')['parts'] if row['calculator'] == 'crystal']
        self.assertEqual(crystal['fill'], {'load': '12.5'})
        self.save('U1', 'regulator', reference_v='0.8')
        self.assertEqual(self.values('U1'), {'reference_v': '0.8 V'})

    def test_wrong_values_are_refused(self):
        for values, message in (
            ({'forward_v': 'two'}, 'such as 2.1'),
            ({'forward_v': '2000'}, 'cannot be right'),
            ({'current_a': '20'}, 'add the unit'),
            ({'current_a': '30m', 'max_current_a': '20m'}, 'must not be above'),
        ):
            with self.subTest(values=values):
                self.assertIn(message, self.save('LED1', status=400, **values)['error'])
        self.assertIn('kind of part', self.save('U1', 'toaster', 400)['error'])
        self.assertEqual(self.values('LED1'), {})

    def test_what_the_user_does_not_change_keeps_its_origin(self):
        with self.app.app_context():
            from component_inventory.part_data import get_db, put_value

            put_value(get_db(), 'LED1', 'forward_v', '2.1', 'Claude Code', 'Table 2', 3)
            put_value(get_db(), 'LED1', 'current_a', '0.02', 'Claude Code', 'Table 2', 3)
            get_db().commit()
        self.save('LED1', forward_v='2.1 V', current_a='10m')
        forward, current = self.get('part/data', id='LED1')['values']
        self.assertEqual((forward['agent'], forward['is_checked']), ('Claude Code', False))
        self.assertEqual((current['agent'], current['is_checked']), ('', True))

    def test_calculators_can_start_from_parts(self):
        self.save('LED1', forward_v='2.1', current_a='20m')
        self.save('U1', 'regulator', reference_v='1.25', reference_place='output', output_max_v='12')
        self.add_part('U2', **REGULATOR)
        self.save('U2', 'regulator', output_v='3.3')
        self.add_part('R1', **RESISTOR)
        parts = {row['part']['id']: row for row in self.get('calculators/parts')['parts']}
        self.assertEqual(set(parts), {'LED1', 'U1', 'U2'})
        self.assertEqual(
            (parts['LED1']['calculator'], parts['LED1']['fill']), ('led', {'forward': '2.1', 'current': '20m'})
        )
        self.assertEqual(parts['U1']['fill'], {'vref': '1.25', 'reference': 'output'})
        # Its output cannot be set.
        self.assertEqual(parts['U2']['calculator'], '')
        reply = self.get('calculators/feedback', part='U1', vref='1.25', vout='15', min='1', max='1M')
        self.assertEqual(reply['warnings'], ['This regulator gives at most 12 V.'])
        self.assertEqual(self.get('calculators/feedback', part='gone', vref='1', vout='5')['warnings'], [])
        # A worked-out value is judged too.
        lm317 = {'part': 'U1', 'vref': '1.25', 'reference': 'output', 'r1': '240', 'r2': '3k'}
        self.assertEqual(
            self.get('calculators/feedback', solve='vout', **lm317)['warnings'], ['This regulator gives at most 12 V.']
        )

    def test_a_deleted_part_comes_back_with_its_data(self):
        self.save('LED1', forward_v='2.1')
        self.add_part('C1', **CAPACITOR)
        self.post('part/companions', {'type': 'Capacitors', 'purpose': 'Input', 'part_id': 'C1'}, id='LED1')
        deleted = self.delete('part', id='LED1')['deleted']
        self.assertEqual(self.rows('SELECT * FROM part_values'), [])
        # What it needs may be gone by then.
        self.delete('part', id='C1')
        self.post('deleted/restore', {'ids': deleted})
        data = self.get('part/data', id='LED1')
        self.assertEqual(data['values'][0]['text'], '2.1 V')
        [companion] = data['companions']
        self.assertEqual((companion['text'], companion['choices'], companion['missing']), ('C1', [], 1))

    def test_data_follows_a_new_part_number(self):
        self.save('LED1', forward_v='2.1')
        form = self.get('part', id='LED1')['form']
        self.call('PUT', 'part', data={**form, 'id': 'LED2'}, id='LED1')
        self.assertEqual(self.values('LED2'), {'forward_v': '2.1 V'})


class CompanionTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('U1', **REGULATOR)

    def add(self, status=None, **fields):
        form = {'type': 'Capacitors', 'value': '10uF', 'purpose': 'Output', **fields}
        return self.post('part/companions', form, status, id='U1')

    def add_capacitor(self, part_id, value, **fields):
        self.add_part(part_id, **{**CAPACITOR, 'capacitance': value, 'capacitance_unit': 'uF', **fields})

    def companions(self, **query):
        return self.get('part/data', id='U1', **query)['companions']

    def choices(self, **query):
        return [[part['id'] for part in row['choices']] for row in self.companions(**query)]

    def test_capacitors_need_the_value_and_enough_voltage(self):
        self.add_capacitor('LOW', '10', voltage_v='6.3')
        self.add_capacitor('GOOD', '10', voltage_v='25')
        self.add_capacitor('EMPTY', '10', voltage_v='25', quantity=0)
        self.add_capacitor('LARGER', '22', voltage_v='25')
        self.add(rating='16')
        self.add(rating='16 V', highest='22u')
        self.assertEqual(self.choices(), [['GOOD'], ['GOOD', 'LARGER']])
        self.assertEqual(
            [row['text'] for row in self.companions()], ['10 μF, at least 16 V', '10 μF to 22 μF, at least 16 V']
        )

    def test_pieces_are_counted_once(self):
        self.add_capacitor('A', '10', quantity=3)
        self.add_capacitor('B', '10', quantity=2)
        self.add(quantity=2)
        self.add(quantity=2, purpose='Input')
        first, second = self.companions()
        self.assertEqual([(row['choices'][0]['id'], row['missing']) for row in (first, second)], [('A', 0), ('B', 0)])
        first, second = self.companions(units='2')
        self.assertEqual([(row['choices'][0]['id'], row['missing']) for row in (first, second)], [('A', 1), ('B', 2)])

    def test_the_wanted_size_comes_first(self):
        self.add_capacitor('SMALL', '10', size_code='0402', quantity=90)
        self.add_capacitor('LARGE', '10', size_code='0805')
        self.add()
        self.assertEqual(self.choices(), [['SMALL', 'LARGE']])
        self.assertEqual(self.choices(size='0805'), [['LARGE', 'SMALL']])

    def test_one_certain_part_and_parts_without_a_value(self):
        self.add_part('Y1')
        self.add(type='Others', value='', part_id='Y1')
        self.add(type='Others', value='', name='8 MHz crystal')
        self.assertEqual(self.choices(), [['Y1'], []])
        self.assertEqual([row['missing'] for row in self.companions()], [0, 1])

    def test_a_companion_is_changed_and_removed(self):
        companion = self.add(highest='22uF', rating='16')['id']
        [row] = self.companions()
        self.assertEqual((row['form']['value'], row['form']['rating']), ('10 μF', '16 V'))
        path = f'part/companions/{companion}'
        # What the form was filled in with can be sent back as it is.
        self.call('PUT', path, data={**row['form'], 'quantity': '3'}, id='U1')
        [changed] = self.companions()
        self.assertEqual((changed['text'], changed['quantity']), (row['text'], 3))
        self.add_part('U2')
        self.assertIn('no longer there', self.refused('DELETE', path, status=404, id='U2'))
        self.delete(path, id='U1')
        self.assertEqual(self.companions(), [])
        self.assertIn('no longer there', self.refused('PUT', path, row['form'], 404, id='U1'))

    def test_wrong_companions_are_refused(self):
        for fields, message in (
            ({'type': 'Tubes'}, 'Choose the type'),
            ({'value': ''}, 'Enter the value'),
            ({'value': '10k'}, 'with its unit'),
            ({'highest': '1u'}, 'must not be below'),
            ({'purpose': ''}, 'what the part is for'),
            ({'quantity': '0'}, 'from 1 to'),
            ({'part_id': 'Missing'}, 'not in the inventory'),
            ({'part_id': 'U1'}, 'itself'),
            ({'type': 'Others'}, 'which part'),
            ({'rating': 'high'}, 'lowest rating'),
            ({'page': 'x'}, 'The page'),
        ):
            with self.subTest(fields=fields):
                self.assertIn(message, self.add(400, **fields)['error'])
        self.assertEqual(self.companions(), [])


if __name__ == '__main__':
    unittest.main()
