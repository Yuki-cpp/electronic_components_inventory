"""The power budget of a project: its rails, what the parts draw, and the battery life."""

import threading
import unittest
from unittest.mock import patch

from helpers import AppTestCase

from component_inventory.api import power


class PowerTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.new_project('Sensor')
        self.add_part('MCU')
        self.add_part('RADIO')
        self.lines = self.add_lines(self.project, ('MCU', 1), ('RADIO', 2))

    def new_project(self, name):
        return self.post('projects', {'name': name})['id']

    def add_lines(self, project, *parts):
        rows = [{'component_id': part, 'quantity': quantity} for part, quantity in parts]
        ids = self.post(f'projects/{project}/parts', {'parts': rows})['ids']
        return dict(zip((part for part, _quantity in parts), ids, strict=True))

    def path(self, rest=''):
        return f'projects/{self.project}/power{rest}'

    def source(self, **fields):
        data = {'name': 'Battery', 'kind': 'source', 'voltage_v': '4', 'battery_mah': '1000', **fields}
        return self.post(self.path('/rails'), data)['id']

    def regulator(self, fed_by, status=None, **fields):
        data = {'name': '3.3 V', 'kind': 'linear', 'voltage_v': '3.3', 'fed_by': fed_by, **fields}
        return self.post(self.path('/rails'), data, status)

    def load(self, part, status=None, **fields):
        return self.call('PATCH', self.path(f'/loads/{self.lines[part]}'), status, fields)

    def rails(self):
        return {rail['name']: rail for rail in self.get(self.path())['rails']}

    def loads(self):
        return {load['part_number']: load for load in self.get(self.path())['loads']}

    def test_a_project_without_rails_has_no_budget(self):
        shown = self.get(self.path())
        self.assertEqual((shown['rails'], shown['battery_hours']), ([], None))
        self.assertEqual([load['pieces'] for load in shown['loads']], [1, 2])

    def test_two_changes_at_once_are_both_kept(self):
        source = self.source()
        has_read, other_is_done = threading.Event(), threading.Event()
        read = power.get_load

        def read_slowly(line_id):
            load = read(line_id)
            if not has_read.is_set():
                has_read.set()
                # The other change can only finish here if it does not wait for this one.
                other_is_done.wait(0.5)
            return load

        other = self.signed_in_client()
        path = self.path(f'/loads/{self.lines["MCU"]}')
        thread = threading.Thread(
            target=self.call, args=('PATCH', path, None, {'rail_id': source}), kwargs={'client': other}
        )
        with patch.object(power, 'get_load', read_slowly):
            thread.start()
            self.assertTrue(has_read.wait(5))
            self.load('MCU', current_a='20 mA')
            other_is_done.set()
            thread.join()
        load = self.loads()['MCU']
        self.assertEqual((load['rail_id'], load['current_a']), (source, '0.02'))

    def test_a_linear_regulator_passes_the_current_on(self):
        source = self.source(max_current_a='100 mA')
        rail = self.regulator(source, own_current_a='1 mA', max_current_a='50m')['id']
        self.load('MCU', rail_id=rail, current_a='20 mA')
        self.load('RADIO', rail_id=rail, current_a='14.5')
        rails = self.rails()
        self.assertAlmostEqual(rails['3.3 V']['current_a'], 0.049)
        self.assertAlmostEqual(rails['3.3 V']['percent'], 98)
        self.assertEqual(rails['3.3 V']['state'], 'nearly-full')
        # It takes 50 mA at 4 V and gives 49 mA at 3.3 V.
        self.assertAlmostEqual(rails['3.3 V']['heat_w'], 0.05 * 4 - 0.049 * 3.3)
        self.assertAlmostEqual(rails['Battery']['current_a'], 0.05)
        self.assertEqual(rails['Battery']['state'], 'ok')
        self.assertAlmostEqual(self.get(self.path())['battery_hours'], 20)

    def test_a_switching_regulator_changes_the_current(self):
        source = self.source()
        rail = self.regulator(source, name='12 V', kind='switching', voltage_v='12', efficiency_percent='75')['id']
        self.load('MCU', rail_id=rail, current_a='100 mA')
        rails = self.rails()
        self.assertAlmostEqual(rails['Battery']['current_a'], 12 * 0.1 / (4 * 0.75))
        self.assertAlmostEqual(rails['12 V']['heat_w'], 1.2 / 0.75 - 1.2)
        self.assertEqual(rails['Battery']['state'], 'no-limit')

    def limits(self):
        return {name: (rail.get('limit_a'), rail['limited_by'], rail['state']) for name, rail in self.rails().items()}

    def test_a_rail_gives_no_more_than_the_one_that_feeds_it(self):
        source = self.source(max_current_a='500 mA')
        rail = self.regulator(source, own_current_a='5 mA', max_current_a='1 A')['id']
        self.assertEqual(self.limits()['3.3 V'], (0.495, 'feed', 'ok'))
        # What else is on the rail before it leaves less.
        self.load('RADIO', rail_id=source, current_a='100 mA')
        self.assertEqual(self.limits()['3.3 V'], (0.295, 'feed', 'ok'))
        # What it gives itself does not.
        self.load('MCU', rail_id=rail, current_a='295 mA')
        self.assertEqual(self.limits()['3.3 V'], (0.295, 'feed', 'nearly-full'))
        self.assertEqual(self.rails()['3.3 V']['percent'], 100)
        self.load('MCU', rail_id=rail, current_a='300 mA')
        self.assertEqual({state for _limit, _by, state in self.limits().values()}, {'over'})

    def test_the_regulator_sets_the_limit_if_it_gives_less(self):
        source = self.source(max_current_a='500 mA')
        self.regulator(source, max_current_a='150 mA')
        self.assertEqual(self.limits()['3.3 V'], (0.15, 'rating', 'ok'))

    def test_a_limit_goes_through_every_regulator(self):
        source = self.source(voltage_v='12', max_current_a='1 A')
        # From 12 W, 90% are left, which is more current at a lower voltage.
        buck = self.regulator(source, name='5 V', kind='switching', voltage_v='5', efficiency_percent='90')['id']
        last = self.regulator(buck, max_current_a='3 A', own_current_a='10 mA')['id']
        limits = self.limits()
        self.assertEqual(limits['5 V'], (2.16, 'feed', 'ok'))
        self.assertEqual(limits['3.3 V'], (2.15, 'feed', 'ok'))
        # Used up exactly, with an efficiency that leaves endless digits.
        self.load('MCU', rail_id=last, current_a='2.15 A')
        self.assertEqual({state for _limit, _by, state in self.limits().values()}, {'nearly-full'})

    def test_nothing_is_left_on_a_full_rail(self):
        source = self.source(max_current_a='200 mA')
        rail = self.regulator(source)['id']
        self.load('RADIO', rail_id=source, current_a='100 mA')
        self.assertEqual(self.limits()['3.3 V'], (0, 'feed', 'nearly-full'))
        self.load('MCU', rail_id=rail, current_a='1 mA')
        self.assertEqual(self.limits()['3.3 V'], (0, 'feed', 'over'))
        self.assertIsNone(self.rails()['3.3 V']['percent'])

    def test_without_any_limit_there_is_none(self):
        self.regulator(self.source())
        self.assertEqual(self.limits()['3.3 V'], (None, None, 'no-limit'))

    def test_regulators_can_follow_each_other_in_any_order(self):
        source = self.source(voltage_v='12')
        last = self.regulator(source, own_current_a='1 mA')['id']
        middle = self.regulator(source, name='5 V', voltage_v='5', own_current_a='2 mA')['id']
        change = {'name': '3.3 V', 'kind': 'linear', 'voltage_v': '3.3', 'own_current_a': '1 mA'}
        self.call('PUT', self.path(f'/rails/{last}'), data={**change, 'fed_by': middle})
        self.load('MCU', rail_id=last, current_a='10 mA')
        rails = self.rails()
        self.assertAlmostEqual(rails['5 V']['current_a'], 0.011)
        self.assertAlmostEqual(rails['Battery']['current_a'], 0.013)
        # Not in a circle.
        circle = {'name': '5 V', 'kind': 'linear', 'voltage_v': '3', 'fed_by': last}
        self.assertIn('circle', self.refused('PUT', self.path(f'/rails/{middle}'), circle))

    def test_the_battery_life_uses_the_average_and_the_limit_the_most(self):
        source = self.source(max_current_a='150 mA', usable_percent='80')
        self.load('RADIO', rail_id=source, current_a='100 mA', sleep_current_a='10 µA', active_percent='1')
        shown = self.get(self.path())
        [battery] = shown['rails']
        self.assertEqual(battery['state'], 'over')
        self.assertAlmostEqual(battery['current_a'], 0.2)
        self.assertAlmostEqual(battery['average_a'], 2 * (0.001 + 0.0000099))
        self.assertAlmostEqual(shown['battery_hours'], 0.8 / (2 * 0.0010099))

    def test_currents_are_read_with_and_without_units(self):
        self.source()
        for text, amperes in (
            ('20', '0.02'),
            ('20m', '0.02'),
            ('0.5 A', '0.5'),
            ('3.5uA', '0.0000035'),
            ('7 μA', '0.000007'),
            ('50 nA', '0.00000005'),
            ('0', '0'),
        ):
            with self.subTest(text):
                self.load('MCU', current_a=text)
                self.assertEqual(self.loads()['MCU']['current_a'], amperes)
        for text in ('-1', '5 MA', 'much', '1e3', '2000 A', '5 V'):
            with self.subTest(text):
                self.load('MCU', 400, current_a=text)
        self.assertEqual(self.loads()['MCU']['current_a'], '0')

    def test_the_only_rail_is_chosen_by_itself(self):
        source = self.source()
        self.load('MCU', current_a='5')
        self.assertEqual(self.loads()['MCU']['rail_id'], source)
        self.regulator(source)
        self.load('RADIO', current_a='5')
        self.assertIsNone(self.loads()['RADIO']['rail_id'])

    def test_wrong_loads_are_refused(self):
        self.source()
        self.load('MCU', 400, current_a='1 mA', sleep_current_a='2 mA')
        self.load('MCU', 400, current_a='1 mA', active_percent='101')
        self.load('MCU', 404, current_a='1 mA', rail_id='999')
        other = self.new_project('Other')
        line = self.lines['MCU']
        self.call('PATCH', f'projects/{other}/power/loads/{line}', 404, {'current_a': '1'})

    def test_wrong_rails_are_refused(self):
        source = self.source()
        self.assertIn('linear regulator', self.regulator(source, 400, voltage_v='5')['error'])
        self.regulator(source, 400, kind='switching')
        self.regulator(source, 400, name=' ')
        self.regulator(999, 400)
        self.regulator(source, 400, voltage_v='0')
        self.regulator(source, 400, max_current_a='0')
        self.regulator(source, 400, kind='other')
        rail = self.regulator(source)['id']
        # The source must not fall below what its regulator needs either.
        low = {'name': 'Battery', 'kind': 'source', 'voltage_v': '3'}
        self.assertIn('linear regulator', self.refused('PUT', self.path(f'/rails/{source}'), low))
        self.assertIn('circle', self.refused('PUT', self.path(f'/rails/{rail}'), {**self.values(rail), 'fed_by': rail}))

    def values(self, rail_id):
        rail = next(rail for rail in self.get(self.path())['rails'] if rail['id'] == rail_id)
        return {key: rail[key] for key in ('name', 'kind', 'voltage_v', 'fed_by')}

    def test_a_deleted_rail_leaves_the_currents(self):
        source = self.source()
        rail = self.regulator(source)['id']
        self.load('MCU', rail_id=rail, current_a='5')
        self.assertIn('3.3 V', self.refused('DELETE', self.path(f'/rails/{source}')))
        self.delete(self.path(f'/rails/{rail}'))
        load = self.loads()['MCU']
        self.assertEqual((load['rail_id'], load['current_a']), (None, '0.005'))
        self.delete(self.path(f'/rails/{rail}'), 404)

    def test_a_current_is_known_from_another_project(self):
        self.source()
        self.load('MCU', current_a='5', sleep_current_a='1 uA', active_percent='10')
        self.assertIsNone(self.loads()['MCU']['known'])
        first, self.project = self.project, self.new_project('Second')
        self.add_lines(self.project, ('MCU', 1))
        known = {'current_a': '0.005', 'sleep_current_a': '0.000001', 'active_percent': '10', 'project': 'Sensor'}
        self.assertEqual(self.loads()['MCU']['known'], known)
        self.delete(f'projects/{first}')
        self.assertIsNone(self.loads()['MCU']['known'])

    def test_what_a_part_draws_goes_along_when_it_is_removed(self):
        source = self.source()
        self.load('MCU', current_a='5')
        reply = self.delete(f'projects/{self.project}/parts/{self.lines["MCU"]}')
        self.assertEqual((reply['load']['rail_id'], reply['load']['current_a']), (source, '0.005'))
        self.assertIsNone(self.delete(f'projects/{self.project}/parts/{self.lines["RADIO"]}')['load'])
        self.assertEqual(self.rows('SELECT * FROM project_loads'), [])

    def test_deleting_a_part_from_the_inventory_keeps_what_it_draws(self):
        self.source()
        self.load('MCU', current_a='5')
        self.delete('part', id='MCU')
        load = self.loads()['MCU']
        self.assertEqual((load['component_id'], load['current_a']), (None, '0.005'))

    def test_an_empty_load_is_forgotten(self):
        self.source()
        self.load('MCU', current_a='5', sleep_current_a='1')
        self.load('MCU', current_a='', rail_id='')
        self.assertEqual(self.rows('SELECT * FROM project_loads'), [])

    def test_what_is_left_out_stays(self):
        source = self.source()
        self.load('MCU', current_a='5')
        self.load('MCU', sleep_current_a='1')
        self.load('MCU', active_percent='10')
        load = self.loads()['MCU']
        values = [load[key] for key in ('rail_id', 'current_a', 'sleep_current_a', 'active_percent')]
        self.assertEqual(values, [source, '0.005', '0.001', '10'])


if __name__ == '__main__':
    unittest.main()
