"""Parts and projects that make supply rails by themselves."""

import sqlite3
import unittest
from contextlib import closing

from helpers import AppTestCase

from component_inventory.part_data import guess_kind, suggest_values


class SourceTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('USB', description='CONN RCPT USB2.0 TYPE-C 24POS', category='Connectors - USB')
        self.add_part('LDO', description='IC REG LINEAR 3.3V 1A SOT223', category='Integrated Circuits - Regulators')
        self.project = self.new_project('Sensor')

    def new_project(self, name):
        return self.post('projects', {'name': name})['id']

    def fill(self, part, kind, status=None, **values):
        return self.call('PUT', 'part/values', status, {'kind': kind, 'values': values}, id=part)

    def fill_both(self):
        self.fill('USB', 'source', source_v='5', source_max_a='500 mA')
        self.fill('LDO', 'regulator', regulator_type='linear', output_v='3.3', output_max_a='1 A', input_max_v='15 V')

    def add(self, *parts, project=None, **more):
        rows = [part if isinstance(part, dict) else {'component_id': part, 'quantity': 1} for part in parts]
        ids = self.post(f'projects/{project or self.project}/parts', {'parts': rows}, **more)['ids']
        return ids[0] if len(ids) == 1 else ids

    def power(self, project=None):
        return self.get(f'projects/{project or self.project}/power')

    def rails(self, project=None):
        return {rail['name']: rail for rail in self.power(project)['rails']}

    def supply(self, line, project=None):
        return next(load['supply'] for load in self.power(project)['loads'] if load['line_id'] == line)

    def load(self, line, status=None, project=None, **fields):
        return self.call('PATCH', f'projects/{project or self.project}/power/loads/{line}', status, fields)

    def make_both(self):
        self.fill_both()
        usb, ldo = self.add('USB', 'LDO')
        self.load(ldo, rail_id=self.rails()['5 V']['id'])
        return usb, ldo


class PartTests(SourceTestCase):
    def test_a_port_makes_its_rail_and_a_regulator_follows(self):
        self.fill_both()
        usb, ldo = self.add('USB', 'LDO')
        [five] = self.power()['rails']
        self.assertEqual((five['name'], five['kind'], five['max_current_a']), ('5 V', 'source', '0.5'))
        self.assertEqual((five['line_id'], five['made_by']), (usb, 'USB'))
        self.assertEqual(self.supply(ldo)['kind'], 'regulator')
        self.load(ldo, rail_id=five['id'])
        three = self.rails()['3.3 V']
        self.assertEqual((three['fed_by'], three['kind'], three['max_current_a']), (five['id'], 'linear', '1'))
        self.assertEqual((three['made_by'], three['warnings']), ('LDO', []))

    def test_values_that_come_later_make_and_change_the_rails(self):
        usb, ldo = self.add('USB', 'LDO')
        self.assertEqual(self.power()['rails'], [])
        self.assertEqual((self.supply(usb)['kind'], self.supply(usb)['has_values']), ('source', False))
        self.fill_both()
        self.load(ldo, rail_id=self.rails()['5 V']['id'])
        self.fill('USB', 'source', source_v='9', source_max_a='3 A')
        rails = self.rails()
        self.assertEqual(set(rails), {'9 V', '3.3 V'})
        self.assertEqual(rails['9 V']['max_current_a'], '3')

    def test_what_the_user_typed_stays(self):
        _usb, ldo = self.make_both()
        rail = self.rails()['3.3 V']
        change = {
            'name': 'Logic',
            'kind': 'linear',
            'voltage_v': '3.3',
            'fed_by': rail['fed_by'],
            'max_current_a': '300m',
        }
        self.call('PUT', f'projects/{self.project}/power/rails/{rail["id"]}', data=change)
        self.fill('LDO', 'regulator', regulator_type='linear', output_v='3', output_max_a='2 A', own_current_a='5 mA')
        logic = self.rails()['Logic']
        self.assertEqual((logic['line_id'], logic['voltage_v'], logic['max_current_a']), (ldo, '3', '0.3'))
        self.assertEqual(logic['own_current_a'], '0.005')

    def test_a_switching_regulator_without_an_efficiency_has_the_usual_one(self):
        self.fill('USB', 'source', source_v='5')
        self.add_part('BUCK')
        self.fill(
            'BUCK', 'regulator', regulator_type='switching', output_v='12', output_max_a='1 A', own_current_a='1 mA'
        )
        _usb, buck = self.add('USB', 'BUCK')
        self.load(buck, rail_id=self.rails()['5 V']['id'])
        rail = self.rails()['12 V']
        self.assertEqual((rail['efficiency_percent'], rail['own_current_a']), ('85', '0.001'))

    def test_an_adjustable_regulator_says_what_is_missing(self):
        self.fill('USB', 'source', source_v='5')
        self.fill('LDO', 'regulator', regulator_type='linear', output_max_a='1 A', output_min_v='1.2', output_max_v='5')
        _usb, ldo = self.add('USB', 'LDO')
        five = self.rails()['5 V']['id']
        self.load(ldo, rail_id=five)
        self.assertEqual(self.supply(ldo)['missing'], ['Output voltage, which this project sets'])
        self.assertEqual(set(self.rails()), {'5 V'})
        rail = {
            'name': '1.8 V',
            'kind': 'linear',
            'voltage_v': '1.8',
            'fed_by': five,
            'line_id': ldo,
            'max_current_a': '1 A',
        }
        self.post(f'projects/{self.project}/power/rails', rail)
        self.fill('LDO', 'regulator', regulator_type='linear', output_max_a='2 A')
        made = self.rails()['1.8 V']
        self.assertEqual((made['line_id'], made['max_current_a'], made['voltage_v']), (ldo, '2', '1.8'))
        self.post(f'projects/{self.project}/power/rails', {**rail, 'name': 'Again'}, 400)

    def test_a_deleted_rail_does_not_come_back_until_asked(self):
        _usb, ldo = self.make_both()
        self.delete(f'projects/{self.project}/power/rails/{self.rails()["3.3 V"]["id"]}')
        self.load(ldo, current_a='1 mA')
        self.fill('LDO', 'regulator', regulator_type='linear', output_v='3.3')
        self.assertEqual(set(self.rails()), {'5 V'})
        self.load(ldo, makes_rail=True)
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})

    def test_a_regulator_moves_with_its_rail_and_cannot_feed_itself(self):
        _usb, ldo = self.make_both()
        rails = self.rails()
        self.assertIn('circle', self.load(ldo, 400, rail_id=rails['3.3 V']['id'])['error'])
        self.load(ldo, rail_id='')
        rail = self.rails()['3.3 V']
        self.assertIsNone(rail['fed_by'])
        self.assertIn('Nothing feeds it', rail['warnings'][0])
        self.load(ldo, rail_id=rails['5 V']['id'])
        self.assertEqual(self.rails()['3.3 V']['fed_by'], rails['5 V']['id'])

    def test_limits_of_the_input_are_warnings(self):
        self.make_both()
        self.fill('USB', 'source', source_v='20')
        self.assertIn('at most 15 V', self.rails()['3.3 V']['warnings'][0])
        self.fill('USB', 'source', source_v='3')
        self.assertIn('cannot make 3.3 V', self.rails()['3.3 V']['warnings'][0])

    def test_two_sources_and_equal_names(self):
        self.fill_both()
        self.add_part('CELL', description='BATTERY LITHIUM')
        self.fill('CELL', 'source', source_v='5', battery_ah='2000')
        _usb, cell = self.add('USB', 'CELL')
        rails = self.rails()
        self.assertEqual(set(rails), {'5 V', '5 V CELL'})
        self.add_part('MCU')
        self.load(self.add('MCU'), rail_id=rails['5 V CELL']['id'], current_a='100 mA')
        self.assertAlmostEqual(self.rails()['5 V CELL']['battery_hours'], 20)
        self.assertIsNone(self.rails()['5 V']['battery_hours'])
        self.assertAlmostEqual(self.power()['battery_hours'], 20)
        # The longer name stays when something else changes.
        self.fill('CELL', 'source', source_v='5', battery_ah='1000')
        self.assertEqual(self.rails()['5 V CELL']['battery_mah'], '1000')
        self.assertEqual(self.rails()['5 V CELL']['line_id'], cell)

    def test_removing_a_part_and_undoing_that(self):
        usb, ldo = self.make_both()
        path = f'projects/{self.project}/parts'
        # Nothing is on the rail of the regulator, so it goes too, and undo makes a new one.
        reply = self.delete(f'{path}/{ldo}')
        self.assertIsNone(reply['made_rail'])
        self.assertEqual(set(self.rails()), {'5 V'})
        ldo = self.add('LDO')
        self.load(ldo, rail_id=reply['load']['rail_id'])
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})
        # The regulator is on the rail of the port, so that one stays.
        reply = self.delete(f'{path}/{usb}')
        self.assertIsNone(self.rails()['5 V']['line_id'])
        usb = self.add({'component_id': 'USB', 'quantity': 1, 'made_rail': reply['made_rail']})
        self.assertEqual({name: rail['line_id'] for name, rail in self.rails().items()}, {'5 V': usb, '3.3 V': ldo})

    def test_descriptions_suggest_values(self):
        def part(description, category=''):
            return {'component_type': 'Others', 'category': category, 'description': description}

        for description, category, kind, values in (
            (
                'CONN RCPT USB2.0 TYPE-C 24POS',
                'Connectors - USB',
                'source',
                {'source_v': '5 V', 'source_max_a': '500 mA'},
            ),
            ('BATTERY LITHIUM 3V 225MAH', 'Batteries', 'source', {'source_v': '3 V', 'battery_ah': '225 mAh'}),
            ('IC USB TO UART', 'Integrated Circuits - Interface', 'chip', {}),
            ('BATTERY HOLDER 18650', '', '', {}),
            (
                'IC REG BUCK 5V 2A SOT23-6',
                'Integrated Circuits - Regulators',
                'regulator',
                {'regulator_type': 'switching', 'output_v': '5 V', 'output_max_a': '2 A'},
            ),
            ('IC REG LINEAR POS ADJ 150MA', 'x', 'regulator', {'regulator_type': 'linear', 'output_max_a': '150 mA'}),
        ):
            with self.subTest(description):
                self.assertEqual(guess_kind(part(description, category)), kind)
                self.assertEqual(suggest_values(part(description, category)), values)
        self.assertEqual(self.get('part/data', id='LDO')['suggested']['output_v'], '3.3 V')
        self.fill_both()
        self.assertEqual(self.get('part/data', id='LDO')['suggested'], {})

    def test_an_older_inventory_gets_the_new_columns(self):
        self.make_both()
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('DROP TABLE project_values')
            for table, column in (
                ('project_parts', 'module_id'),
                ('project_rails', 'line_id'),
                ('project_rails', 'typed'),
                ('project_loads', 'no_rail'),
            ):
                if column in ('typed', 'no_rail'):
                    db.execute(f'ALTER TABLE {table} DROP COLUMN {column}')
                else:
                    schema = db.execute('SELECT sql FROM sqlite_master WHERE name = ?', (table,)).fetchone()[0]
                    self.assertIn(column, schema)
            db.commit()
        self.restart()
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})


class ProjectTests(SourceTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('COIL', quantity=3)
        self.converter = self.new_project('Buck converter')
        self.add('COIL', project=self.converter)

    def give(self, status=None, project=None, kind='regulator', **values):
        return self.call(
            'PUT', f'projects/{project or self.converter}/values', status, {'kind': kind, 'values': values}
        )

    def module(self, quantity=1, project=None):
        return {'module_id': project or self.converter, 'quantity': quantity}

    def lines(self, units=1):
        return self.get(f'projects/{self.project}', units=units)['lines']

    def test_a_project_makes_a_rail_in_another_one(self):
        self.fill('USB', 'source', source_v='12')
        self.give(
            regulator_type='switching', output_v='5', output_max_a='2 A', efficiency_percent='90', input_min_v='7'
        )
        _usb, line = self.add('USB', self.module())
        self.load(line, rail_id=self.rails()['12 V']['id'])
        rail = self.rails()['5 V']
        self.assertEqual((rail['made_by'], rail['efficiency_percent']), ('Buck converter', '90'))
        self.give(regulator_type='switching', output_v='3.3', input_min_v='15')
        rail = self.rails()['3.3 V']
        self.assertEqual(rail['max_current_a'], None)
        self.assertIn('at least 15 V', rail['warnings'][0])
        self.assertEqual(self.get(f'projects/{self.converter}/values')['used_in'], ['Sensor'])
        self.give(400, regulator_type='sideways')
        self.give(kind='')
        self.assertEqual(self.get(f'projects/{self.converter}/values')['values'], [])
        # The rail stays as it was.
        self.assertIn('3.3 V', self.rails())

    def test_the_power_budget_suggests_what_a_project_gives(self):
        path = f'projects/{self.converter}/power/rails'
        source = self.post(path, {'name': 'In', 'kind': 'source', 'voltage_v': '12'})['id']
        rail = {
            'name': 'Out',
            'kind': 'switching',
            'voltage_v': '5',
            'efficiency_percent': '91',
            'max_current_a': '2 A',
        }
        self.post(path, {**rail, 'fed_by': source})
        shown = self.get(f'projects/{self.converter}/values')
        suggested = {
            'output_v': '5 V',
            'output_max_a': '2 A',
            'regulator_type': 'switching',
            'efficiency_percent': '91 %',
        }
        self.assertEqual((shown['kind'], shown['suggested']), ('regulator', suggested))
        self.give(**suggested)
        self.assertEqual(self.get(f'projects/{self.converter}/values')['suggested'], {})

    def test_the_parts_of_a_project_count_in_another_one(self):
        self.add(self.module(2), 'COIL')
        [module, coil] = self.lines()
        self.assertEqual((module['module']['name'], module['missing'], coil['missing']), ('Buck converter', 0, 0))
        [module, coil] = self.lines(units=2)
        self.assertEqual((module['missing'], module['parts'][0]['needed'], module['parts'][0]['missing']), (1, 4, 1))
        self.assertEqual(coil['missing'], 2)
        summary = next(row for row in self.get('projects')['projects'] if row['id'] == self.project)
        self.assertEqual(summary['buildable'], 1)
        self.post(f'projects/{self.project}/refill', {'units': 2})
        [item] = self.get('refill')['items']
        self.assertEqual((item['component']['id'], item['quantity']), ('COIL', 3))
        self.post(f'projects/{self.project}/builds', {'units': 1, 'parts': [{'component_id': 'COIL', 'quantity': 3}]})
        self.assertEqual(self.part('COIL')['quantity'], 0)

    def test_projects_cannot_contain_themselves(self):
        self.add(self.module())
        for project in (self.converter, self.project):
            with self.subTest(project):
                parts = {'parts': [self.module(project=self.project)]}
                self.assertIn('contains it', self.refused('POST', f'projects/{project}/parts', parts))
        self.post(f'projects/{self.project}/parts', {'parts': [self.module(project=999)]}, 404)

    def test_a_used_project_cannot_be_deleted(self):
        line = self.add(self.module())
        self.assertIn('Sensor', self.refused('DELETE', f'projects/{self.converter}', status=409))
        self.assertEqual(self.add(self.module()), line)
        self.assertEqual(self.lines()[0]['quantity'], 2)
        self.delete(f'projects/{self.project}/parts/{line}')
        self.delete(f'projects/{self.converter}')

    def test_a_project_is_not_taken_for_a_part_with_its_name(self):
        self.add(self.module())
        self.add_part('Buck converter')
        self.assertIsNotNone(self.lines()[0]['module'])

    def test_what_a_project_draws_is_known_from_its_own_budget(self):
        path = f'projects/{self.converter}/power'
        source = self.post(f'{path}/rails', {'name': 'In', 'kind': 'source', 'voltage_v': '5'})['id']
        coil = self.power(self.converter)['loads'][0]['line_id']
        self.load(coil, project=self.converter, rail_id=source, current_a='100 mA', active_percent='10')
        line = self.add(self.module())
        known = self.power()['loads'][0]['known']
        self.assertEqual((known['current_a'], known['active_percent']), ('0.1', '10'))
        self.assertIsNone(self.supply(line))


if __name__ == '__main__':
    unittest.main()
