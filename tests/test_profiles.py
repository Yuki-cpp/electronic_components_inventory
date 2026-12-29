"""Profiles of parts and projects: several inputs and outputs, parameters, formulas, scripts and companions."""

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory.part_data import read_companion
from component_inventory.profile_templates import TEMPLATES
from component_inventory.profiles import ProfileError, derive_profile, read_profile, read_quantity

MCU = {
    'params': [{'key': 'clock', 'label': 'Clock in MHz', 'kind': 'number', 'default': '16'}],
    'inputs': [
        {'key': 'VDD', 'label': 'Digital', 'min_v': '1.8', 'max_v': '3.6', 'current': '=0.001 * params.clock'},
        {'key': 'VDDA', 'label': 'Analog', 'current': '2 mA'},
    ],
    'outputs': [{'key': 'VREF', 'label': 'Reference', 'kind': 'linear', 'from': 'VDDA', 'voltage': '2.5 V'}],
    'script': '',
}


class ProfileTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('USB', description='CONN RCPT USB2.0 TYPE-C 24POS', category='Connectors - USB')
        self.add_part('LDO', description='IC REG LINEAR 3.3V 1A SOT223', category='Integrated Circuits - Regulators')
        self.add_part('MCU', description='IC MCU 32BIT 64KB FLASH')
        self.call(
            'PUT', 'part/values', data={'kind': 'source', 'values': {'source_v': '5', 'source_max_a': '1 A'}}, id='USB'
        )
        values = {'regulator_type': 'linear', 'output_v': '3.3', 'output_max_a': '1 A', 'input_max_v': '15 V'}
        self.call('PUT', 'part/values', data={'kind': 'regulator', 'values': values}, id='LDO')
        self.project = self.post('projects', {'name': 'Board'})['id']

    def set_profile(self, part, profile, status=None, **more):
        return self.call('PUT', 'part/profile', status, {'profile': profile, **more}, id=part)

    def add(self, *parts):
        rows = [{'component_id': part, 'quantity': 1} if isinstance(part, str) else part for part in parts]
        return self.post(f'projects/{self.project}/parts', {'parts': rows})['ids']

    def power(self):
        return self.get(f'projects/{self.project}/power')

    def rails(self):
        return {rail['name']: rail for rail in self.power()['rails']}

    def line(self, line_id):
        return next(load for load in self.power()['loads'] if load['line_id'] == line_id)

    def connect(self, line_id, key, status=None, **fields):
        return self.call('PATCH', f'projects/{self.project}/power/inputs/{line_id}/{key}', status, fields)

    def board(self):
        """A USB socket, a 3.3 V regulator on it, and the microcontroller."""
        self.set_profile('MCU', MCU)
        usb, ldo, mcu = self.add('USB', 'LDO', 'MCU')
        five = self.rails()['5 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{ldo}', data={'rail_id': five})
        return usb, ldo, mcu


class ReadingTests(ProfileTestCase):
    def test_a_profile_is_checked_before_it_is_saved(self):
        for profile, message in (
            ({'inputs': [{'key': '1x'}]}, 'its key must be a short name'),
            ({'inputs': [{'key': 'A', 'current': '=1 +'}]}, 'not a formula'),
            ({'inputs': [{'key': 'A', 'current': 'lots'}]}, 'enter a value such as 20 mA'),
            ({'outputs': [{'key': 'O', 'from': 'VIN'}]}, 'no input VIN'),
            ({'outputs': [{'key': 'O', 'kind': 'nuclear'}]}, 'source, linear or switching'),
            ({'inputs': [{'key': 'A'}, {'key': 'A'}]}, 'Two inputs are called A'),
            ({'script': 'import os'}, 'cannot import'),
            ({'params': [{'key': 'p', 'kind': 'choice', 'choices': ['a']}]}, '2 to 20 choices'),
            ({'params': [{'key': 'p', 'unit': 'V', 'default': 'high'}]}, 'the default is wrong'),
            ({'colour': 'red'}, 'not colour'),
        ):
            with self.subTest(message):
                self.assertIn(message, self.set_profile('MCU', profile, 400)['error'])

    def test_quantities_are_read_like_in_datasheets(self):
        for text, unit, value in (
            ('20', 'A', 0.02),
            ('1.5 A', 'A', 1.5),
            ('50uA', 'A', 50e-6),
            ('3V3', 'V', 3.3),
            ('4k7', 'Ω', 4700),
            ('1M', 'Ω', 1e6),
            ('100nF', 'F', 100e-9),
            ('8 MHz', 'Hz', 8e6),
            ('85%', '%', 85),
            ('2e3', '', 2000),
            ('8e6', 'Hz', 8e6),
        ):
            with self.subTest(text):
                self.assertAlmostEqual(read_quantity(text, unit), value)

    def test_every_template_can_be_saved(self):
        with self.app.app_context():
            for template in TEMPLATES:
                with self.subTest(template['key']):
                    read_profile(template['profile'])
                    for companion in template['companions']:
                        read_companion(companion)

    def test_the_datasheet_values_make_a_profile(self):
        derived = derive_profile({'regulator_type': 'switching', 'output_v': '5', 'input_max_v': '28'})
        [output] = derived['outputs']
        self.assertEqual((output['kind'], output['from'], output['efficiency']), ('switching', 'VIN', '85'))
        adjustable = derive_profile({'regulator_type': 'linear', 'output_min_v': '1.2', 'output_max_v': '5'})
        self.assertEqual(adjustable['outputs'][0]['voltage'], '=params.vout')
        self.assertEqual(adjustable['params'][0]['hint'], '1.2 V to 5 V')
        with self.assertRaises(ProfileError):
            read_profile('not json')

    def test_a_part_shows_its_own_profile_or_the_one_of_its_values(self):
        shown = self.get('part/profile', id='LDO')
        self.assertFalse(shown['is_own'])
        self.assertEqual(shown['profile']['outputs'][0]['voltage'], '3.3')
        self.set_profile('LDO', MCU)
        shown = self.get('part/profile', id='LDO')
        self.assertTrue(shown['is_own'])
        self.assertEqual(shown['derived']['outputs'][0]['voltage'], '3.3')
        self.delete('part/profile', id='LDO')
        self.assertFalse(self.get('part/profile', id='LDO')['is_own'])

    def test_a_profile_can_be_tried_without_saving_it(self):
        tried = self.post(
            'profiles/try', {'profile': MCU, 'params': {'clock': '48'}, 'inputs': {'VDD': '3.3'}, 'outputs': {}}
        )
        self.assertEqual(tried['inputs']['VDD']['current'], '48 mA')
        self.assertEqual(tried['outputs']['VREF']['voltage'], '2.5 V')
        broken = {**MCU, 'script': 'x = 1 / 0'}
        self.assertEqual(
            self.post('profiles/try', {'profile': broken})['problems'], ['Script: Line 1: Division by zero.']
        )


class ProjectTests(ProfileTestCase):
    def test_a_part_with_two_inputs_draws_from_both_rails(self):
        _usb, _ldo, mcu = self.board()
        rails = self.rails()
        line = self.line(mcu)
        self.assertEqual([row['key'] for row in line['inputs']], ['VDD', 'VDDA'])
        self.call('PATCH', f'projects/{self.project}/power/loads/{mcu}', data={'rail_id': rails['3.3 V']['id']})
        self.connect(mcu, 'VDDA', rail_id=rails['5 V']['id'])
        rails = self.rails()
        self.assertAlmostEqual(rails['3.3 V']['current_a'], 0.016)
        # The analog input, and what the regulator passes on.
        self.assertAlmostEqual(rails['5 V']['current_a'], 0.002 + 0.016)

    def test_parameters_change_what_a_part_draws(self):
        _usb, _ldo, mcu = self.board()
        self.call('PATCH', f'projects/{self.project}/power/loads/{mcu}', data={'rail_id': self.rails()['3.3 V']['id']})
        self.call('PUT', f'projects/{self.project}/power/params/{mcu}', data={'params': {'clock': '100'}})
        self.assertAlmostEqual(self.rails()['3.3 V']['current_a'], 0.1)
        self.assertEqual(self.line(mcu)['params'][0]['value'], '100')
        message = self.call('PUT', f'projects/{self.project}/power/params/{mcu}', 400, {'params': {'speed': '1'}})
        self.assertIn('no parameter speed', message['error'])

    def test_what_the_user_typed_wins_over_the_profile(self):
        _usb, _ldo, mcu = self.board()
        three = self.rails()['3.3 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{mcu}', data={'rail_id': three, 'current_a': '5 mA'})
        self.assertAlmostEqual(self.rails()['3.3 V']['current_a'], 0.005)
        vdd = self.line(mcu)['inputs'][0]
        self.assertEqual(
            (vdd['is_typed'], vdd['profile']['current_a'], vdd['effective']['current_a']), (True, '0.016', '0.005')
        )

    def test_an_input_out_of_its_range_is_a_warning(self):
        _usb, _ldo, mcu = self.board()
        self.call('PATCH', f'projects/{self.project}/power/loads/{mcu}', data={'rail_id': self.rails()['5 V']['id']})
        self.assertEqual(self.line(mcu)['warnings'], ['Digital takes at most 3.6 V, and 5 V has 5 V.'])

    def test_another_output_makes_a_rail_of_its_own(self):
        _usb, _ldo, mcu = self.board()
        self.assertNotIn('2.5 V', self.rails())
        self.connect(mcu, 'VDDA', rail_id=self.rails()['3.3 V']['id'])
        rail = self.rails()['2.5 V']
        # The first output of a part has no key there, like the one rail that older versions knew.
        self.assertEqual((rail['line_id'], rail['output_key'], rail['fed_by']), (mcu, '', self.rails()['3.3 V']['id']))
        self.assertEqual(self.line(mcu)['outputs'][0]['rail_id'], rail['id'])
        # Deleted, it stays away until the part is asked for it.
        self.delete(f'projects/{self.project}/power/rails/{rail["id"]}')
        self.connect(mcu, 'VDDA', current_a='3 mA')
        self.assertNotIn('2.5 V', self.rails())
        self.connect(mcu, 'VDDA', makes_rail=True, output_key='VREF')
        self.assertIn('2.5 V', self.rails())

    def test_a_part_cannot_feed_itself_through_another_input(self):
        _usb, _ldo, mcu = self.board()
        self.connect(mcu, 'VDDA', rail_id=self.rails()['3.3 V']['id'])
        made = self.rails()['2.5 V']['id']
        self.assertIn('circle', self.connect(mcu, 'VDDA', 400, rail_id=made)['error'])
        self.assertIn('has no input VBAT', self.connect(mcu, 'VBAT', 400, rail_id=made)['error'])

    def test_an_output_can_depend_on_its_load(self):
        profile = {
            'inputs': [{'key': 'VIN', 'label': 'Input'}],
            'outputs': [
                {'key': 'VOUT', 'label': 'Output', 'kind': 'switching', 'from': 'VIN', 'voltage': '3.3'}
                | {'efficiency': '=90 if outputs.VOUT.current > 0.1 else 50'}
            ],
        }
        self.add_part('BUCK')
        self.set_profile('BUCK', profile)
        self.add_part('HEATER')
        _usb, buck, heater = self.add('USB', 'BUCK', 'HEATER')
        self.call('PATCH', f'projects/{self.project}/power/loads/{buck}', data={'rail_id': self.rails()['5 V']['id']})
        three = self.rails()['3.3 V']['id']
        self.call(
            'PATCH', f'projects/{self.project}/power/loads/{heater}', data={'rail_id': three, 'current_a': '50 mA'}
        )
        self.assertEqual(self.rails()['3.3 V']['efficiency_percent'], '50')
        self.call('PATCH', f'projects/{self.project}/power/loads/{heater}', data={'current_a': '500 mA'})
        rails = self.rails()
        self.assertEqual(rails['3.3 V']['efficiency_percent'], '90')
        self.assertAlmostEqual(rails['5 V']['current_a'], 3.3 * 0.5 / (5 * 0.9))

    def test_a_script_that_fails_leaves_the_rest_working(self):
        self.set_profile('MCU', {**MCU, 'script': 'warn("check the crystal")\nx = 1 / 0'})
        [mcu] = self.add('MCU')
        line = self.line(mcu)
        self.assertEqual(line['problems'], ['Script: Line 2: Division by zero.'])
        self.assertEqual(line['warnings'], ['check the crystal'])
        self.assertEqual(line['inputs'][0]['profile']['current_a'], '0.016')

    def test_an_adjustable_regulator_makes_the_voltage_the_project_sets(self):
        self.add_part('ADJ', description='IC REG LINEAR POS ADJ 1A')
        values = {'regulator_type': 'linear', 'output_min_v': '1.2', 'output_max_v': '5', 'output_max_a': '1 A'}
        self.call('PUT', 'part/values', data={'kind': 'regulator', 'values': values}, id='ADJ')
        _usb, adjustable = self.add('USB', 'ADJ')
        self.call(
            'PATCH', f'projects/{self.project}/power/loads/{adjustable}', data={'rail_id': self.rails()['5 V']['id']}
        )
        self.assertEqual(set(self.rails()), {'5 V'})
        self.call('PUT', f'projects/{self.project}/power/params/{adjustable}', data={'params': {'vout': '1.8 V'}})
        self.assertEqual(self.rails()['1.8 V']['voltage_v'], '1.8')
        self.call('PUT', f'projects/{self.project}/power/params/{adjustable}', data={'params': {'vout': '2.5'}})
        rails = self.rails()
        self.assertEqual((set(rails), rails['2.5 V']['voltage_v']), ({'5 V', '2.5 V'}, '2.5'))

    def test_undo_brings_back_the_other_inputs_and_parameters(self):
        _usb, _ldo, mcu = self.board()
        three = self.rails()['3.3 V']['id']
        self.connect(mcu, 'VDDA', rail_id=three, current_a='4 mA')
        self.call('PUT', f'projects/{self.project}/power/params/{mcu}', data={'params': {'clock': '8'}})
        self.add_part('SENSOR')
        [sensor] = self.add('SENSOR')
        reference = self.rails()['2.5 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{sensor}', data={'rail_id': reference})
        removed = self.delete(f'projects/{self.project}/parts/{mcu}')
        self.assertEqual(self.rails()['2.5 V']['line_id'], None)
        row = {'component_id': 'MCU', 'quantity': 1, 'restore': removed['restore']}
        [again] = self.post(f'projects/{self.project}/parts', {'parts': [row]})['ids']
        line = self.line(again)
        self.assertEqual((line['inputs'][1]['rail_id'], line['inputs'][1]['typed']['current_a']), (three, '0.004'))
        self.assertEqual(line['params'][0]['value'], '8')
        self.assertEqual(self.rails()['2.5 V']['line_id'], again)


DUAL = {
    'inputs': [{'key': 'VIN', 'label': 'Input'}],
    'outputs': [
        {'key': 'VOUT', 'label': 'Main', 'kind': 'linear', 'from': 'VIN', 'voltage': '3.3 V'},
        {'key': 'AUX', 'label': 'Auxiliary', 'kind': 'linear', 'from': 'VIN', 'voltage': '1.8 V'},
    ],
}


class OutputChangeTests(ProfileTestCase):
    """What happens to the rails that a part made when its profile, its rails or the parts list change."""

    def dual(self):
        self.add_part('DUAL')
        self.set_profile('DUAL', DUAL)
        _usb, dual = self.add('USB', 'DUAL')
        self.call('PATCH', f'projects/{self.project}/power/loads/{dual}', data={'rail_id': self.rails()['5 V']['id']})
        self.assertEqual({'5 V', '3.3 V', '1.8 V'}, set(self.rails()))
        return dual

    def test_a_renamed_output_leaves_its_old_rail_as_one_of_its_own(self):
        dual = self.dual()
        old = self.rails()['1.8 V']
        self.set_profile('DUAL', {**DUAL, 'outputs': [DUAL['outputs'][0], {**DUAL['outputs'][1], 'key': 'AUX2'}]})
        rails = [rail for rail in self.power()['rails'] if rail['voltage_v'] == '1.8']
        self.assertEqual(len(rails), 2)
        kept = next(rail for rail in rails if rail['id'] == old['id'])
        self.assertEqual((kept['line_id'], kept['output_key']), (None, ''))
        self.assertEqual(next(rail for rail in rails if rail['id'] != old['id'])['line_id'], dual)

    def test_a_rail_moved_to_another_part_is_its_first_output(self):
        self.dual()
        self.add_part('LDO2', description='IC REG LINEAR 1.8V')
        self.call(
            'PUT',
            'part/values',
            data={
                'kind': 'regulator',
                'values': {'regulator_type': 'linear', 'output_v': '1.8', 'output_max_a': '1 A'},
            },
            id='LDO2',
        )
        [other] = self.add('LDO2')
        aux = self.rails()['1.8 V']
        form = {key: str(aux[key] or '') for key in ('name', 'kind', 'voltage_v', 'max_current_a', 'fed_by')}
        self.call('PUT', f'projects/{self.project}/power/rails/{aux["id"]}', data={**form, 'line_id': str(other)})
        moved = next(rail for rail in self.power()['rails'] if rail['id'] == aux['id'])
        self.assertEqual((moved['line_id'], moved['output_key']), (other, ''))
        self.assertEqual(len([rail for rail in self.power()['rails'] if rail['line_id'] == other]), 1)

    def test_undo_keeps_the_rails_that_were_deleted_away(self):
        dual = self.dual()
        aux = self.rails()['1.8 V']
        self.delete(f'projects/{self.project}/power/rails/{aux["id"]}')
        removed = self.delete(f'projects/{self.project}/parts/{dual}')
        row = {'component_id': 'DUAL', 'quantity': 1, 'restore': removed['restore']}
        [again] = self.post(f'projects/{self.project}/parts', {'parts': [row]})['ids']
        # As the page does after Undo: what it drew, and from which rail.
        self.call('PATCH', f'projects/{self.project}/power/loads/{again}', data={'rail_id': self.rails()['5 V']['id']})
        self.assertIn('3.3 V', self.rails())
        self.assertNotIn('1.8 V', self.rails())

    def test_parameters_are_changed_one_at_a_time(self):
        profile = {
            'params': [
                {'key': 'vout', 'label': 'Output', 'kind': 'number', 'unit': 'V', 'default': '5 V'},
                {'key': 'clock', 'label': 'Clock', 'kind': 'number', 'default': '1'},
            ],
            'inputs': [{'key': 'VIN', 'label': 'Input'}],
        }
        self.add_part('ADJ2')
        self.set_profile('ADJ2', profile)
        [line] = self.add('ADJ2')
        path = f'projects/{self.project}/power/params/{line}'
        self.call('PUT', path, data={'params': {'vout': '3.3 V'}})
        self.call('PUT', path, data={'params': {'clock': '8'}})
        self.assertEqual(
            {row['key']: row['value'] for row in self.line(line)['params']}, {'vout': '3.3 V', 'clock': '8'}
        )
        self.call('PUT', path, data={'params': {'vout': ''}})
        self.assertEqual({row['key']: row['value'] for row in self.line(line)['params']}, {'vout': '', 'clock': '8'})

    def test_a_script_that_stops_halfway_draws_nothing(self):
        script = "draw('VDD', 0.5)\nx = values.missing"
        self.set_profile('MCU', {**MCU, 'script': script})
        [mcu] = self.add('MCU')
        line = self.line(mcu)
        self.assertEqual(line['inputs'][0]['profile']['current_a'], '0.016')
        self.assertTrue(line['problems'])


class CompanionTests(ProfileTestCase):
    def companions(self, **query):
        return {
            group['part_number']: group['companions']
            for group in self.get(f'projects/{self.project}/companions', **query)['parts']
        }

    def test_an_led_resistor_follows_the_rail(self):
        led = next(template for template in TEMPLATES if template['key'] == 'led')
        self.add_part('LED', component_type='LEDs', description='LED RED 0603', led_color='Red', size_code='0603')
        self.call('PUT', 'part/values', data={'values': {'forward_v': '2.1', 'current_a': '20 mA'}}, id='LED')
        self.set_profile('LED', led['profile'], add_companions=led['companions'])
        self.post('parts', {**RESISTOR, 'id': 'R150', 'description': '150R', 'resistance_ohm': '150', 'quantity': 10})
        _usb, line = self.add('USB', 'LED')
        [resistor] = self.companions()['LED']
        self.assertFalse(resistor['is_needed'])
        self.call('PATCH', f'projects/{self.project}/power/loads/{line}', data={'rail_id': self.rails()['5 V']['id']})
        [resistor] = self.companions()['LED']
        self.assertTrue(resistor['is_needed'])
        self.assertEqual(resistor['ideal'], '150')
        self.assertEqual(resistor['choices'][0]['resistance_ohm'], '150')
        self.assertAlmostEqual(self.rails()['5 V']['current_a'], 0.02)

    def test_a_condition_decides_whether_a_companion_is_needed(self):
        self.add_part('BUCK')
        self.set_profile('BUCK', {'inputs': [{'key': 'VIN', 'label': 'Input'}]})
        rows = [
            {'type': 'Capacitors', 'value': '47uF', 'purpose': 'Bulk', 'condition': 'inputs.VIN.voltage > 12'},
            {'type': 'Capacitors', 'value': '100nF', 'purpose': 'Decoupling'},
        ]
        for row in rows:
            self.post('part/companions', row, id='BUCK')
        _usb, buck = self.add('USB', 'BUCK')
        self.call('PATCH', f'projects/{self.project}/power/loads/{buck}', data={'rail_id': self.rails()['5 V']['id']})
        bulk, decoupling = self.companions()['BUCK']
        self.assertEqual((bulk['is_needed'], bulk['needed'], decoupling['is_needed']), (False, 0, True))
        self.assertIn('only if inputs.VIN.voltage > 12', bulk['text'])

    def test_a_companion_with_a_broken_formula_says_so(self):
        self.post('part/companions', {'type': 'Resistors', 'formula': 'params.r * 2', 'purpose': 'Pull-up'}, id='MCU')
        self.add('MCU')
        [row] = self.companions()['MCU']
        self.assertIn('params has no r', row['problem'])
        self.assertIsNone(row['search'])
        refused = self.post(
            'part/companions', {'type': 'Resistors', 'formula': 'import os', 'purpose': 'x'}, 400, id='MCU'
        )
        self.assertIn('not a formula', refused['error'])

    def test_a_script_adds_companions_and_the_project_may_have_them(self):
        script = "for pin in range(2):\n    companion('Capacitors', 100e-9, f'VDD pin {pin + 1}')"
        self.set_profile('MCU', {**MCU, 'script': script})
        self.post('parts', {**CAPACITOR, 'id': 'C100N', 'description': '100nF', 'quantity': 50})
        cap = 'C100N'
        self.add('MCU', {'component_id': cap, 'quantity': 2})
        rows = self.companions()['MCU']
        self.assertEqual([row['purpose'] for row in rows], ['VDD pin 1', 'VDD pin 2'])
        self.assertTrue(all(row['is_from_script'] and row['covered_by']['part_number'] == cap for row in rows))

    def test_a_project_used_as_a_part_has_companions_too(self):
        module = self.post('projects', {'name': 'Charger'})['id']
        self.post(
            f'projects/{module}/own-companions', {'type': 'Capacitors', 'value': '10uF', 'purpose': 'At its input'}
        )
        self.add({'module_id': module, 'quantity': 2})
        [row] = self.companions()['Charger'] if 'Charger' in self.companions() else self.companions()[None]
        self.assertEqual((row['purpose'], row['needed']), ('At its input', 2))

    def test_a_project_can_have_its_own_profile(self):
        module = self.post('projects', {'name': 'Sensor board'})['id']
        profile = {'inputs': [{'key': 'VCC', 'label': 'Power', 'current': '12 mA'}]}
        self.call('PUT', f'projects/{module}/profile', data={'profile': profile})
        self.assertTrue(self.get(f'projects/{module}/profile')['is_own'])
        _usb, line = self.add('USB', {'module_id': module, 'quantity': 3})
        self.call('PATCH', f'projects/{self.project}/power/loads/{line}', data={'rail_id': self.rails()['5 V']['id']})
        self.assertAlmostEqual(self.rails()['5 V']['current_a'], 0.036)
