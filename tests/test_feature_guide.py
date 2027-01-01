"""What each feature explains about itself, and what it says a project or a part still lacks."""

import io
import unittest

from helpers import CAPACITOR, RESISTOR
from made_up_cad import chip_symbol
from test_agents import BUCK, SOURCE, AgentTestCase

from component_inventory import agent_tools, feature_guide
from component_inventory.part_data import FIELDS

MCU = {'description': 'IC MCU 32BIT 64KB FLASH 48LQFP'}
REGULATOR = {'description': 'IC REG LINEAR 3.3V 1A SOT223'}
SENSOR = {'description': 'IC SENSOR OF NOTHING KNOWN I2C'}


class GuideTextTests(unittest.TestCase):
    def test_every_value_is_explained_and_every_tool_exists(self):
        self.assertEqual(set(feature_guide.MEANINGS), set(FIELDS))
        self.assertEqual(set(feature_guide.KIND_NOTES), set(feature_guide.KINDS))
        self.assertEqual(set(feature_guide.CHECKS), set(feature_guide.FEATURES))
        for name, meaning in feature_guide.MEANINGS.items():
            with self.subTest(value=name):
                self.assertLessEqual(set(meaning.uses), set(feature_guide.FEATURES))
        for key, feature in feature_guide.FEATURES.items():
            with self.subTest(feature=key):
                self.assertLessEqual(set(feature.tools), set(agent_tools.TOOLS))
                self.assertTrue(any(need.is_required for need in feature.needs))


class ReadinessTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('MCU', **MCU)
        self.add_part('LDO', **REGULATOR)
        self.add_part('SENSOR', **SENSOR)
        self.add_part('R1', **RESISTOR)
        self.project = self.post('projects', {'name': 'Board'})['id']

    def fill(self, part, kind, **values):
        self.call('PUT', 'part/values', id=part, data={'kind': kind, 'values': values})

    def put(self, *parts):
        rows = [{'component_id': part, 'quantity': 1} for part in parts]
        self.post(f'projects/{self.project}/parts', {'parts': rows})

    def guide(self, feature, project=True):
        return self.get(f'guide/{feature}', **({'project': self.project} if project else {}))

    def states(self, feature, project=True):
        return {need['key']: need['state'] for need in self.guide(feature, project)['needs']}

    def lacking(self, feature, need):
        state = self.states(feature)[need]
        self.assertEqual(state['status'], 'missing', state)
        return [row['name'] for row in state['parts']]

    def ready(self, feature, need):
        state = self.states(feature)[need]
        self.assertEqual(state['status'], 'ready', state)

    def readiness(self, part):
        return {row['feature']: row for row in self.get('part/data', id=part)['readiness']}

    def test_every_feature_answers_with_and_without_a_project(self):
        for filled in (False, True):
            if filled:
                self.put('MCU', 'LDO', 'SENSOR', 'R1')
                self.post(f'projects/{self.project}/parts', {'parts': [{'part_number': 'UNKNOWN', 'quantity': 2}]})
            for feature in feature_guide.FEATURES:
                with self.subTest(feature=feature, filled=filled):
                    self.assertTrue(self.guide(feature)['steps'])
                    self.assertTrue(self.guide(feature, project=False)['steps'])
        self.get('guide/nothing', status=404)
        self.get('guide/pins', status=404, project=99)
        self.assertIsNone(self.states('pins', project=False)['symbols'])

    def test_the_power_budget_tells_what_is_missing_until_nothing_is(self):
        self.put('MCU', 'LDO')
        self.assertEqual(self.states('power')['source']['status'], 'missing')
        self.assertEqual(self.lacking('power', 'supplies'), ['LDO'])
        self.assertEqual(self.lacking('power', 'rails'), ['MCU'])
        self.assertEqual(self.lacking('supply', 'voltages'), ['MCU'])
        self.assertEqual(self.lacking('supply', 'regulators'), ['LDO'])
        self.assertEqual(self.states('widths')['current']['status'], 'missing')
        self.add_part('USB', description='CONN RCPT USB2.0 TYPE-C')
        self.put('USB')
        self.assertEqual(self.lacking('power', 'supplies'), ['LDO', 'USB'])
        self.fill('USB', 'source', **SOURCE)
        self.fill('LDO', 'regulator', regulator_type='linear', output_v='3.3 V', input_max_v='15 V')
        self.fill('MCU', 'chip', supply_min_v='2 V', supply_max_v='3.6 V')
        for need in ('source', 'supplies', 'limits'):
            self.ready('power', need)
        self.ready('supply', 'voltages')
        self.ready('supply', 'regulators')
        lines = {row['part']: row['line_id'] for row in self.use('get_project', project_id=self.project)['parts']}
        loads = f'projects/{self.project}/power/loads'
        for part, rail in (('LDO', '5 V'), ('MCU', '3.3 V')):
            # The regulator makes its rail once it has an input.
            self.assertIn(part, self.lacking('power', 'rails'))
            rails = {row['name']: row['id'] for row in self.get(f'projects/{self.project}/power')['rails']}
            self.call('PATCH', f'{loads}/{lines[part]}', data={'rail_id': rails[rail]})
        self.ready('power', 'rails')
        self.assertEqual(self.lacking('power', 'currents'), ['MCU'])
        self.assertEqual(self.guide('power')['missing'], 1)
        self.call('PATCH', f'{loads}/{lines["MCU"]}', data={'current_a': '50 mA'})
        self.assertEqual(self.guide('power')['missing'], 0)
        self.assertEqual(self.guide('widths')['missing'], 0)
        self.assertEqual(self.guide('supply')['missing'], 0)

    def test_the_pin_planner_needs_a_symbol(self):
        self.put('R1')
        self.assertEqual(self.states('pins')['chips']['status'], 'missing')
        self.put('MCU')
        [part] = self.states('pins')['symbols']['parts']
        self.assertEqual((part['component_id'], part['go']), ('MCU', 'files'))
        self.assertFalse(self.readiness('MCU')['pins']['is_ready'])
        files = [(io.BytesIO(chip_symbol('MCU', ['VCC', 'GND'], {})), 'chip.kicad_sym')]
        self.call('POST', 'part/files', files={'files': files}, id='MCU')
        self.assertEqual(self.guide('pins')['missing'], 0)
        self.assertTrue(self.readiness('MCU')['pins']['is_ready'])
        # What the pins can be is optional, and can be added.
        [part] = self.states('pins')['functions']['parts']
        self.assertEqual((part['component_id'], part['go']), ('MCU', 'pins'))
        self.call('PUT', 'part/pins', data={'pins': [{'pin': '1', 'functions': ['VBAT']}]}, id='MCU')
        self.ready('pins', 'functions')

    def test_connections_need_voltages_and_addresses(self):
        self.assertIn('two chips', self.states('connections')['chips']['text'])
        self.put('MCU', 'SENSOR')
        self.assertIn('Add a connection', self.states('connections')['chips']['text'])
        lines = {row['part']: row['line_id'] for row in self.use('get_project', project_id=self.project)['parts']}
        self.use('set_project_connection', project_id=self.project, kind='uart', name='Serial')
        state = self.states('connections')['addresses']
        self.assertEqual(state['status'], 'not_needed')
        self.assertIn('Not needed here', state['text'])
        self.delete(f'projects/{self.project}/connections/1')
        made = self.use('set_project_connection', project_id=self.project, kind='i2c', name='Bus')
        for part, role in (('MCU', 'controller'), ('SENSOR', 'device')):
            self.use(
                'set_connection_part',
                project_id=self.project,
                connection_id=made['id'],
                line_id=lines[part],
                role=role,
            )
        self.ready('connections', 'chips')
        self.assertEqual(self.lacking('connections', 'voltages'), ['MCU', 'SENSOR'])
        self.assertEqual(self.lacking('connections', 'addresses'), ['SENSOR'])
        self.fill('SENSOR', 'chip', i2c_addresses='0x40', signal_v='3.3 V', signal_max_v='5.5 V')
        self.ready('connections', 'addresses')
        self.assertEqual(self.lacking('connections', 'voltages'), ['MCU'])
        self.assertEqual(self.lacking('connections', 'limits'), ['MCU'])

    def test_the_other_features_tell_what_they_lack(self):
        self.assertEqual(self.states('compare', project=False)['projects']['status'], 'missing')
        self.assertEqual(self.states('filter', project=False)['capacitors']['status'], 'missing')
        self.ready('filter', 'resistors')
        self.add_part('C1', **CAPACITOR)
        self.assertEqual(self.guide('filter')['missing'], 0)
        self.assertEqual(self.states('diagram')['blocks']['status'], 'missing')
        self.use('add_diagram_blocks', project_id=self.project, blocks=[{'name': 'Brain'}])
        self.assertEqual(self.guide('diagram')['missing'], 0)
        self.put('SENSOR')
        self.assertEqual(self.lacking('tray', 'sizes'), ['SENSOR'])
        self.assertEqual(self.guide('tray')['missing'], 0)

    def test_a_part_tells_which_features_it_is_ready_for(self):
        ready = self.readiness('LDO')
        self.assertEqual(ready['power']['text'], 'Missing: fixed output voltage.')
        self.fill('LDO', 'regulator', **BUCK)
        ready = self.readiness('LDO')
        self.assertTrue(ready['power']['is_ready'] and ready['supply']['is_ready'])
        # Its output is fixed.
        self.assertNotIn('calculators', ready)
        self.fill('LDO', 'regulator', regulator_type='linear', reference_v='1.25 V')
        ready = self.readiness('LDO')
        self.assertTrue(ready['power']['is_ready'] and ready['calculators']['is_ready'])
        self.assertIn('I²C addresses', self.readiness('SENSOR')['connections']['text'])
        self.assertEqual(self.get('part/data', id='R1')['readiness'], [])

    def test_the_form_explains_its_values(self):
        kinds = {row['key']: row for row in self.get('part/data', id='MCU')['kinds']}
        fields = {row['name']: row for row in kinds['chip']['fields']}
        self.assertIn('Power tab', kinds['chip']['note'])
        self.assertIn('device address', fields['i2c_addresses']['meaning'])
        [use] = fields['i2c_addresses']['uses']
        self.assertEqual((use['title'], use['is_required']), ('Connection check', True))

    def test_agents_get_the_same(self):
        self.put('MCU', 'LDO')
        everything = {row['feature']: row for row in self.use('get_feature_guide')['features']}
        self.assertEqual(set(everything), set(feature_guide.FEATURES))
        self.assertNotIn('missing', everything['pins'])
        everything = {row['feature']: row for row in self.use('get_feature_guide', project_id=self.project)['features']}
        [symbols] = everything['pins']['missing']
        self.assertIn({'part': 'MCU', 'is_in_inventory': True}, symbols['parts'])
        shown = self.use('get_feature_guide', feature='power', project_id=self.project)
        [supplies] = [need for need in shown['needs'] if need['need'].startswith('The values')]
        self.assertEqual((supplies['status'], supplies['parts'][0]['part']), ('missing', 'LDO'))
        names = {row['name'] for row in shown['datasheet_values']['Voltage regulator'] if row['is_required']}
        self.assertEqual(names, {'regulator_type', 'output_v'})
        self.assertIn('must be one of', self.use_wrongly('get_feature_guide', feature='magic'))
        self.assertIn('not found', self.use_wrongly('get_feature_guide', project_id=99))
        listed = {row['id']: row for row in self.use('list_datasheet_values')['parts']}
        self.assertEqual(listed['LDO']['needed_for']['Power budget'], ['output_v'])
        self.assertEqual(
            self.use('get_part', part='LDO')['readiness']['Power budget'], 'Missing: fixed output voltage.'
        )


if __name__ == '__main__':
    unittest.main()
