"""Where the power of a project goes: from its sources through its rails to its parts, and to heat."""

from helpers import AppTestCase


class FlowTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.post('projects', {'name': 'Sensor'})['id']
        for part in ('MCU', 'RADIO', 'LED'):
            self.add_part(part)
        rows = [
            {'component_id': part, 'quantity': quantity} for part, quantity in (('MCU', 1), ('RADIO', 2), ('LED', 1))
        ]
        mcu, radio, led = self.post(f'projects/{self.project}/parts', {'parts': rows})['ids']
        self.lines = {'MCU': mcu, 'RADIO': radio, 'LED': led}
        rails = f'projects/{self.project}/power/rails'
        battery = {'name': 'Battery', 'kind': 'source', 'voltage_v': '4', 'battery_mah': '1000'}
        self.battery = self.post(rails, battery)['id']
        linear = {
            'name': '3.3 V',
            'kind': 'linear',
            'voltage_v': '3.3',
            'fed_by': self.battery,
            'own_current_a': '1 mA',
        }
        self.linear = self.post(rails, linear)['id']
        buck = {
            'name': '1.8 V',
            'kind': 'switching',
            'voltage_v': '1.8',
            'fed_by': self.battery,
            'efficiency_percent': '90',
        }
        self.buck = self.post(rails, buck)['id']
        self.load('MCU', rail_id=self.linear, current_a='10 mA', sleep_current_a='10 uA', active_percent='10')
        self.load('RADIO', rail_id=self.buck, current_a='20 mA')
        self.load('LED', rail_id=self.battery, current_a='5 mA')

    def load(self, part, **fields):
        self.call('PATCH', f'projects/{self.project}/power/loads/{self.lines[part]}', None, fields)

    def flow(self, status=None, **query):
        return self.get(f'projects/{self.project}/power/flow', status, **query)

    def links(self, flow):
        return {(link['source'], link['target']): link for link in flow['links']}

    def test_the_power_flows_from_the_battery_to_the_parts_and_to_heat(self):
        flow = self.flow()
        links = self.links(flow)
        battery, linear, buck = (f'rail:{rail}' for rail in (self.battery, self.linear, self.buck))
        # The linear regulator passes its current on, and takes its own on top.
        self.assertAlmostEqual(links[(battery, linear)]['current_a'], 0.011)
        self.assertAlmostEqual(links[(battery, linear)]['power_w'], 0.044)
        self.assertAlmostEqual(links[(linear, f'part:{self.lines["MCU"]}')]['power_w'], 0.033)
        self.assertAlmostEqual(links[(linear, 'heat')]['power_w'], 0.011)
        # The buck gives 2 × 20 mA at 1.8 V with 90 %.
        self.assertAlmostEqual(links[(buck, f'part:{self.lines["RADIO"]}')]['power_w'], 0.072)
        self.assertAlmostEqual(links[(battery, buck)]['power_w'], 0.08)
        self.assertAlmostEqual(links[(buck, 'heat')]['power_w'], 0.008)
        self.assertAlmostEqual(links[(battery, f'part:{self.lines["LED"]}')]['power_w'], 0.02)
        self.assertAlmostEqual(flow['total_w'], 0.144)
        self.assertAlmostEqual(flow['delivered_w'], 0.125)
        self.assertAlmostEqual(flow['heat_w'], 0.019)
        self.assertAlmostEqual(flow['efficiency_percent'], 0.125 / 0.144 * 100)
        nodes = {node['id']: node for node in flow['nodes']}
        self.assertEqual(nodes[f'part:{self.lines["RADIO"]}']['label'], 'RADIO × 2')
        self.assertEqual(nodes[battery]['kind'], 'source')
        # What goes in comes out: the battery gives what its links carry.
        self.assertAlmostEqual(
            nodes[battery]['power_w'], sum(row['power_w'] for row in flow['links'] if row['source'] == battery)
        )

    def test_it_agrees_with_the_budget(self):
        budget = {rail['id']: rail for rail in self.get(f'projects/{self.project}/power')['rails']}
        nodes = {node['id']: node for node in self.flow()['nodes']}
        for rail_id, rail in budget.items():
            self.assertAlmostEqual(nodes[f'rail:{rail_id}']['current_a'], rail['current_a'])

    def test_on_average_a_sleeping_part_draws_less(self):
        links = self.links(self.flow(mode='average'))
        mcu = links[(f'rail:{self.linear}', f'part:{self.lines["MCU"]}')]
        self.assertAlmostEqual(mcu['current_a'], 0.001 + 0.000009)

    def test_a_wrong_mode_is_refused(self):
        self.assertIn('active or average', self.flow(400, mode='peak')['error'])
        self.get('projects/999/power/flow', 404)

    def test_a_part_on_no_rail_and_an_empty_project_have_no_flow(self):
        self.load('LED', rail_id='')
        flow = self.flow()
        self.assertNotIn(f'part:{self.lines["LED"]}', {node['id'] for node in flow['nodes']})
        empty = self.post('projects', {'name': 'Empty'})['id']
        shown = self.get(f'projects/{empty}/power/flow')
        self.assertEqual((shown['nodes'], shown['links'], shown['efficiency_percent']), ([], [], None))
