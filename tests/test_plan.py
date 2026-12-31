"""Planning several projects at once, and copying a project."""

import sqlite3
from contextlib import closing
from unittest.mock import patch

from helpers import AppTestCase


class PlanTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('MCU', quantity=3)
        self.add_part('R10K', quantity=10)
        self.lamp = self.project('Lamp', [('MCU', 1), ('R10K', 4)])
        self.clock = self.project('Clock', [('MCU', 2), ('R10K', 2)], extra=[{'part_number': 'XTAL', 'quantity': 1}])

    def project(self, name, parts, extra=()):
        project = self.post('projects', {'name': name})['id']
        rows = [{'component_id': part, 'quantity': quantity} for part, quantity in parts]
        self.post(f'projects/{project}/parts', {'parts': [*rows, *extra]})
        return project

    def plan(self, *rows, status=None):
        return self.call(
            'POST', 'plan', status, {'projects': [{'id': project, 'units': units} for project, units in rows]}
        )

    def test_projects_share_the_stock(self):
        plan = self.plan((self.lamp, 1), (self.clock, 1))
        parts = {part['part_number']: part for part in plan['parts']}
        # 1 + 2 MCUs from 3: enough. 4 + 2 resistors from 10: enough.
        self.assertEqual((parts['MCU']['needed'], parts['MCU']['missing']), (3, 0))
        self.assertEqual(parts['XTAL']['missing'], 1)
        self.assertFalse(plan['can_build'])
        plan = self.plan((self.lamp, 2), (self.clock, 1))
        parts = {part['part_number']: part for part in plan['parts']}
        # Each alone has enough MCUs, but not both together.
        self.assertEqual((parts['MCU']['missing'], parts['MCU']['is_shared']), (1, True))
        self.assertEqual(plan['parts'][0]['part_number'], 'MCU')
        self.assertEqual({row['name']: row['needed'] for row in parts['MCU']['projects']}, {'Lamp': 2, 'Clock': 2})
        self.assertEqual({row['name']: row['buildable_alone'] for row in plan['projects']}, {'Lamp': 2, 'Clock': 0})

    def test_a_project_used_in_another_counts_with_its_parts(self):
        board = self.project('Board', [('R10K', 1)], extra=[{'module_id': self.lamp, 'quantity': 2}])
        parts = {part['part_number']: part for part in self.plan((board, 1))['parts']}
        self.assertEqual((parts['MCU']['needed'], parts['R10K']['needed']), (2, 9))

    def test_what_is_missing_goes_on_the_refill_list(self):
        reply = self.call(
            'POST', 'plan/refill', None, {'projects': [{'id': self.lamp, 'units': 2}, {'id': self.clock, 'units': 1}]}
        )
        self.assertEqual(reply['count'], 2)
        items = {item['part_number']: item['quantity'] for item in self.get('refill')['items']}
        self.assertEqual(items, {'MCU': 1, 'XTAL': 1})

    def test_wrong_plans_are_refused(self):
        self.assertIn('at least one project', self.plan(status=400)['error'])
        self.assertIn('from 1 to', self.plan((self.lamp, 0), status=400)['error'])
        self.assertIn('no longer there', self.plan((999, 1), status=400)['error'])

    def test_only_whole_numbers_of_units_are_planned(self):
        for units in (2.7, float('inf'), 10**30, True, '1.5', None):
            with self.subTest(units):
                self.assertIn('whole number of units', self.plan((self.lamp, units), status=400)['error'])
        self.assertIn('whole number of units', self.plan((10**30, 1), status=400)['error'])
        self.assertEqual(self.plan((self.lamp, 2.0))['projects'][0]['units'], 2)

    def test_what_is_on_order_is_not_priced_as_missing(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("INSERT INTO order_marks VALUES ('MCU', 2, 'digikey', '2026-12-01')")
            db.commit()
        with patch('component_inventory.api.plan.look_up_prices', return_value=({}, [])) as look_up:
            for units, wanted in ((5, []), (6, [('MCU', 1), ('R10K', 14)])):
                look_up.reset_mock()
                self.call('POST', 'plan/prices', None, {'projects': [{'id': self.lamp, 'units': units}]})
                found = look_up.call_args.args[0] if look_up.called else []
                priced = sorted((item['part_number'], item['quantity']) for item in found)
                self.assertEqual([row for row in priced if row[0] == 'MCU'], wanted[:1])

    def test_the_cost_of_what_is_missing_is_looked_up(self):
        found = {'rows': [], 'suppliers': {}, 'can_compare': True}
        with (
            patch('component_inventory.api.plan.look_up_prices', return_value=({}, [])) as look_up,
            patch('component_inventory.api.plan.price_summary', return_value=found),
        ):
            reply = self.call(
                'POST', 'plan/prices', None, {'projects': [{'id': self.lamp, 'units': 3}], 'everything': True}
            )
        items = look_up.call_args.args[0]
        self.assertEqual({item['part_number']: item['quantity'] for item in items}, {'MCU': 3, 'R10K': 12})
        self.assertEqual(len(reply['items']), 2)


class CopyTests(AppTestCase):
    def test_a_copy_has_the_parts_and_the_power_but_not_the_builds(self):
        self.add_part('LDO', quantity=5)
        self.add_part('MCU', quantity=5)
        project = self.post('projects', {'name': 'Board', 'notes': 'First version'})['id']
        ldo, mcu = self.post(
            f'projects/{project}/parts',
            {'parts': [{'component_id': 'LDO', 'quantity': 1}, {'component_id': 'MCU', 'quantity': 1}]},
        )['ids']
        rails = f'projects/{project}/power/rails'
        battery = self.post(rails, {'name': 'Battery', 'kind': 'source', 'voltage_v': '5'})['id']
        three = self.post(rails, {'name': '3.3 V', 'kind': 'linear', 'voltage_v': '3.3', 'fed_by': str(battery)})['id']
        self.call('PATCH', f'projects/{project}/power/loads/{mcu}', None, {'rail_id': three, 'current_a': '20 mA'})
        self.post(f'projects/{project}/builds', {'units': 1, 'parts': [{'component_id': 'MCU', 'quantity': 1}]})
        copied = self.post(f'projects/{project}/copy', {'name': 'Board v2'})
        new = copied['id']
        shown = self.get(f'projects/{new}')
        self.assertEqual(
            (shown['project']['name'], shown['project']['status'], shown['project']['notes']),
            ('Board v2', 'idea', 'First version'),
        )
        self.assertEqual([line['part_number'] for line in shown['lines']], ['LDO', 'MCU'])
        power = self.get(f'projects/{new}/power')
        by_name = {rail['name']: rail for rail in power['rails']}
        self.assertEqual(by_name['3.3 V']['fed_by'], by_name['Battery']['id'])
        self.assertNotEqual(by_name['3.3 V']['id'], three)
        load = next(load for load in power['loads'] if load['part_number'] == 'MCU')
        self.assertEqual((load['rail_id'], load['current_a']), (by_name['3.3 V']['id'], '0.02'))
        self.assertEqual(self.get(f'projects/{new}')['builds'], [])
        # The old one stays as it was.
        self.assertEqual(len(self.get(f'projects/{project}/power')['rails']), 2)
        default = self.post(f'projects/{project}/copy')
        self.assertIn('Board (copy) was made', default['message'])
        self.post(f'projects/{project}/copy', {'name': 'x' * 201}, status=400)
        # A copy of a project with the longest name still gets a name.
        self.call('PUT', f'projects/{project}', data={'name': 'y' * 80})
        self.assertIn(f'{"y" * 73} (copy) was made', self.post(f'projects/{project}/copy')['message'])
