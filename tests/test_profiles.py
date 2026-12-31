"""Profiles of parts and projects: several inputs and outputs, parameters, formulas, scripts and companions."""

import re
import sqlite3
from contextlib import closing
from unittest.mock import patch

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
            ({'outputs': [{'key': 'O', 'kind': 'nuclear'}]}, 'source, linear, switching or passthrough'),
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
        # It has two, so the project chooses.
        self.assertEqual({'5 V'}, set(self.rails()))
        path = f'projects/{self.project}/power/outputs/{dual}'
        self.call('PUT', path, data={'outputs': [row['key'] for row in DUAL['outputs']]})
        self.assertEqual({'5 V', '3.3 V', '1.8 V'}, set(self.rails()))
        return dual

    def test_a_renamed_output_leaves_its_old_rail_as_one_of_its_own(self):
        dual = self.dual()
        old = self.rails()['1.8 V']
        self.set_profile('DUAL', {**DUAL, 'outputs': [DUAL['outputs'][0], {**DUAL['outputs'][1], 'key': 'AUX2'}]})
        rails = [rail for rail in self.power()['rails'] if rail['voltage_v'] == '1.8']
        self.assertEqual([(rail['id'], rail['line_id'], rail['output_key']) for rail in rails], [(old['id'], None, '')])
        self.assertEqual([row['is_used'] for row in self.line(dual)['outputs']], [True, False])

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


PINS = {
    'inputs': [{'key': 'VDD', 'label': 'Supply', 'min_v': '2 V', 'max_v': '3.6 V', 'current': '5 mA'}],
    'outputs': [
        {'key': f'PIN{pin}', 'label': f'Pin {pin}', 'kind': 'passthrough', 'from': 'VDD', 'max_current': '20 mA'}
        for pin in (1, 4, 5)
    ],
}


class PassthroughTests(ProfileTestCase):
    """Outputs that only pass their input on, such as the pins of a microcontroller, and choosing among them."""

    def setUp(self):
        super().setUp()
        self.set_profile('MCU', PINS)
        _usb, ldo, self.mcu = self.add('USB', 'LDO', 'MCU')
        five = self.rails()['5 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{ldo}', data={'rail_id': five})
        self.call(
            'PATCH', f'projects/{self.project}/power/loads/{self.mcu}', data={'rail_id': self.rails()['3.3 V']['id']}
        )

    def choose(self, *outputs, status=None):
        path = f'projects/{self.project}/power/outputs/{self.mcu}'
        return self.call('PUT', path, status, {'outputs': list(outputs)})

    def test_only_the_chosen_pins_make_a_rail(self):
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})
        self.assertEqual([row['is_used'] for row in self.line(self.mcu)['outputs']], [False] * 3)
        self.choose('PIN1', 'PIN4')
        rails = self.rails()
        self.assertEqual(set(rails), {'5 V', '3.3 V', 'Pin 1', 'Pin 4'})
        self.assertEqual((rails['Pin 4']['voltage_v'], rails['Pin 4']['kind']), ('3.3', 'passthrough'))
        self.assertEqual(self.power()['checks'], [])
        self.choose('PIN4')
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V', 'Pin 4'})
        self.assertEqual([row['is_used'] for row in self.line(self.mcu)['outputs']], [False, True, False])

    def test_a_pin_draws_through_its_part(self):
        self.choose('PIN4')
        self.add_part('SENSOR')
        [sensor] = self.add('SENSOR')
        pin = self.rails()['Pin 4']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{sensor}', data={'rail_id': pin, 'current_a': '10 mA'})
        rails = self.rails()
        self.assertAlmostEqual(rails['3.3 V']['current_a'], 0.015)
        self.assertAlmostEqual(rails['Pin 4']['taken_a'], 0.01)
        self.assertAlmostEqual(rails['Pin 4']['percent'], 50)
        # It cannot be turned off while it supplies something, and nothing else of the choice is saved then.
        self.assertIn('still supplies SENSOR', self.choose('PIN1', status=400)['error'])
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V', 'Pin 4'})

    def test_a_wrong_choice_is_refused(self):
        self.assertIn('no output PIN9', self.choose('PIN9', status=400)['error'])
        path = f'projects/{self.project}/power/outputs/{self.mcu}'
        self.assertIn('must be a list', self.call('PUT', path, 400, {'outputs': 'PIN1'})['error'])

    def test_a_pin_follows_the_voltage_of_its_part(self):
        self.choose('PIN4')
        values = {'regulator_type': 'linear', 'output_v': '2.5', 'output_max_a': '1 A'}
        self.call('PUT', 'part/values', data={'kind': 'regulator', 'values': values}, id='LDO')
        rails = self.rails()
        self.assertEqual((rails['Pin 4']['voltage_v'], rails['2.5 V']['voltage_v']), ('2.5', '2.5'))

    def test_the_only_output_needs_no_choice(self):
        self.add_part('SWITCH')
        self.set_profile('SWITCH', {**PINS, 'outputs': PINS['outputs'][:1]})
        [switch] = self.add('SWITCH')
        three = self.rails()['3.3 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{switch}', data={'rail_id': three})
        self.assertEqual(self.rails()['3.3 V SWITCH']['line_id'], switch)

    def test_several_regulators_in_one_part_start_off_too(self):
        linear = [{**row, 'kind': 'linear', 'voltage': '=inputs.VDD.voltage'} for row in PINS['outputs']]
        self.set_profile('MCU', {**PINS, 'outputs': linear})
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})
        self.choose('PIN4')
        self.assertIn('choose that as its kind', self.power()['checks'][0]['text'])
        self.set_profile('MCU', PINS)
        self.assertEqual(len(self.rails()), 3)
        self.assertEqual(self.power()['checks'], [])

    def make_rails_without_a_choice(self):
        """As the version before did: every pin has a rail. One is in use, and the user changed another."""
        self.choose('PIN1', 'PIN4', 'PIN5')
        self.add_part('SENSOR')
        [sensor] = self.add('SENSOR')
        rails = self.rails()
        self.call('PATCH', f'projects/{self.project}/power/loads/{sensor}', data={'rail_id': rails['Pin 4']['id']})
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('DELETE FROM project_rails_on')
            db.execute("UPDATE project_rails SET typed = 'max_current_a' WHERE id = ?", (rails['Pin 5']['id'],))
            db.commit()

    def test_unused_rails_from_before_the_choice_go_when_the_project_changes(self):
        self.make_rails_without_a_choice()
        self.call('PATCH', f'projects/{self.project}/power/loads/{self.mcu}', data={'active_percent': '50'})
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V', 'Pin 4', 'Pin 5'})
        self.assertEqual([row['is_used'] for row in self.line(self.mcu)['outputs']], [False, True, True])

    def test_unused_rails_from_before_the_choice_go_when_the_app_starts(self):
        self.make_rails_without_a_choice()
        with closing(sqlite3.connect(self.database)) as db:
            # As in an inventory from before that was cleaned up.
            db.execute("DELETE FROM settings WHERE name = 'unchosen_rails_dropped'")
            db.commit()
        self.restart()
        backups = list((self.folder / 'backups').glob('before-upgrade-*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V', 'Pin 4', 'Pin 5'})
        # Nothing that was chosen goes, and it happens only once.
        self.choose('PIN1', 'PIN4', 'PIN5')
        self.restart()
        self.assertEqual(len(self.rails()), 5)
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('DELETE FROM project_rails_on')
            db.commit()
        self.restart()
        self.assertEqual(len(self.rails()), 5)

    def test_undo_brings_the_choice_back(self):
        self.choose('PIN4')
        three = self.rails()['3.3 V']['id']
        removed = self.delete(f'projects/{self.project}/parts/{self.mcu}')
        self.assertNotIn('Pin 4', self.rails())
        row = {'component_id': 'MCU', 'quantity': 1, 'restore': removed['restore']}
        [again] = self.post(f'projects/{self.project}/parts', {'parts': [row]})['ids']
        self.call('PATCH', f'projects/{self.project}/power/loads/{again}', data={'rail_id': three})
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V', 'Pin 4'})

    def test_a_rail_of_this_kind_can_be_made_by_hand(self):
        three = self.rails()['3.3 V']['id']
        path = f'projects/{self.project}/power/rails'
        form = {'name': 'Switched', 'kind': 'passthrough', 'fed_by': str(three)}
        self.call('POST', path, data=form)
        self.assertEqual(self.rails()['Switched']['voltage_v'], '3.3')
        wrong = self.call('POST', path, 400, {**form, 'voltage_v': '5'})
        self.assertIn('only passes on the 3.3 V', wrong['error'])

    def test_pins_are_not_what_a_project_gives(self):
        self.choose('PIN4')
        self.assertEqual(self.get(f'projects/{self.project}/values')['suggested']['output_v'], '3.3 V')

    def test_an_inventory_of_the_version_before_takes_the_new_kind(self):
        old = "kind TEXT NOT NULL CHECK (kind IN ('source', 'linear', 'switching')),"
        with closing(sqlite3.connect(self.database)) as db:
            rows = db.execute('SELECT * FROM project_rails').fetchall()
            loads = db.execute('SELECT * FROM project_loads').fetchall()
            schema = db.execute("SELECT sql FROM sqlite_master WHERE name = 'project_rails'").fetchone()[0]
            schema = re.sub(r'-- source, linear.*\n\s*kind TEXT NOT NULL,', old, schema)
            self.assertIn(old, schema)
            db.execute('DROP TABLE project_rails')
            db.execute(schema)
            db.executemany(f'INSERT INTO project_rails VALUES ({", ".join("?" for _ in rows[0])})', rows)
            db.execute('DROP TABLE project_rails_on')
            db.commit()
        self.restart()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT * FROM project_rails').fetchall(), rows)
            self.assertEqual(db.execute('SELECT * FROM project_loads').fetchall(), loads)
            # The copy has its index right away, not only after the next start.
            index = "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'idx_project_rails_project'"
            self.assertIsNotNone(db.execute(index).fetchone())
        self.choose('PIN4')
        self.assertIn('Pin 4', self.rails())


class ConnectTests(ProfileTestCase):
    MCU = {
        'inputs': [
            {'key': 'VDD', 'label': 'Main', 'min_v': '1.8 V', 'max_v': '3.6 V', 'current': '50 mA'},
            {'key': 'VBUS', 'label': 'USB', 'min_v': '4.4 V', 'max_v': '5.5 V', 'current': '10 mA'},
        ]
    }

    def connect_all(self):
        return self.post(f'projects/{self.project}/power/connect')

    def inputs(self, line_id):
        return {row['key']: row for row in self.line(line_id)['inputs']}

    def test_inputs_go_on_the_only_rail_that_suits_them(self):
        self.set_profile('MCU', self.MCU)
        _usb, ldo, mcu = self.add('USB', 'LDO', 'MCU')
        self.assertEqual(self.inputs(mcu)['VBUS']['fitting'], [self.rails()['5 V']['id']])
        self.assertEqual(self.inputs(mcu)['VDD']['fitting'], [])
        abouts = {(row['about'], row['line_id']) for row in self.power()['checks']}
        self.assertEqual(abouts, {('LDO', ldo), ('MCU', mcu)})
        # The 3.3 V rail is only there after the regulator is connected.
        reply = self.connect_all()
        self.assertEqual([row['part'] for row in reply['connected']], ['LDO', 'MCU', 'MCU'])
        rails = self.rails()
        self.assertEqual(self.inputs(mcu)['VDD']['rail_id'], rails['3.3 V']['id'])
        self.assertEqual(self.inputs(mcu)['VBUS']['rail_id'], rails['5 V']['id'])
        self.assertAlmostEqual(rails['5 V']['current_a'], 0.06)
        self.assertEqual(self.power()['checks'], [])
        self.assertIn('Nothing was connected', self.connect_all()['message'])

    def test_an_input_with_a_choice_or_without_a_range_is_left_alone(self):
        self.set_profile('MCU', {'inputs': [{'key': 'VDD', 'label': 'Main', 'min_v': '3 V', 'max_v': '5.5 V'}]})
        self.add_part('PLAIN')
        _usb, _ldo, mcu, plain = self.add('USB', 'LDO', 'MCU', 'PLAIN')
        self.connect_all()
        self.assertIsNone(self.inputs(mcu)['VDD']['rail_id'])
        self.assertEqual(len(self.inputs(mcu)['VDD']['fitting']), 2)
        self.assertIsNone(self.line(plain)['inputs'][0]['rail_id'])

    def test_what_was_typed_stays_when_an_input_is_connected(self):
        self.set_profile('MCU', self.MCU)
        _usb, mcu = self.add('USB', 'MCU')
        self.connect(mcu, 'VBUS', current_a='100 mA')
        self.connect(mcu, 'VBUS', rail_id='')
        self.connect_all()
        self.assertAlmostEqual(self.rails()['5 V']['current_a'], 0.1)

    def test_a_regulator_is_never_put_behind_itself(self):
        _usb, ldo = self.add('USB', 'LDO')
        five = self.rails()['5 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{ldo}', data={'rail_id': five})
        self.call('PATCH', f'projects/{self.project}/power/loads/{ldo}', data={'rail_id': ''})
        self.assertEqual(self.line(ldo)['inputs'][0]['fitting'], [five])

    def test_a_linear_regulator_needs_more_than_it_gives(self):
        self.call(
            'PUT',
            'part/values',
            data={'kind': 'source', 'values': {'source_v': '3.3', 'source_max_a': '1 A'}},
            id='USB',
        )
        _usb, ldo = self.add('USB', 'LDO')
        self.assertEqual(self.line(ldo)['inputs'][0]['fitting'], [])
        self.assertEqual(self.connect_all()['connected'], [])
        # By hand it is possible, with a warning.
        rail = self.rails()['3.3 V']['id']
        self.call('PATCH', f'projects/{self.project}/power/loads/{ldo}', data={'rail_id': rail})
        self.assertIn('cannot make 3.3 V from 3.3 V', ' '.join(row['text'] for row in self.power()['checks']))

    def test_the_dropout_of_a_linear_regulator_counts(self):
        def fitting(volts, **values):
            source = {'source_v': volts, 'source_max_a': '1 A'}
            self.call('PUT', 'part/values', data={'kind': 'source', 'values': source}, id='USB')
            values = {'regulator_type': 'linear', 'output_v': '3.3', 'input_max_v': '15 V', **values}
            self.call('PUT', 'part/values', data={'kind': 'regulator', 'values': values}, id='LDO')
            return len(self.line(ldo)['inputs'][0]['fitting'])

        _usb, ldo = self.add('USB', 'LDO')
        self.assertEqual((fitting('3.5'), fitting('3.6')), (0, 1))
        # Its lowest input voltage says more than the usual dropout, but it still cannot give what it gets.
        self.assertEqual(fitting('3.5', input_min_v='3.4'), 1)
        self.assertEqual(fitting('3.3', input_min_v='2.5'), 0)

    def test_connecting_always_ends(self):
        _usb, _ldo = self.add('USB', 'LDO')
        with patch('component_inventory.api.power.save_input'), self.assertRaisesRegex(RuntimeError, 'an end'):
            self.connect_all()
        # Nothing is locked or half done.
        self.assertEqual(len(self.connect_all()['connected']), 1)

    def test_the_checks_list_an_overloaded_rail_and_a_wrong_voltage_once(self):
        self.set_profile('MCU', self.MCU)
        _usb, mcu = self.add('USB', 'MCU')
        five = self.rails()['5 V']['id']
        self.connect(mcu, 'VDD', rail_id=five, current_a='2 A')
        self.connect(mcu, 'VBUS', rail_id=five)
        checks = [(row['about'], row['text']) for row in self.power()['checks']]
        self.assertIn(('5 V', 'The parts on it draw more than it can give.'), checks)
        self.assertEqual(len([text for _about, text in checks if 'takes at most 3.6 V' in text]), 1)
        self.assertEqual(len(checks), 2)

    def test_formulas_that_never_settle_are_a_problem(self):
        self.set_profile(
            'MCU', {'inputs': [{'key': 'VDD', 'label': 'Main', 'current': '=2 * inputs.VDD.voltage / 100'}]}
        )
        profile = {
            'inputs': [{'key': 'IN', 'label': 'In'}],
            'outputs': [
                {
                    'key': 'OUT',
                    'label': 'Out',
                    'kind': 'linear',
                    'from': 'IN',
                    'voltage': '=1 if outputs.OUT.current > 0.03 else 2',
                }
            ],
        }
        self.add_part('ODD')
        self.set_profile('ODD', profile)
        _usb, odd, mcu = self.add('USB', 'ODD', 'MCU')
        self.connect(odd, 'IN', rail_id=self.rails()['5 V']['id'])
        self.assertEqual(self.power()['problems'], [])
        made = next(rail for rail in self.power()['rails'] if rail['made_by'] == 'ODD')
        self.connect(mcu, 'VDD', rail_id=made['id'])
        self.assertIn('never settle', self.power()['problems'][0])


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

    def test_a_listed_piece_covers_only_one_companion(self):
        self.post('parts', {**CAPACITOR, 'id': 'C100N', 'description': '100nF', 'quantity': 50})
        for purpose in ('At VDD', 'At VDDA'):
            row = {'type': 'Capacitors', 'value': '100nF', 'purpose': purpose, 'quantity': '2'}
            self.post('part/companions', row, id='MCU')
        self.add('MCU', {'component_id': 'C100N', 'quantity': 3})
        rows = self.companions(units=5)['MCU']
        self.assertEqual([(row['state'], row['short']) for row in rows], [('covered', 0), ('short', 1)])
        self.assertEqual(rows[1]['needed'], 10)
        # What is short can be added to the line that is there.
        self.add({'component_id': 'C100N', 'quantity': 1})
        self.assertEqual([row['state'] for row in self.companions()['MCU']], ['covered', 'covered'])

    def test_a_companion_to_buy_is_covered_once_it_is_listed(self):
        self.post('part/companions', {'type': 'Resistors', 'value': '10k', 'purpose': 'Pull-up'}, id='MCU')
        self.post('part/companions', {'type': 'Others', 'name': '8 MHz crystal', 'purpose': 'Clock'}, id='MCU')
        self.add('MCU')
        rows = self.companions()['MCU']
        self.assertEqual([(row['state'], row['choices']) for row in rows], [('open', []), ('open', [])])
        self.add(*({'part_number': row['text'], 'quantity': row['short']} for row in rows))
        rows = self.companions()['MCU']
        self.assertEqual([row['state'] for row in rows], ['covered', 'covered'])
        self.assertIsNone(rows[0]['covered_by']['component_id'])

    def test_a_project_can_do_without_a_companion(self):
        self.post('part/companions', {'type': 'Resistors', 'value': '10k', 'purpose': 'Pull-up'}, id='MCU')
        script = "companion('Capacitors', 100e-9, 'Decoupling')"
        self.set_profile('MCU', {**MCU, 'script': script})
        [line] = self.add('MCU')
        path = f'projects/{self.project}/companions/skipped'
        for row in self.companions()['MCU']:
            self.call('PUT', path, data={'line_id': line, 'key': row['key'], 'is_skipped': True})
        self.assertEqual([row['state'] for row in self.companions()['MCU']], ['skipped', 'skipped'])
        # Undo brings that back with the part.
        restore = self.delete(f'projects/{self.project}/parts/{line}')['restore']
        [line] = self.add({'component_id': 'MCU', 'quantity': 1, 'restore': restore})
        rows = self.companions()['MCU']
        self.assertEqual([row['state'] for row in rows], ['skipped', 'skipped'])
        self.call('PUT', path, data={'line_id': line, 'key': rows[0]['key'], 'is_skipped': False})
        self.assertEqual([row['state'] for row in self.companions()['MCU']], ['open', 'skipped'])
        self.call('PUT', path, 404, {'line_id': line, 'key': '999', 'is_skipped': True})

    def test_a_named_companion_is_found_by_its_words(self):
        self.add_part('ABM8-8', description='CRYSTAL 8.0000MHZ 18PF SMD')
        self.add_part('ABM8-16', description='CRYSTAL 16.0000MHZ 8PF SMD')
        self.post('part/companions', {'type': 'Others', 'name': '8 MHz crystal', 'purpose': 'Clock'}, id='MCU')
        self.add('MCU', 'ABM8-16')
        [row] = self.companions()['MCU']
        self.assertEqual((row['state'], [part['id'] for part in row['choices']]), ('open', ['ABM8-8']))
        self.add('ABM8-8')
        [row] = self.companions()['MCU']
        self.assertEqual((row['state'], row['covered_by']['part_number']), ('covered', 'ABM8-8'))

    def test_the_user_says_which_part_is_a_companion(self):
        self.add_part('X1', description='QUARTZ 8M')
        self.post('part/companions', {'type': 'Others', 'name': '8 MHz crystal', 'purpose': 'Clock'}, id='MCU')
        mcu, quartz = self.add('MCU', 'X1')
        path = f'projects/{self.project}/companions/covered'
        [row] = self.companions()['MCU']
        self.assertEqual(row['state'], 'open')
        choice = {'line_id': mcu, 'key': row['key'], 'covered_by': quartz}
        self.call('PUT', path, 400, {**choice, 'covered_by': mcu})
        self.call('PUT', path, 404, {**choice, 'covered_by': 999})
        self.call('PUT', path, data=choice)

        def covered():
            [row] = self.companions()['MCU']
            return row['state'], bool(row['covered_by'] and row['covered_by']['is_chosen'])

        self.assertEqual(covered(), ('covered', True))
        # Undo brings it back, whichever of the two was removed.
        for part, line in (('X1', quartz), ('MCU', mcu)):
            restore = self.delete(f'projects/{self.project}/parts/{line}')['restore']
            [new] = self.add({'component_id': part, 'quantity': 1, 'restore': restore})
            self.assertEqual(covered(), ('covered', True))
        self.call('PUT', path, data={'line_id': new, 'key': row['key'], 'covered_by': ''})
        self.assertEqual(covered(), ('open', False))

    def test_equal_companions_of_a_script_are_told_apart(self):
        script = "companion('Capacitors', 100e-9, 'Decoupling')\ncompanion('Capacitors', 1e-6, 'Decoupling')"
        self.set_profile('MCU', {**MCU, 'script': script})
        [line] = self.add('MCU')
        rows = self.companions()['MCU']
        skip = {'line_id': line, 'key': rows[1]['key'], 'is_skipped': True}
        self.call('PUT', f'projects/{self.project}/companions/skipped', data=skip)
        self.assertEqual([row['state'] for row in self.companions()['MCU']], ['open', 'skipped'])

    def test_undo_leaves_out_what_is_not_a_list(self):
        self.add({'component_id': 'MCU', 'quantity': 1, 'restore': {'made_rails': 3, 'inputs': 'x', 'params': []}})
        self.assertEqual(len(self.power()['loads']), 1)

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


class FollowingTests(ProfileTestCase):
    """A rail that only passes on the voltage of the one before it follows when that one changes."""

    def setUp(self):
        super().setUp()
        self.path = f'projects/{self.project}/power/rails'
        battery = {'name': 'Battery', 'kind': 'source', 'voltage_v': '5'}
        self.battery = self.post(self.path, battery)['id']

    def change_battery(self, voltage, status=None):
        form = {'name': 'Battery', 'kind': 'source', 'voltage_v': voltage}
        return self.call('PUT', f'{self.path}/{self.battery}', status, form)

    def test_a_load_switch_follows_its_feeder(self):
        self.add_part('SWITCH')
        self.set_profile('SWITCH', {**PINS, 'inputs': [{'key': 'VDD', 'label': 'In'}], 'outputs': PINS['outputs'][:1]})
        [switch] = self.add('SWITCH')
        self.call('PATCH', f'projects/{self.project}/power/loads/{switch}', data={'rail_id': self.battery})
        made = next(rail for rail in self.rails().values() if rail['line_id'] == switch)
        self.assertEqual(made['voltage_v'], '5')
        self.change_battery('3.7')
        made = next(rail for rail in self.rails().values() if rail['line_id'] == switch)
        self.assertEqual(made['voltage_v'], '3.7')
        self.assertEqual(self.power()['checks'], [])

    def test_a_rail_made_by_hand_follows_with_its_name(self):
        self.post(self.path, {'name': '5 V', 'kind': 'passthrough', 'fed_by': str(self.battery)})
        self.post(self.path, {'name': 'Lower', 'kind': 'passthrough', 'fed_by': str(self.battery), 'voltage_v': '3'})
        self.change_battery('3.7')
        rails = self.rails()
        self.assertEqual(rails['3.7 V']['voltage_v'], '3.7')
        # What was typed stays, unless it no longer works.
        self.assertEqual(rails['Lower']['voltage_v'], '3')
        self.assertIn('only passes on the 2.5 V', self.change_battery('2.5', status=400)['error'])
        self.assertEqual(self.rails()['3.7 V']['voltage_v'], '3.7')

    def test_a_regulator_behind_a_following_rail_must_still_work(self):
        through = self.post(self.path, {'name': '5 V', 'kind': 'passthrough', 'fed_by': str(self.battery)})['id']
        self.post(self.path, {'name': 'Four', 'kind': 'linear', 'fed_by': str(through), 'voltage_v': '4'})
        refused = self.change_battery('3.3', status=400)['error']
        # With the name that the rail still has.
        self.assertIn('cannot make 4 V from the 3.3 V of 5 V', refused)
        self.assertEqual(self.rails()['5 V']['voltage_v'], '5')
