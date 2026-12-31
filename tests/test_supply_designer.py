"""The supply designer: finding ways to power a project, and putting one into it."""

import io
import itertools
import random
import unittest
from unittest.mock import patch

from fake_digikey import FakeDigiKey, product
from helpers import AppTestCase
from made_up_cad import chip_symbol

from component_inventory import supply_designer as designer
from component_inventory.regulator_catalog import KNOWN
from component_inventory.supply_designer import Need, Source

BUCK = {
    'regulator_type': 'switching',
    'input_min_v': '4.5',
    'input_max_v': '28',
    'output_min_v': '0.8',
    'output_max_v': '24',
    'output_max_a': '3 A',
    'efficiency_percent': '90',
    'own_current_a': '1 mA',
}
LDO = {'regulator_type': 'linear', 'output_v': '3.3', 'output_max_a': '1 A', 'input_min_v': '4.4', 'input_max_v': '12'}
LDO |= {'own_current_a': '5 mA'}


class DesignerTestCase(AppTestCase):
    def fill(self, part, kind, **values):
        self.call('PUT', 'part/values', None, {'kind': kind, 'values': values}, id=part)

    def add_regulators(self):
        self.add_part('BUCK', description='IC REG BUCK ADJ 3A 8SOIC')
        self.fill('BUCK', 'regulator', **BUCK)
        self.add_part('LDO', description='IC REG LINEAR 3.3V 1A SOT223', location='Drawer 7')
        self.fill('LDO', 'regulator', **LDO)

    def ask(self, source, *needs, status=None, **more):
        rows = [need if isinstance(need, dict) else {'voltage': need[0], 'current': need[1]} for need in needs]
        return self.post('supply-designer', {'source': source, 'needs': rows, **more}, status)

    def by_goal(self, found):
        return {goal: design for design in found['designs'] for goal in design['goals']}

    def regulators(self, design):
        return {row['voltage_v']: (row['regulator'] or {}).get('part_number') for row in design['rails']}


class SearchTests(DesignerTestCase):
    def test_own_regulators_come_first_and_losses_are_added_up(self):
        self.add_regulators()
        found = self.ask({'voltage': '12', 'max_current': '2 A'}, ('5', '500 mA'), ('3.3', '100 mA'))
        self.assertEqual(found['problems'], [])
        own = self.by_goal(found)['own']
        self.assertEqual(own['to_buy'], [])
        self.assertEqual(own['own'], 2)
        self.assertEqual(self.regulators(own), {5: 'BUCK', 3.3: 'BUCK'})
        # Both from 12 V: 2.5 W and 0.33 W with 90 %, and twice the 1 mA that it uses itself.
        self.assertAlmostEqual(own['source_power_w'], 2.83 / 0.9 + 0.024, places=6)
        self.assertAlmostEqual(own['heat_w'], own['source_power_w'] - 2.83, places=6)
        self.assertAlmostEqual(sum(row['heat_w'] for row in own['rails']), own['heat_w'], places=6)

    def test_the_simplest_circuit_is_linear_unless_that_gets_hot(self):
        self.add_regulators()
        simple = self.by_goal(self.ask({'voltage': '5'}, ('3.3', '200 mA')))['linear']
        [row] = simple['rails']
        self.assertEqual((row['regulator']['part_number'], row['regulator']['location']), ('LDO', 'Drawer 7'))
        self.assertAlmostEqual(row['heat_w'], 1.7 * 0.2 + 5 * 0.005, places=6)
        # 8.7 V × 0.5 A would be over 4 W.
        warm = self.by_goal(self.ask({'voltage': '12'}, ('3.3', '500 mA')))['linear']
        self.assertFalse(any(row['regulator']['topology'] == 'linear' and row['is_hot'] for row in warm['rails']))

    def test_the_least_noise_adds_a_voltage_in_between(self):
        self.add_regulators()
        quiet = self.by_goal(self.ask({'voltage': '24'}, ('3.3', '500 mA')))['quiet']
        between, last = quiet['rails']
        self.assertEqual(
            (between['voltage_v'], between['need'], between['regulator']['part_number']), (5, None, 'BUCK')
        )
        self.assertEqual((last['fed_by'], last['regulator']['part_number']), (between['node'], 'LDO'))

    def test_a_battery_is_not_used_up_when_a_regulator_stops_before(self):
        self.add_part('DROP', description='IC REG LINEAR 3.3V')
        self.fill('DROP', 'regulator', **{**LDO, 'input_min_v': '3.6'})
        source = {'voltage': '3.7', 'battery': '1000'}
        found = self.ask(source, {'voltage': '3.3', 'current': '100 mA', 'average': '10 mA'})
        self.assertEqual((found['source']['min_v'], found['source']['max_v']), (3, 4.2))
        designs = self.by_goal(found)
        own = designs['own']
        self.assertIn('It stops when the battery is down to 3.6 V', own['rails'][0]['notes'][0])
        # Half of the way from 4.2 to 3 V.
        self.assertAlmostEqual(own['battery_hours'], 500 / 15, places=4)
        self.assertGreater(designs['battery']['battery_hours'], own['battery_hours'])
        self.assertEqual(designs['battery']['rails'][0]['regulator']['topology'], 'buck-boost')
        # A power supply has to work at its lowest voltage too.
        source = {'voltage': '3.7', 'lowest': '3'}
        self.assertNotIn('own', self.by_goal(self.ask(source, ('3.3', '100 mA'))))

    def test_no_more_pieces_are_used_than_there_are(self):
        self.add_part('BUCK', description='IC REG BUCK', quantity=1)
        self.fill('BUCK', 'regulator', **BUCK)
        own = self.by_goal(self.ask({'voltage': '12'}, ('9', '1 A'), ('5', '1 A')))['own']
        self.assertEqual(own['own'], 1)
        self.assertEqual(sum(row['quantity'] for row in own['to_buy']), 1)

    def test_a_known_regulator_needs_no_values(self):
        self.add_part('AMS1117-3.3', description='IC REG LINEAR 3.3V 1A SOT223')
        self.add_part('MYSTERY', description='IC REG LINEAR SOT223')
        found = self.ask({'voltage': '5'}, ('3.3', '300 mA'))
        [row] = self.by_goal(found)['own']['rails']
        self.assertEqual((row['regulator']['component_id'], row['regulator']['is_own']), ('AMS1117-3.3', True))
        self.assertEqual(found['incomplete'], ['MYSTERY'])

    def test_stepping_up_and_a_voltage_straight_from_the_source(self):
        found = self.ask({'voltage': '5', 'max_current': '3 A'}, ('12', '100 mA'), ('5', '200 mA'))
        rows = {row['voltage_v']: row for row in found['designs'][0]['rails']}
        self.assertEqual(rows[12]['regulator']['topology'], 'boost')
        self.assertIsNone(rows[5]['regulator'])

    def test_a_source_that_is_too_weak_is_said(self):
        found = self.ask({'voltage': '5', 'max_current': '500 mA'}, ('3.3', '1 A'))
        self.assertTrue(found['designs'][0]['is_over'])
        self.assertIn('it can give 0.5 A', found['designs'][0]['notes'][0])

    def test_what_nothing_can_make_is_said(self):
        found = self.ask({'voltage': '5'}, ('48', '100 mA'))
        self.assertEqual(found['designs'], [])
        self.assertIn('48 V', found['problems'][0])

    def test_input_that_cannot_be_right_is_refused(self):
        def refused(source, *needs):
            return self.ask(source, *needs, status=400)['error']

        self.assertIn('at least one voltage', refused({'voltage': '5'}))
        self.assertIn('Voltage of the source', refused({'voltage': 'five'}, ('3.3', '1 A')))
        self.assertIn('cannot be higher', refused({'voltage': '5'}, {'voltage': '3.3', 'current': '1', 'average': '2'}))
        self.assertIn('between its lowest', refused({'voltage': '5', 'lowest': '6', 'highest': '7'}, ('3.3', '1 A')))
        self.assertIn('at most 8', refused({'voltage': '5'}, *[('3.3', '1 A')] * 9))
        self.assertIn('voltage such as', refused({'voltage': '5'}, ('0', '1 A')))

    def test_a_project_can_be_the_regulator(self):
        module = self.post('projects', {'name': 'Buck module'})['id']
        values = {**BUCK, 'output_v': '5'}
        del values['output_min_v'], values['output_max_v']
        self.call('PUT', f'projects/{module}/values', None, {'kind': 'regulator', 'values': values})
        [row] = self.by_goal(self.ask({'voltage': '12'}, ('5', '1 A')))['own']['rails']
        self.assertEqual((row['regulator']['module_id'], row['regulator']['part_number']), (module, 'Buck module'))

    def test_the_search_finds_nearly_always_the_best(self):
        """Compares it with trying everything, where that is possible."""
        self.add_regulators()
        chance = random.Random(3)
        sources = Source(5, 4.75, 5.25, 3), Source(3.7, 3, 4.2, 3, 1200), Source(12, 10, 14, 2), Source(24, 20, 28, 2)
        worse, total = [], 0
        with self.app.app_context():
            usable, _incomplete, components = designer.own_regulators()
            for _round in range(12):
                needs = [
                    Need(volts, chance.choice([0.01, 0.1, 0.5]), 0.005, str(volts))
                    for volts in chance.sample([1.8, 3.3, 5, 9, 12], 2)
                ]
                source = chance.choice(sources)
                search = designer.Designer(source, needs, usable, components)
                choices = [search.choices(needs, index) or [None] for index in range(2)]
                for goal in designer.GOALS:
                    best = min(search.score(goal, needs, list(design)) for design in itertools.product(*choices))
                    total += 1
                    if search.search(goal)[0] > best:
                        worse.append((goal, source.voltage, needs))
        self.assertLessEqual(len(worse), total * 0.03, worse)

    def test_the_catalog_makes_sense(self):
        self.assertEqual(len({known.part_number for known in KNOWN}), len(KNOWN))
        for known in KNOWN:
            self.assertLess(known.input_min_v, known.input_max_v, known.part_number)
            self.assertLessEqual(known.output_min_v, known.output_max_v, known.part_number)
            self.assertTrue(0 < known.own_a < 0.02 and 0 < known.max_a <= 5, known.part_number)
            self.assertEqual(known.topology == 'linear', known.efficiency == 100, known.part_number)
            self.assertEqual(known.topology == 'boost', known.max_switch_a > 0, known.part_number)


class PriceTests(DesignerTestCase):
    def test_each_design_gets_the_price_of_what_it_buys(self):
        with self.app.app_context():
            from component_inventory.database import save_settings

            save_settings(digikey_client_id='made-up', digikey_client_secret='made-up')
        shop = FakeDigiKey(product('CHEAP', prices=((1, 0.5),)), product('DEAR', prices=((1, 2), (10, 1))))
        designs = {
            'one': [{'part_number': 'CHEAP', 'quantity': 2}],
            'two': [{'part_number': 'CHEAP', 'quantity': 1}, {'part_number': 'DEAR', 'quantity': 1}],
            'three': [{'part_number': 'UNKNOWN', 'quantity': 1}],
        }
        with patch('component_inventory.web.urlopen', shop):
            found = self.post('supply-designer/prices', {'designs': designs})
        self.assertEqual(found['designs']['one'], {'total': '$1.00', 'missing': []})
        self.assertEqual(found['designs']['two']['total'], '$2.50')
        self.assertEqual(found['designs']['three']['missing'], ['UNKNOWN'])
        self.assertEqual(found['cheapest'], ['one'])
        self.refused('POST', 'supply-designer/prices', {'designs': {'a': [{'part_number': '', 'quantity': 1}]}})
        self.assertEqual(self.post('supply-designer/prices', {'designs': {}})['designs'], {})


class ProjectTests(DesignerTestCase):
    def setUp(self):
        super().setUp()
        self.add_regulators()
        self.add_part('USB', description='CONN RCPT USB TYPE-C', category='Connectors - USB')
        self.fill('USB', 'source', source_v='5', source_max_a='3 A')
        self.add_part('MCU', description='IC MCU 32BIT')
        self.fill('MCU', 'chip', supply_min_v='2', supply_max_v='3.6')
        self.add_part('MOTOR')
        self.project = self.post('projects', {'name': 'Robot'})['id']

    def add(self, *parts):
        rows = [part if isinstance(part, dict) else {'component_id': part, 'quantity': 1} for part in parts]
        return self.post(f'projects/{self.project}/parts', {'parts': rows})['ids']

    def load(self, line, **fields):
        self.call('PATCH', f'projects/{self.project}/power/loads/{line}', None, fields)

    def power(self, project=None):
        return self.get(f'projects/{project or self.project}/power')

    def rails(self, project=None):
        return {rail['name']: rail for rail in self.power(project)['rails']}

    def start(self):
        return self.get('supply-designer', project=self.project)['project']

    def use(self, source, needs, goal='own', **more):
        form = {'source': source, 'needs': needs, 'project': self.project}
        design = self.by_goal(self.post('supply-designer', form))[goal]
        return design, self.post('supply-designer/use', {**form, 'design': design['key'], **more})

    def as_needs(self, needs):
        """Return the needs of a project as the page sends them back."""
        return [
            {
                'voltage': need['voltage_v'],
                'current': f'{need["current_a"]} A',
                'average': f'{need["average_a"]} A',
                'uses': need['uses'],
            }
            for need in needs
        ]

    def parts(self, project=None):
        lines = self.get(f'projects/{project or self.project}')['lines']
        return sorted(line['part_number'] for line in lines)

    def test_a_project_without_a_supply_gets_one(self):
        mcu, motor = self.add('MCU', {'component_id': 'MOTOR', 'quantity': 2})
        self.load(mcu, current_a='100 mA', sleep_current_a='1 mA', active_percent='10')
        self.load(motor, current_a='50 mA')
        found = self.start()
        self.assertEqual(found['sources'], [])
        [need] = found['needs']
        self.assertEqual((need['voltage_v'], need['uses'][0]['name']), ('3.3', 'MCU'))
        self.assertAlmostEqual(need['average_a'], 0.0109)
        # Nobody knows its voltage.
        self.assertEqual(found['unknown'], ['MOTOR'])
        source = {'voltage': '5', 'max_current': '3 A', 'component_id': 'USB', 'name': 'USB'}
        needs = [*self.as_needs(found['needs']), {'voltage': '9', 'current': '100 mA', 'uses': []}]
        design, _reply = self.use(source, needs)
        rails = self.rails()
        self.assertEqual(set(rails), {'5 V', '3.3 V', '9 V'})
        self.assertEqual((rails['5 V']['made_by'], rails['3.3 V']['fed_by']), ('USB', rails['5 V']['id']))
        self.assertAlmostEqual(rails['3.3 V']['current_a'], 0.1)
        # What it needs to buy is a line of the project too, and its rail has the figures of the design.
        nine = next(row for row in design['rails'] if row['voltage_v'] == 9)
        self.assertEqual(rails['9 V']['made_by'], nine['regulator']['part_number'])
        self.assertEqual(rails['9 V']['kind'], 'switching')
        self.assertIn(nine['regulator']['part_number'], self.parts())
        self.assertEqual(self.power()['checks'][0]['about'], 'MOTOR')

    def make_supply(self):
        """USB makes 5 V, and an LDO 3.3 V from it for the MCU. The motor is on 5 V."""
        _usb, ldo, mcu, motor = self.add('USB', {'component_id': 'LDO', 'quantity': 1, 'note': 'U3'}, 'MCU', 'MOTOR')
        self.load(ldo, rail_id=self.rails()['5 V']['id'])
        self.load(mcu, rail_id=self.rails()['3.3 V']['id'], current_a='100 mA')
        self.load(motor, rail_id=self.rails()['5 V']['id'], current_a='500 mA')
        return ldo

    def test_the_figures_of_a_design_are_those_of_the_project(self):
        self.make_supply()
        found = self.start()
        [source] = found['sources']
        self.assertEqual((source['part'], source['replaces']), ('USB', ['LDO']))
        self.assertEqual([(row['voltage_v'], row['current_a']) for row in source['needs']], [('5', 0.5), ('3.3', 0.1)])
        form = {'voltage': '5', 'max_current': '3 A', 'rail_id': source['rail_id']}
        for goal in ('own', 'cool'):
            design, _reply = self.use(form, self.as_needs(source['needs']), goal, as_copy=False)
            self.assertAlmostEqual(self.rails()['5 V']['current_a'], design['source_current_a'], places=6)
            self.assertEqual(self.power()['checks'], [])
            self.assertEqual(len(self.rails()), 2)

    def test_a_regulator_in_both_keeps_its_line(self):
        ldo = self.make_supply()
        [source] = self.start()['sources']
        form = {'voltage': '5', 'max_current': '3 A', 'rail_id': source['rail_id']}
        self.use(form, self.as_needs(source['needs']), 'linear')
        line = next(line for line in self.get(f'projects/{self.project}')['lines'] if line['part_number'] == 'LDO')
        self.assertEqual((line['id'], line['note']), (ldo, 'U3'))

    def test_a_new_supply_keeps_what_the_other_pages_saved(self):
        """Its rails and lines get new IDs, which the diagram, pins, connections, tray and trace widths go by."""
        ldo = self.make_supply()
        lines = {line['part_number']: line['id'] for line in self.get(f'projects/{self.project}')['lines']}
        mcu, motor = lines['MCU'], lines['MOTOR']
        base = f'projects/{self.project}'
        self.call(
            'POST',
            'part/files',
            files={'files': [(io.BytesIO(chip_symbol('MCU', ['VCC', 'PB6'])), 'x.kicad_sym')]},
            id='MCU',
        )
        [power, brain] = self.post(f'{base}/blocks', {'blocks': [{'name': 'Power'}, {'name': 'Brain'}]})['ids']
        self.post(f'{base}/blocks/{power}/lines', {'line_id': ldo})
        self.post(f'{base}/blocks/{brain}/lines', {'line_id': mcu})
        self.call('PUT', f'{base}/pins/{mcu}', None, {'piece': 1, 'pins': [{'pin': '2', 'functions': ['Motor on']}]})
        ends = [{'line_id': line, 'piece': 1, 'role': 'both'} for line in (mcu, motor)]
        self.post(f'{base}/connections', {'name': 'Motor on', 'kind': 'other', 'parts': ends})
        places = {f'{ldo}.1': [1, 1, 0], f'{mcu}.1': [5, 5, 0]}
        board = {'shape': 'rectangle', 'width': 50, 'height': 50}
        self.call('PUT', f'{base}/tray', None, {'board': board, 'pieces': places, 'sizes': {}})
        rail = self.rails()['3.3 V']['id']
        self.call('PATCH', f'{base}/power/widths/{rail}', None, {'trace_mm': '40'})

        def saved(project):
            shown = {line['id']: line['part_number'] for line in self.get(f'projects/{project}')['lines']}
            blocks = self.get(f'projects/{project}/blocks')['blocks']
            connections = self.get(f'projects/{project}/connections')['connections']
            tray = self.get(f'projects/{project}/tray')['layout']['pieces']
            pins = self.get(f'projects/{project}/pins/{next(id for id in shown if shown[id] == "MCU")}')['pins']
            widths = self.get(f'projects/{project}/power/widths')['rails']
            return {
                'blocks': {row['name']: [shown[part['line_id']] for part in row['parts']] for row in blocks},
                'connections': [[shown[part['line_id']] for part in row['parts']] for row in connections],
                'tray': sorted(shown[int(key.split('.')[0])] for key in tray if int(key.split('.')[0]) in shown),
                'pins': [entry['functions'] for entry in pins],
                'widths': {row['name']: row['trace_mm'] for row in widths},
            }

        before = saved(self.project)
        self.assertEqual(before['blocks'], {'Power': ['LDO'], 'Brain': ['MCU']})
        self.assertEqual(before['widths'], {'5 V': None, '3.3 V': '40'})
        [source] = self.start()['sources']
        # The same regulator again, and then one that takes its place, in a copy and in the project.
        form = {'voltage': '5', 'max_current': '3 A', 'rail_id': source['rail_id']}
        self.use(form, self.as_needs(source['needs']), 'linear')
        self.assertEqual(saved(self.project), before)
        [source] = self.start()['sources']
        form = {'voltage': '12', 'max_current': '2 A', 'name': 'Power supply'}
        for as_copy in (True, False):
            with self.subTest(as_copy=as_copy):
                needs = self.as_needs(source['needs'])
                _design, reply = self.use(form, needs, replaces=source['rail_id'], as_copy=as_copy)
                after = saved(reply['id'])
                self.assertEqual(after['blocks'], {'Power': [], 'Brain': ['MCU']})
                self.assertEqual(sorted(after['connections'][0]), ['MCU', 'MOTOR'])
                self.assertEqual((after['tray'], after['pins']), (['MCU'], before['pins']))
        self.assertEqual(self.power()['checks'], [])

    def test_another_source_replaces_the_old_one_or_goes_in_a_copy(self):
        self.make_supply()
        [source] = self.start()['sources']
        old = source['rail_id']
        replaced = self.get('supply-designer/replaced', project=self.project, source=old)['parts']
        self.assertEqual(sorted(replaced), ['LDO', 'USB'])
        kept = self.get('supply-designer/replaced', project=self.project, source=old, keeps_source='yes')['parts']
        self.assertEqual(kept, ['LDO'])
        form = {'voltage': '12', 'max_current': '2 A', 'name': 'Power supply'}
        _design, reply = self.use(form, self.as_needs(source['needs']), replaces=old, as_copy=True)
        self.assertNotEqual(reply['id'], self.project)
        # The project itself stays as it was.
        self.assertEqual(set(self.rails()), {'5 V', '3.3 V'})
        self.assertEqual(self.parts(), ['LDO', 'MCU', 'MOTOR', 'USB'])
        rails = self.rails(reply['id'])
        self.assertEqual(set(rails), {'Power supply', '5 V', '3.3 V'})
        self.assertAlmostEqual(rails['5 V']['current_a'], 0.5, places=6)
        self.assertEqual(self.power(reply['id'])['checks'], [])
        self.assertEqual(self.parts(reply['id']), ['BUCK', 'BUCK', 'MCU', 'MOTOR'])
        # And now in the project.
        self.use(form, self.as_needs(source['needs']), replaces=old)
        self.assertEqual(self.parts(), ['BUCK', 'BUCK', 'MCU', 'MOTOR'])

    def test_an_adjustable_regulator_is_set(self):
        self.use({'voltage': '12', 'name': 'Supply'}, [{'voltage': '5', 'current': '1 A'}])
        [load] = self.power()['loads']
        self.assertEqual((load['part_number'], load['params'][0]['value']), ('BUCK', '5 V'))
        self.assertEqual(self.rails()['5 V']['efficiency_percent'], '90')

    def test_a_board_with_a_regulator_stays(self):
        self.add_part('DEVKIT')
        profile = {
            'inputs': [{'key': 'VIN', 'label': 'USB pin', 'min_v': '4.5 V', 'max_v': '6 V', 'current': '80 mA'}],
            'outputs': [{'key': 'V3', 'label': '3V3 pin', 'kind': 'linear', 'from': 'VIN', 'voltage': '3.3 V'}],
        }
        self.call('PUT', 'part/profile', None, {'profile': profile}, id='DEVKIT')
        _usb, kit, mcu = self.add('USB', 'DEVKIT', 'MCU')
        self.load(kit, rail_id=self.rails()['5 V']['id'])
        self.load(mcu, rail_id=self.rails()['3.3 V']['id'], current_a='20 mA')
        [source] = self.start()['sources']
        # What it takes from 5 V has what is on its pin in it.
        [need] = source['needs']
        self.assertEqual((need['voltage_v'], source['replaces']), ('5', []))
        self.assertAlmostEqual(need['current_a'], 0.1)
        form = {'voltage': '12', 'name': 'Supply'}
        self.use(form, self.as_needs(source['needs']), replaces=source['rail_id'])
        rails = self.rails()
        self.assertEqual((rails['5 V']['made_by'], rails['3.3 V']['made_by']), ('BUCK', 'DEVKIT'))
        self.assertAlmostEqual(rails['5 V']['current_a'], 0.1)

    def test_a_rail_that_only_passes_on_moves_along(self):
        self.make_supply()
        three = self.rails()['3.3 V']['id']
        switched = {'name': 'Sensors', 'kind': 'passthrough', 'fed_by': str(three)}
        self.post(f'projects/{self.project}/power/rails', switched)
        [source] = self.start()['sources']
        self.assertIn('Sensors', [use['name'] for need in source['needs'] for use in need['uses']])
        form = {'voltage': '5', 'max_current': '3 A', 'rail_id': source['rail_id']}
        self.use(form, self.as_needs(source['needs']))
        rails = self.rails()
        self.assertEqual(rails['Sensors']['fed_by'], rails['3.3 V']['id'])

    def test_what_changed_in_the_meantime_is_refused_and_changes_nothing(self):
        self.make_supply()
        form = {'source': {'voltage': '5'}, 'needs': [{'voltage': '3.3', 'current': '0.1 A'}], 'project': self.project}
        self.refused('POST', 'supply-designer/use', {**form, 'design': 'gone'}, 409)
        [first, *_others] = self.post('supply-designer', form)['designs']
        wrong = {**form, 'source': {'voltage': '5', 'rail_id': 999}, 'design': first['key'], 'as_copy': True}
        self.refused('POST', 'supply-designer/use', wrong, 409)
        self.assertEqual(len(self.get('projects')['projects']), 1)
        self.refused('POST', 'supply-designer/use', {**form, 'project': '', 'design': first['key']})
        self.get('supply-designer', 404, project=99)

    def test_the_start_has_the_own_sources(self):
        found = self.get('supply-designer')
        self.assertEqual([row['component_id'] for row in found['own_sources']], ['USB'])
        self.assertIsNone(found['project'])


if __name__ == '__main__':
    unittest.main()
