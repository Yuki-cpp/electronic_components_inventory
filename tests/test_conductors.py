"""How wide traces and how thick cables must be: the curves, the voltage loss, and the rails of a project."""

import sqlite3
from contextlib import closing

from helpers import AppTestCase
from test_agents import AgentTestCase

from component_inventory import conductors
from component_inventory.conductors import DEFAULTS, find_sizes


def sizes(current, voltage=None, trace=None, cable=None, **options):
    return find_sizes(current, voltage, trace, cable, {**DEFAULTS, **options})


class SizeTests(AppTestCase):
    def test_the_heat_sets_the_width_as_in_other_calculators(self):
        # DigiKey's calculator gives 0.300 mm and 0.781 mm for 1 A, 10 °C and 1 oz.
        found = sizes(1)
        self.assertAlmostEqual(found['outer']['heat_width_mm'], 0.30, delta=0.005)
        self.assertAlmostEqual(found['inner']['heat_width_mm'], 0.78, delta=0.01)
        self.assertEqual((found['outer']['set_by'], found['inner']['width_mm']), ('heat', 0.8))
        self.assertIsNone(found['outer']['loss_v'])

    def test_the_newer_curves_need_less_on_an_inner_layer(self):
        found = sizes(1, standard='ipc-2152')
        self.assertAlmostEqual(found['outer']['heat_width_mm'], 0.28, delta=0.01)
        self.assertAlmostEqual(found['inner']['heat_width_mm'], 0.25, delta=0.01)

    def test_the_rise_is_the_reverse_of_the_width(self):
        for standard in conductors.STANDARDS:
            for layer in ('outer', 'inner'):
                for copper in conductors.COPPER_WEIGHTS:
                    with self.subTest(standard=standard, layer=layer, copper=copper):
                        width = conductors.heat_width(layer, 3, 20, copper, standard)
                        self.assertAlmostEqual(conductors.temperature_rise(layer, 3, width, copper, standard), 20)

    def test_the_current_is_the_reverse_of_the_width(self):
        for standard in conductors.STANDARDS:
            for layer in ('outer', 'inner'):
                with self.subTest(standard=standard, layer=layer):
                    width = conductors.heat_width(layer, 3, 20, '1', standard)
                    self.assertAlmostEqual(conductors.heat_current(layer, width, 20, '1', standard), 3)

    def test_a_width_gives_the_current_it_can_carry(self):
        found = self.get('calculators/width', solve='current', width='0.3 mm', awg='22 AWG', voltage='5', trace='50')
        self.assertIsNone(found['sizes'])
        outer, inner, cable = (found['currents'][name] for name in ('outer', 'inner', 'cable'))
        # The same 1 A as the other way round, from DigiKey's calculator.
        self.assertAlmostEqual(outer['current_a'], 1, delta=0.01)
        self.assertAlmostEqual(inner['current_a'], 0.5, delta=0.01)
        self.assertAlmostEqual(outer['loss_v'], 0.087, delta=0.001)
        self.assertEqual((cable['awg'], round(cable['rated_a'], 2), cable['loss_v']), (22, 0.92, None))
        self.assertTrue(self.get('calculators/width', solve='current', width='0.1')['currents']['outer']['is_thinner'])
        self.assertIsNone(self.get('calculators/width', solve='current', width='1')['currents']['cable'])
        # The most voltage loss does not count for it, so a wrong one is no problem.
        self.assertEqual(self.get('calculators/width', solve='current', width='1', max_loss_percent='x')['errors'], [])
        for values, message in (
            ({}, 'width of the trace'),
            ({'width': 'wide'}, 'width of the trace'),
            ({'width': '1', 'awg': '23'}, 'even steps'),
        ):
            with self.subTest(values=values):
                self.assertIn(message, ' '.join(self.get('calculators/width', solve='current', **values)['errors']))

    def test_more_copper_and_more_heat_need_less_width(self):
        usual = sizes(5)['outer']['width_mm']
        self.assertLess(sizes(5, copper_oz='2')['outer']['width_mm'], usual)
        self.assertLess(sizes(5, rise_c='30')['outer']['width_mm'], usual)

    def test_a_small_current_gets_what_a_board_maker_can_make(self):
        found = sizes('0.005', '3.3', '20')['outer']
        self.assertEqual((found['width_mm'], found['set_by']), (0.15, 'board'))

    def test_a_long_trace_gets_wider_until_the_loss_is_small_enough(self):
        found = sizes(1, '3.3', '200')['outer']
        self.assertEqual(found['set_by'], 'loss')
        self.assertLessEqual(found['loss_percent'], 3)
        self.assertGreater(found['loss_percent'], 2.7)
        # 200 mm of 1 mm wide and 35 µm thick copper has about 0.1 Ω.
        self.assertAlmostEqual(found['resistance_ohm'] * found['width_mm'], 0.1, delta=0.005)
        self.assertAlmostEqual(found['loss_w'], found['loss_v'])

    def test_what_the_curves_were_not_made_for_is_marked(self):
        self.assertFalse(sizes(5)['outer']['is_beyond'])
        self.assertTrue(sizes(40)['outer']['is_beyond'])
        self.assertTrue(sizes(15)['inner']['is_beyond'])

    def test_a_cable_follows_the_heat_and_the_loss(self):
        self.assertEqual(sizes('0.92')['cable']['awg'], 22)
        self.assertEqual(sizes('0.93')['cable']['awg'], 20)
        self.assertEqual(sizes(7, cable_use='air')['cable']['awg'], 22)
        self.assertAlmostEqual(sizes('0.92')['cable']['area_mm2'], 0.326, places=3)
        far = sizes('0.92', '5', None, '2000')['cable']
        self.assertEqual((far['awg'], far['set_by']), (20, 'loss'))
        # There and back.
        self.assertAlmostEqual(far['resistance_ohm'], 4 * 0.0333 * 1.08, delta=0.002)
        self.assertIsNone(sizes(60, cable_use='air')['cable'])


class CalculatorTests(AppTestCase):
    def test_values_can_be_typed_in_any_common_way(self):
        found = self.get('calculators/width', current='500m', voltage='3V3', trace='5 cm', cable='0.5 m')
        self.assertEqual(found['errors'], [])
        self.assertEqual(
            found['sizes'], self.get('calculators/width', current='0.5', voltage='3.3', trace='50', cable='50')['sizes']
        )

    def test_what_is_wrong_is_said(self):
        for values, message in (
            ({}, 'Enter the current'),
            ({'current': '1', 'voltage': 'x'}, 'Enter the voltage'),
            ({'current': '1', 'trace': '-5'}, 'length of the trace'),
            ({'current': '1', 'cable': '200 m'}, 'length of the cable'),
            ({'current': '1', 'rise_c': '0'}, 'from 1 to 100'),
            ({'current': '1', 'max_loss_percent': ''}, 'voltage loss'),
            ({'current': '1', 'copper_oz': '7'}, 'copper_oz must be'),
        ):
            with self.subTest(values=values):
                found = self.get('calculators/width', **values)
                self.assertIsNone(found['sizes'])
                self.assertIn(message, ' '.join(found['errors']))


class ProjectCase:
    def make_project(self):
        self.project = self.post('projects', {'name': 'Sensor'})['id']
        [line] = self.post(f'projects/{self.project}/parts', {'parts': [{'part_number': 'RADIO', 'quantity': 2}]})[
            'ids'
        ]
        rails = f'projects/{self.project}/power/rails'
        self.source = self.post(rails, {'name': 'Battery', 'kind': 'source', 'voltage_v': '5'})['id']
        self.rail = self.post(
            rails, {'name': '3.3 V', 'kind': 'linear', 'voltage_v': '3.3', 'fed_by': str(self.source)}
        )['id']
        self.call(
            'PATCH',
            f'projects/{self.project}/power/loads/{line}',
            data={'rail_id': str(self.rail), 'current_a': '500 mA'},
        )
        self.path = f'projects/{self.project}/power/widths'

    def rails(self, project=None):
        found = self.get(f'projects/{project or self.project}/power/widths')
        return {rail['name']: rail for rail in found['rails']}


class RailTests(ProjectCase, AppTestCase):
    def setUp(self):
        super().setUp()
        self.make_project()

    def test_each_rail_gets_the_widths_for_all_that_is_on_it(self):
        rails = self.rails()
        self.assertEqual([rail['current_a'] for rail in rails.values()], [1, 1])
        self.assertEqual(rails['3.3 V']['sizes'], sizes(1, '3.3'))

    def test_a_rail_without_a_current_has_no_sizes(self):
        self.post(f'projects/{self.project}/power/rails', {'name': 'USB', 'kind': 'source', 'voltage_v': '5'})
        self.assertIsNone(self.rails()['USB']['sizes'])

    def test_lengths_and_options_are_saved_and_copied(self):
        self.call('PATCH', f'{self.path}/{self.rail}', data={'trace_mm': '8 cm'})
        self.call('PATCH', f'{self.path}/{self.rail}', data={'cable_mm': '30'})
        self.call('PATCH', self.path, data={'copper_oz': '2'})
        self.call('PATCH', self.path, data={'rise_c': '20 °C'})
        expected = sizes(1, '3.3', '80', '300', copper_oz='2', rise_c='20')
        self.assertEqual(self.rails()['3.3 V']['sizes'], expected)
        copy = self.post(f'projects/{self.project}/copy', {'name': 'Sensor 2'})['id']
        self.assertEqual(self.rails(copy)['3.3 V']['sizes'], expected)
        # Changing the rail keeps them.
        self.call(
            'PUT',
            f'projects/{self.project}/power/rails/{self.rail}',
            data={'name': '3.0 V', 'kind': 'linear', 'voltage_v': '3', 'fed_by': str(self.source)},
        )
        self.assertEqual(self.rails()['3.0 V']['trace_mm'], '80')
        self.call('PATCH', f'{self.path}/{self.rail}', data={'trace_mm': ''})
        self.assertIsNone(self.rails()['3.0 V']['trace_mm'])

    def test_what_is_wrong_is_refused(self):
        self.assertIn('length of the trace', self.refused('PATCH', f'{self.path}/{self.rail}', {'trace_mm': 'far'}))
        self.assertIn('Give the length', self.refused('PATCH', f'{self.path}/{self.rail}', {}))
        self.assertIn('no longer', self.refused('PATCH', f'{self.path}/99', {'trace_mm': '5'}, status=404))
        self.assertIn('rise', self.refused('PATCH', self.path, {'rise_c': '500'}))

    def test_an_inventory_from_before_gets_the_columns(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('ALTER TABLE project_rails DROP COLUMN cable_mm')
            db.execute('DROP TABLE project_conductors')
            db.commit()
        self.restart()
        self.assertEqual(self.rails()['3.3 V']['sizes'], sizes(1, '3.3'))


class AgentWidthTests(ProjectCase, AgentTestCase):
    def test_an_agent_can_work_out_and_set_widths(self):
        self.assertEqual(self.use('calculate_trace_width', current='1 A')['outer'], sizes(1)['outer'])
        self.assertIn('Enter the current', self.use_wrongly('calculate_trace_width', current='much'))
        self.make_project()
        self.assertEqual(len(self.use('get_trace_widths', project_id=self.project)['rails']), 2)
        shown = self.use('set_trace_widths', project_id=self.project, rail_id=self.rail, trace_mm='5 cm', copper_oz='2')
        self.assertEqual(shown['options']['copper_oz'], '2')
        self.assertEqual(shown['rails'][1]['trace_mm'], '50')
        self.assertIn('rail_id', self.use_wrongly('set_trace_widths', project_id=self.project, trace_mm='5'))
        self.assertIn('what to change', self.use_wrongly('set_trace_widths', project_id=self.project))
