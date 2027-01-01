"""AI agents: their keys, the protocol they speak, and what they may do."""

import io
import json
import logging
import unittest
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from helpers import CAPACITOR, RESISTOR, AppTestCase
from made_up_cad import chip_symbol
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from test_digikey_import import make_pdf

from component_inventory import agent_tools, agents
from component_inventory.app import HEADER
from component_inventory.database import get_db, save_settings
from component_inventory.datasheets import save_datasheet

VERSION = '2026-07-28'
META = 'io.modelcontextprotocol/'
STOCK_TOOLS = {'change_stock', 'build_project'}
# What a USB port and a buck converter give.
SOURCE = {'source_v': '5 V', 'source_max_a': '500 mA'}
BUCK = {'regulator_type': 'switching', 'output_v': '3.3 V', 'output_max_a': '2 A'}


class AgentTestCase(AppTestCase):
    def setUp(self):
        super().setUp()
        self.key = self.post('agents', {'name': 'Claude Code'})['key']
        # An agent has no session in a browser.
        self.agent = self.app.test_client()

    def allow_stock(self, is_allowed=True):
        self.call('PATCH', 'agents/1', data={'can_change_stock': is_allowed})

    def send(self, method, params=None, status=200, key=None, headers=None, **message):
        """Send a message the way agents did before 2026-07-28, and return the reply."""
        message = {'jsonrpc': '2.0', 'id': 7, 'method': method, 'params': params or {}, **message}
        headers = {'Authorization': f'Bearer {key or self.key}', **(headers or {})}
        response = self.agent.post('/mcp', json=message, headers=headers)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.get_json(silent=True)

    def send_modern(self, method, params=None, status=200, headers=None, meta=None):
        meta = {f'{META}protocolVersion': VERSION, f'{META}clientCapabilities': {}} if meta is None else meta
        headers = {'MCP-Protocol-Version': VERSION, 'Mcp-Method': method, **(headers or {})}
        return self.send(method, {**(params or {}), '_meta': meta}, status, headers=headers)

    def use(self, tool, **arguments):
        """Use a tool, and return its answer."""
        result = self.send('tools/call', {'name': tool, 'arguments': arguments})['result']
        text = result['content'][0]['text']
        self.assertFalse(result['isError'], text)
        return json.loads(text)

    def use_wrongly(self, tool, **arguments):
        """Use a tool in a way that must fail, and return the message."""
        result = self.send('tools/call', {'name': tool, 'arguments': arguments})['result']
        self.assertTrue(result['isError'], result)
        return result['content'][0]['text']

    def tools(self):
        return [tool['name'] for tool in self.send('tools/list')['result']['tools']]


class KeyTests(AgentTestCase):
    def test_a_key_is_shown_once_and_only_its_hash_is_saved(self):
        self.assertTrue(self.key.startswith('inventory_'))
        [listed] = self.get('agents')['agents']
        self.assertEqual((listed['name'], listed['can_change_stock'], listed['used_at']), ('Claude Code', False, None))
        self.assertNotIn(self.key, json.dumps(self.get('agents')))
        self.assertNotIn(self.key.encode(), self.database.read_bytes())
        self.use('inventory_overview')
        self.assertIsNotNone(self.get('agents')['agents'][0]['used_at'])

    def test_names_are_checked(self):
        for name, message in (('  ', 'Enter a name'), ('x' * 41, 'at most 40'), ('claude  code', 'already')):
            with self.subTest(name=name):
                self.assertIn(message, self.refused('POST', 'agents', {'name': name}))

    def test_without_a_working_key_nothing_is_answered(self):
        for headers in ({}, {'Authorization': 'Bearer wrong'}, {'Authorization': f'Basic {self.key}'}):
            with self.subTest(headers=headers):
                response = self.agent.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, headers=headers)
                self.assertEqual(response.status_code, 401)
                self.assertIn('Bearer', response.headers['WWW-Authenticate'])
        # Not even for someone who is signed in: a page could otherwise use it without the header.
        self.assertEqual(self.client.post('/mcp', json={}).status_code, 401)

    def test_a_removed_agent_is_locked_out_at_once(self):
        self.send('ping')
        self.delete('agents/1')
        self.send('ping', status=401)
        self.delete('agents/1', status=404)
        self.call('PATCH', 'agents/1', status=404, data={'can_change_stock': True})

    def test_a_key_opens_nothing_but_the_tools(self):
        headers = {'Authorization': f'Bearer {self.key}', HEADER: '1'}
        for path in ('settings', 'agents', 'parts', 'overview'):
            with self.subTest(path=path):
                self.assertEqual(self.agent.get(f'/api/{path}', headers=headers).status_code, 401)

    def test_other_devices_cannot_make_keys_even_when_signed_in(self):
        with patch('component_inventory.api.common.may_manage', return_value=False):
            self.refused('GET', 'agents', status=403)
            self.refused('POST', 'agents', {'name': 'Mine'}, status=403)

    def test_other_websites_are_refused(self):
        headers = {'Origin': 'https://example.com'}
        response = self.agent.post('/mcp', json={}, headers={'Authorization': f'Bearer {self.key}', **headers})
        self.assertEqual(response.status_code, 403)
        response = self.agent.post('/mcp', json={}, headers={'Host': 'example.com'})
        self.assertEqual(response.status_code, 400)

    def test_restoring_a_backup_keeps_the_agents_of_this_computer(self):
        with self.client.post('/api/settings/backups/save', json={}, headers={HEADER: '1'}) as response:
            saved = response.get_data()
        self.assertNotIn(agents.hash_token(self.key).encode(), saved)
        self.allow_stock()
        response = self.client.post('/api/settings/backups/upload', data=saved, headers={HEADER: '1'})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertIn('change_stock', self.tools())


class ProtocolTests(AgentTestCase):
    def test_older_agents_agree_on_a_version_first(self):
        params = {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'x', 'version': '1'}}
        result = self.send('initialize', params)['result']
        self.assertEqual(result['protocolVersion'], '2025-06-18')
        self.assertEqual(result['serverInfo']['name'], 'component-inventory')
        self.assertIn('may not change the stock', result['instructions'])
        self.assertEqual(
            self.send('initialize', {**params, 'protocolVersion': '2024-11-05'})['result']['protocolVersion'],
            '2025-11-25',
        )
        message = {'jsonrpc': '2.0', 'method': 'notifications/initialized'}
        response = self.agent.post('/mcp', json=message, headers={'Authorization': f'Bearer {self.key}'})
        self.assertEqual((response.status_code, response.data), (202, b''))
        self.assertEqual(self.send('ping', headers={'MCP-Protocol-Version': '2025-06-18'})['result'], {})
        self.assertEqual(self.send('resources/list')['error']['code'], -32601)

    def test_newer_agents_say_their_version_every_time(self):
        found = self.send_modern('server/discover')['result']
        self.assertEqual(found['supportedVersions'][0], VERSION)
        self.assertEqual((found['resultType'], found['cacheScope']), ('complete', 'private'))
        listed = self.send_modern('tools/list')['result']
        self.assertEqual([tool['name'] for tool in listed['tools']], self.tools())
        self.assertIn('ttlMs', listed)
        for name in ('inventory_overview', '=?base64?aW52ZW50b3J5X292ZXJ2aWV3?='):
            result = self.send_modern('tools/call', {'name': 'inventory_overview'}, headers={'Mcp-Name': name})[
                'result'
            ]
            self.assertEqual((result['resultType'], result['isError']), ('complete', False))
        self.assertEqual(self.send_modern('prompts/list', status=404)['error']['code'], -32601)

    def test_newer_messages_that_contradict_themselves_are_refused(self):
        capabilities = {f'{META}clientCapabilities': {}}
        unknown = {**capabilities, f'{META}protocolVersion': '2099-01-01'}
        for code, options in (
            (-32020, {'headers': {'MCP-Protocol-Version': '2025-11-25'}}),
            (-32020, {'headers': {'Mcp-Method': 'tools/call'}}),
            (-32602, {'meta': capabilities}),
            (-32602, {'meta': {f'{META}protocolVersion': VERSION}}),
            (-32022, {'meta': unknown, 'headers': {'MCP-Protocol-Version': '2099-01-01'}}),
        ):
            with self.subTest(options=options):
                self.assertEqual(self.send_modern('tools/list', status=400, **options)['error']['code'], code)
        error = self.send_modern('tools/list', status=400, meta=unknown, headers={'MCP-Protocol-Version': '2099-01-01'})
        self.assertIn(VERSION, error['error']['data']['supported'])
        wrong = {'Mcp-Name': 'get_part'}
        reply = self.send_modern('tools/call', {'name': 'inventory_overview'}, status=400, headers=wrong)
        self.assertEqual(reply['error']['code'], -32020)

    def test_nonsense_is_refused(self):
        headers = {'Authorization': f'Bearer {self.key}'}
        for data in (b'{', b'[]', b'{"id": 1}', b'[' * 100_000, b'{"jsonrpc":"2.0","id":null,"method":"ping"}'):
            with self.subTest(data=data[:20]):
                self.assertEqual(self.agent.post('/mcp', data=data, headers=headers).status_code, 400)
        self.assertEqual(self.agent.post('/mcp', data=b' ' * 1_100_000, headers=headers).status_code, 413)
        self.send('tools/call', {'name': 'delete_everything'}, status=400)
        self.send('tools/call', {'name': 'get_part', 'arguments': []}, status=400)

    def test_there_are_no_streams_or_sessions_and_no_other_sign_in(self):
        for method in ('GET', 'DELETE'):
            self.assertEqual(self.agent.open('/mcp', method=method).status_code, 405)
        self.assertEqual(self.agent.get('/.well-known/oauth-protected-resource').status_code, 404)

    def test_a_mistake_in_the_app_is_logged_and_changes_nothing(self):
        broken = agent_tools.TOOLS['list_projects']._replace(use=lambda form, agent: {}['secret'])
        with (
            patch.dict(agent_tools.TOOLS, list_projects=broken),
            self.assertLogs(self.app.logger, logging.ERROR),
        ):
            self.assertEqual(self.use_wrongly('list_projects'), 'Something went wrong in the app.')


class ReadingTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R1', **RESISTOR, quantity=100, location='Drawer 1', minimum_quantity='20')
        self.add_part('C1', **CAPACITOR, quantity=3, minimum_quantity='10')

    def test_every_tool_describes_itself(self):
        self.allow_stock()
        for tool in self.send('tools/list')['result']['tools']:
            with self.subTest(tool=tool['name']):
                self.assertGreater(len(tool['description']), 40)
                schema = tool['inputSchema']
                self.assertLessEqual(set(schema['required']), set(schema['properties']))
                self.assertEqual(tool['annotations']['readOnlyHint'], tool['name'].startswith(READING))

    def test_overview_and_search(self):
        overview = self.use('inventory_overview')
        self.assertEqual((overview['parts'], overview['below_their_minimum']), (2, 1))
        self.assertEqual(overview['locations'], {'Drawer 1': 1})
        [part] = self.use('search_parts', query='0.1uF')['parts']
        self.assertEqual((part['id'], part['quantity'], part['is_low']), ('C1', 3, True))
        [part] = self.use('search_parts', type='Resistors', query='10k 0603')['parts']
        self.assertEqual((part['location'], part['specs']['Resistance']), ('Drawer 1', '10 kΩ'))
        self.assertEqual(self.use('search_parts', only_low=True)['total'], 1)
        first = self.use('search_parts', limit=1)
        self.assertEqual((first['total'], len(first['parts']), first['next_offset']), (2, 1, 1))
        self.assertNotIn('next_offset', self.use('search_parts', limit=1, offset=1))

    def test_a_part_with_its_history_and_datasheet(self):
        self.post('part/stock', {'delta': -5, 'note': 'Lamp'}, id='R1')
        part = self.use('get_part', part='r1')
        self.assertEqual(part['stock_history'][0]['note'], 'Lamp')
        self.assertIn('no datasheet', self.use_wrongly('read_datasheet', part='R1'))
        with self.app.app_context():
            save_datasheet(get_db(), 'R1', make_pdf(['Rated power 0.1 W']))
        self.assertIn('Rated power', self.use('read_datasheet', part='R1')['pages']['1'])
        self.assertIn('1 to 1', self.use_wrongly('read_datasheet', part='R1', first_page=9))
        self.assertIn('search_parts', self.use_wrongly('get_part', part='Missing'))

    def test_a_datasheet_whose_font_explains_its_own_characters(self):
        font = FontBuilder(1000, isTTF=False)
        font.setupGlyphOrder(['.notdef', 'Omega'])
        glyph = T2CharStringPen(600, None).getCharString()
        font.setupCFF('Signs', {}, {'.notdef': glyph, 'Omega': glyph}, {})
        signs = font.font['CFF '].cff
        signs.topDictIndex[0].Encoding = ['.notdef', 'Omega', *['.notdef'] * 254]
        data = io.BytesIO()
        signs.compile(data, font.font)
        writer = PdfWriter()
        page = writer.add_blank_page(200, 200)
        program, content = DecodedStreamObject(), DecodedStreamObject()
        program.set_data(data.getvalue())
        program[NameObject('/Subtype')] = NameObject('/Type1C')
        content.set_data(b'BT /F1 12 Tf 20 100 Td (\x01) Tj ET')
        descriptor = DictionaryObject(
            {
                NameObject('/Type'): NameObject('/FontDescriptor'),
                NameObject('/FontName'): NameObject('/Signs'),
                NameObject('/Flags'): NumberObject(4),
                NameObject('/FontFile3'): writer._add_object(program),
            }
        )
        described = DictionaryObject(
            {
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/Signs'),
                NameObject('/FirstChar'): NumberObject(1),
                NameObject('/LastChar'): NumberObject(1),
                NameObject('/Widths'): ArrayObject([NumberObject(600)]),
                NameObject('/FontDescriptor'): writer._add_object(descriptor),
            }
        )
        fonts = DictionaryObject({NameObject('/F1'): writer._add_object(described)})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): fonts})
        page[NameObject('/Contents')] = writer._add_object(content)
        pdf = io.BytesIO()
        writer.write(pdf)
        with self.app.app_context():
            save_datasheet(get_db(), 'R1', pdf.getvalue())
        with self.assertNoLogs('pypdf'):
            pages = self.use('read_datasheet', part='R1')['pages']
        self.assertIn(pages['1'], ('Ω', '\u2126'))

    def test_a_parts_list_is_matched(self):
        rows = self.use('match_parts_list', list='4x R1\n2x 100nF 0402')['parts']
        self.assertEqual([(row['quantity'], row['matches'][0]['id']) for row in rows], [(4, 'R1'), (2, 'C1')])
        self.assertTrue(rows[0]['is_exact'])

    def test_calculators_choose_from_the_stock(self):
        [first, *_] = self.use('calculate', kind='divider', vin='5V', vout='2.5V', min='1k', max='100k')['results']
        self.assertEqual((first['output'], first['error_percent']), ('2.5 V', 0))
        self.assertEqual([part['use_one_of'][0]['id'] for part in first['parts']], ['R1', 'R1'])
        self.assertIn('needs vout', self.use_wrongly('calculate', kind='divider', vin='5V', min='1k', max='1M'))
        self.assertIn('must be one of', self.use_wrongly('calculate', kind='amplifier'))
        self.assertIn(
            'Enter the current', self.use_wrongly('calculate', kind='led', supply='5', forward='2', current='x')
        )

    def test_calculators_work_out_any_value(self):
        found = self.use('calculate_circuit_value', kind='led', solve='current', supply='5', forward='2', r='150')
        self.assertEqual((found['value'], found['Power in the resistor']), ('20 mA', '60 mW'))
        found = self.use('calculate_circuit_value', kind='divider', solve='r2', vin='5', vout='2.5', r1='10k')
        self.assertEqual(found['value'], '10 kΩ')
        (choice,) = [choice for choice in found['choices'] if choice.get('in_stock')]
        self.assertEqual((choice['value'], choice['use_one_of'][0]['id'], choice['error_percent']), ('10 kΩ', 'R1', 0))
        self.assertIn(
            'resistance of R1',
            self.use_wrongly('calculate_circuit_value', kind='divider', solve='r2', vin='5', vout='1'),
        )
        self.assertIn(
            'Choose what to work out', self.use_wrongly('calculate_circuit_value', kind='crystal', solve='r1')
        )
        self.add_part('LED1', component_type='LEDs', led_color='Red', size_code='0603')
        values = {'forward_v': '2', 'current_a': '20m', 'max_current_a': '30m'}
        self.call('PUT', 'part/values', data={'kind': 'led', 'values': values}, id='LED1')
        found = self.use('calculate_circuit_value', kind='led', solve='current', part='LED1', supply='5', r='10')
        self.assertEqual(found['taken_from_part'], {'forward': '2'})
        self.assertEqual(found['warnings'], ['This LED may get at most 30 mA.'])
        carried = self.use('calculate_trace_current', width='0.3 mm', awg='22')
        self.assertAlmostEqual(carried['outer']['current_a'], 1, 1)
        self.assertEqual(carried['cable']['awg'], 22)
        self.assertIn('width of the trace', self.use_wrongly('calculate_trace_current', width='wide'))

    def test_parts_come_in_the_file_format_of_the_app(self):
        saved = self.use('export_parts', parts=['R1'])
        self.assertEqual(
            (saved['format'], [part['components'][0]['id'] for part in saved['parts']]),
            ('component-inventory-parts', ['R1']),
        )
        self.assertGreaterEqual(len(self.use('export_parts')['parts']), 1)
        self.assertIn('not in the inventory', self.use_wrongly('export_parts', parts=['NOPE']))

    def test_wrong_arguments_are_explained(self):
        self.assertIn('It takes', self.use_wrongly('get_part', part='R1', id='R1'))
        self.assertIn('needs part', self.use_wrongly('get_part'))
        self.assertIn('whole number', self.use_wrongly('search_parts', limit='many'))
        self.assertIn('must be one of', self.use_wrongly('search_parts', type='Tubes'))

    def test_keys_and_passwords_are_nowhere(self):
        with self.app.app_context():
            save_settings(digikey_client_secret='SECRET-1', mouser_search_key='SECRET-2', mouser_order_key='SECRET-3')
        self.post('refill/items', {'component_id': 'R1'})
        project = self.use('create_project', name='Lamp', parts=[{'part': 'R1', 'quantity': 1}])['project_id']
        self.allow_stock()
        other = self.use('copy_project', project_id=project)['project_id']
        files = [(io.BytesIO(chip_symbol('R1', ['A', 'B'])), 'r1.kicad_sym')]
        self.call('POST', 'part/files', files={'files': files}, id='R1')
        arguments = {
            'compare_projects': {'first_id': project, 'second_id': other},
            'get_part': {'part': 'R1'},
            'get_companion_parts': {'part': 'R1'},
            'get_project': {'project_id': project},
            'get_power_budget': {'project_id': project},
            'get_power_flow': {'project_id': project},
            'get_project_connections': {'project_id': project},
            'get_pin_plan': {'project_id': project},
            'get_symbol_pins': {'part': 'R1'},
            'get_pin_table': {'part': 'R1'},
            'get_feature_guide': {'feature': 'power', 'project_id': project},
            'calculate_trace_width': {'current': '1 A'},
            'calculate_trace_current': {'width': '0.3 mm', 'awg': '22'},
            'calculate_circuit_value': {'kind': 'led', 'solve': 'current', 'supply': '5', 'forward': '2', 'r': '150'},
            'get_trace_widths': {'project_id': project},
            'get_part_tray': {'project_id': project},
            'get_project_plan': {'projects': [{'id': project, 'units': 2}]},
            'get_block_diagram': {'project_id': project},
            'match_parts_list': {'list': 'R1'},
            'calculate': {'kind': 'led', 'supply': '5', 'forward': '2', 'current': '1m'},
            'get_power_profile': {'part': 'R1'},
            'get_profile_template': {'template': 'led'},
            'get_project_companions': {'project_id': project},
            'get_supply_designs': {
                'source': {'voltage': '5 V'},
                'needs': [{'voltage': '3.3 V', 'current': '100 mA'}],
            },
            'try_power_profile': {'profile': {'inputs': [{'key': 'A', 'current': '1 mA'}]}},
        }
        for name in self.tools():
            if name.startswith(READING) and name != 'read_datasheet':
                with self.subTest(tool=name):
                    answer = json.dumps(self.use(name, **arguments.get(name, {})))
                    self.assertNotIn('SECRET', answer)
                    self.assertNotIn('hash', answer)


READING = ('calculate', 'get_', 'list_', 'search_', 'read_', 'match_', 'inventory_', 'try_', 'export_', 'compare_')


class DiagramTests(AgentTestCase):
    def test_a_diagram_is_made_filled_linked_and_read(self):
        self.add_part('MCU')
        self.add_part('SENSOR', quantity=1)
        project = self.use('create_project', name='Logger')['project_id']
        self.use(
            'add_project_parts',
            project_id=project,
            parts=[{'part': 'MCU', 'quantity': 1}, {'part': 'SENSOR', 'quantity': 3}],
        )
        made = self.use(
            'add_diagram_blocks', project_id=project, blocks=[{'name': 'Brain', 'kind': 'controller'}, {'name': 'Air'}]
        )
        brain, air = made['ids']
        lines = {part['part']: part['line_id'] for part in self.use('get_project', project_id=project)['parts']}
        self.use('put_part_in_block', project_id=project, line_id=lines['SENSOR'], block_id=air)
        self.use('link_blocks', project_id=project, from_block=brain, to_block=air, kind='i2c')
        shown = self.use('get_block_diagram', project_id=project)
        self.assertEqual([block['name'] for block in shown['blocks']], ['Brain', 'Air'])
        sensor = {'line_id': lines['SENSOR'], 'part': 'SENSOR', 'quantity': 3, 'missing': 2}
        self.assertEqual(shown['blocks'][1]['parts'], [sensor])
        (line,) = shown['lines']
        self.assertEqual(line, {'id': line['id'], 'from': 'Brain', 'to': 'Air', 'kind': 'i2c'})
        self.assertEqual([part['part'] for part in shown['not_in_a_block']], ['MCU'])
        self.assertIn(
            'no longer', self.use_wrongly('put_part_in_block', project_id=project, line_id=lines['MCU'], block_id=99)
        )

    def test_a_diagram_is_changed(self):
        self.add_part('MCU')
        project = self.use('create_project', name='Logger', parts=[{'part': 'MCU', 'quantity': 1}])['project_id']
        brain, other = self.use(
            'add_diagram_blocks', project_id=project, blocks=[{'name': 'Brain'}, {'name': 'Spare'}]
        )['ids']
        (line,) = [part['line_id'] for part in self.use('get_project', project_id=project)['parts']]
        self.use('put_part_in_block', project_id=project, line_id=line, block_id=brain)
        link = self.use('link_blocks', project_id=project, from_block=brain, to_block=other)['id']
        self.use('change_diagram_block', project_id=project, block_id=brain, name='Controller', kind='controller')
        self.use('change_diagram_line', project_id=project, link_id=link, kind='spi', label='Display')
        shown = self.use('get_block_diagram', project_id=project)
        self.assertEqual((shown['blocks'][0]['name'], shown['blocks'][0]['kind']), ('Controller', 'controller'))
        self.assertEqual((shown['lines'][0]['kind'], shown['lines'][0]['label']), ('spi', 'Display'))
        self.use('take_part_out_of_block', project_id=project, block_id=brain, line_id=line)
        self.assertEqual(self.use('get_block_diagram', project_id=project)['not_in_a_block'][0]['line_id'], line)
        self.assertIn(
            'Choose what to change', self.use_wrongly('change_diagram_line', project_id=project, link_id=link)
        )
        self.use('change_diagram_line', project_id=project, link_id=link, remove=True)
        self.use('remove_diagram_block', project_id=project, block_id=other)
        shown = self.use('get_block_diagram', project_id=project)
        self.assertEqual(([block['name'] for block in shown['blocks']], shown['lines']), (['Controller'], []))
        # The part stays in the project.
        self.assertEqual(len(self.use('get_project', project_id=project)['parts']), 1)
        self.assertIn('no longer', self.use_wrongly('remove_diagram_block', project_id=project, block_id=other))


class TrayTests(AgentTestCase):
    def test_parts_are_tried_out_on_a_board(self):
        self.add_part('R1', **RESISTOR)
        self.add_part('MODULE', description='Some module')
        parts = [{'part': 'R1', 'quantity': 2}, {'part': 'MODULE', 'quantity': 1}]
        project = self.use('create_project', name='Lamp', parts=parts)['project_id']
        tray = self.use('get_part_tray', project_id=project)
        self.assertIsNone(tray['board'])
        resistor, module = tray['parts']
        self.assertEqual((resistor['package'], resistor['size_from']), ('0603', 'package'))
        self.assertEqual(
            [piece['piece'] for piece in resistor['pieces']], [f'{resistor["key"]}.0', f'{resistor["key"]}.1']
        )
        # Nothing tells the size of the module, so it counts as 10 by 10 mm, as on the page, until it gets one.
        self.assertEqual((module['size_mm'], module['size_from']), ([10, 10, 3], 'unknown'))
        self.assertEqual(
            tray['fit'], {'placed': 0, 'pieces': 3, 'overlapping': [], 'over_edge': [], 'covered_percent': None}
        )
        self.use(
            'set_part_tray',
            project_id=project,
            board={'shape': 'rectangle', 'width': 30, 'height': 20.5},
            pieces=[{'piece': f'{resistor["key"]}.0', 'x': -5.5, 'y': 2, 'turn': 90}],
            sizes=[{'key': module['key'], 'width': 18, 'depth': 12.5, 'height': 3}],
        )
        tray = self.use('get_part_tray', project_id=project)
        self.assertEqual(tray['board'], {'shape': 'rectangle', 'width': 30, 'height': 20.5})
        self.assertEqual((tray['fit']['placed'], tray['fit']['overlapping'], tray['fit']['over_edge']), (1, [], []))
        resistor, module = tray['parts']
        self.assertEqual(resistor['pieces'][0]['place'], [-5.5, 2, 90])
        self.assertEqual((module['size_mm'], module['size_from']), ([18, 12.5, 3], 'typed'))
        # A round board has the same width and height. What was left out stays.
        self.use('set_part_tray', project_id=project, board={'shape': 'round', 'width': 40})
        tray = self.use('get_part_tray', project_id=project)
        self.assertEqual(tray['board'], {'shape': 'round', 'width': 40, 'height': 40})
        self.assertEqual(tray['parts'][0]['pieces'][0]['place'], [-5.5, 2, 90])
        self.use('set_part_tray', project_id=project, pieces=[{'piece': f'{resistor["key"]}.0', 'off_board': True}])
        self.assertNotIn('place', self.use('get_part_tray', project_id=project)['parts'][0]['pieces'][0])
        # A second resistor on the first one overlaps it, and a module far out sticks out over the edge.
        first, second = (piece['piece'] for piece in resistor['pieces'])
        fit = self.use(
            'set_part_tray',
            project_id=project,
            pieces=[
                {'piece': first, 'x': 0, 'y': 0},
                {'piece': second, 'x': 0.5, 'y': 0, 'turn': 90},
                {'piece': f'{module["key"]}.0', 'x': 15, 'y': 0},
            ],
        )['fit']
        self.assertEqual(fit['overlapping'], sorted([first, second]))
        self.assertEqual(fit['over_edge'], [f'{module["key"]}.0'])
        self.assertGreater(fit['covered_percent'], 15)
        for arguments, message in (
            ({'pieces': [{'piece': '999.0', 'x': 1, 'y': 1}]}, 'has no piece 999.0'),
            ({'pieces': [{'piece': f'{resistor["key"]}.5', 'x': 1, 'y': 1}]}, 'has no piece'),
            ({'pieces': [{'piece': f'{resistor["key"]}.x', 'x': 1, 'y': 1}]}, 'has no piece'),
            ({'sizes': [{'key': f'{resistor["key"]}.0', 'width': 1, 'depth': 1, 'height': 1}]}, 'has no part'),
            ({'pieces': [{'piece': f'{resistor["key"]}.1'}]}, 'needs x and y'),
            ({'board': {'shape': 'rectangle', 'width': 2}}, 'between 5 and'),
        ):
            with self.subTest(arguments=arguments):
                self.assertIn(message, self.use_wrongly('set_part_tray', project_id=project, **arguments))

    def test_the_tray_has_no_more_pieces_than_the_page(self):
        self.add_part('R1', **RESISTOR)
        self.add_part('R2', **RESISTOR)
        parts = [{'part': 'R1', 'quantity': 500}, {'part': 'R2', 'quantity': 10}]
        project = self.use('create_project', name='Matrix', parts=parts)['project_id']
        tray = self.use('get_part_tray', project_id=project)
        self.assertEqual([len(part['pieces']) for part in tray['parts']], [320, 10])
        self.assertEqual(tray['fit']['pieces'], 330)
        last = f'{tray["parts"][0]["key"]}.400'
        self.assertIn(
            'has no piece',
            self.use_wrongly('set_part_tray', project_id=project, pieces=[{'piece': last, 'x': 0, 'y': 0}]),
        )

    def test_pieces_that_left_the_project_are_not_in_the_way(self):
        self.add_part('R1', **RESISTOR)
        project = self.use('create_project', name='Lamp', parts=[{'part': 'R1', 'quantity': 3}])['project_id']
        (part,) = self.use('get_part_tray', project_id=project)['parts']
        last = part['pieces'][2]['piece']
        self.use('set_part_tray', project_id=project, pieces=[{'piece': last, 'x': 0, 'y': 0}])
        (line,) = [row['line_id'] for row in self.use('get_project', project_id=project)['parts']]
        self.use('change_project_part', project_id=project, line_id=line, quantity=1)
        tray = self.use('set_part_tray', project_id=project, board={'shape': 'round', 'width': 40})
        self.assertEqual(tray['board']['shape'], 'round')
        self.assertEqual(tray['fit']['placed'], 0)


class ProjectTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R1', quantity=5)
        self.add_part('R2', quantity=5)

    def test_connections_are_set_up_and_put_right(self):
        parts = [{'part': name, 'quantity': 1} for name in ('BME280', 'BMP280', 'ESP32')]
        for row in parts:
            self.add_part(row['part'])
        project = self.use('create_project', name='Weather', parts=parts)['project_id']
        lines = {
            row['part_number']: row['line_id']
            for row in self.use('get_project_connections', project_id=project)['parts']
        }
        chips = [
            {'line_id': line, 'role': 'controller' if part == 'ESP32' else 'device'} for part, line in lines.items()
        ]
        bus = self.use('set_project_connection', project_id=project, kind='i2c', name='Sensors', parts=chips)['id']
        place = {'project_id': project, 'connection_id': bus}

        def look():
            [found] = self.use('get_project_connections', project_id=project)['connections']
            return found

        self.assertIn('both have the address 0x76', look()['checks'][0]['text'])
        self.use('fix_project_connection', **place, kind='addresses')
        self.assertNotIn('0x76', str(look()['checks']))
        self.use('set_connection_part', **place, line_id=lines['BME280'], voltage_v='3.3 V', address='')
        self.assertEqual(next(part for part in look()['parts'] if part['line_id'] == lines['BME280'])['signal_v'], 3.3)
        self.use('set_project_connection', **place, speed_khz=400)
        self.assertEqual(look()['speed_khz'], 400)
        self.assertIn('set_connection_part', self.use_wrongly('set_project_connection', **place, parts=chips))
        self.use('remove_project_connection', **place, line_id=lines['BMP280'])
        self.assertEqual(len(look()['parts']), 2)
        self.use('remove_project_connection', **place)
        self.assertEqual(self.use('get_project_connections', project_id=project)['connections'], [])

    def create(self, **more):
        parts = [
            {'part': 'r1', 'quantity': 2, 'note': 'R1, R2'},
            {'part': 'NE555P', 'quantity': 1, 'description': 'Timer'},
        ]
        return self.use('create_project', name='Lamp', parts=parts, **more)

    def test_a_project_is_made_and_changed(self):
        created = self.create(notes='First.', links=[{'title': 'Idea', 'url': 'https://example.com'}])
        self.assertEqual(created['not_in_inventory'], ['NE555P'])
        project = created['project_id']
        self.assertEqual(self.use('list_projects')['projects'][0]['can_build'], 0)
        shown = self.use('get_project', project_id=project, units=3)
        self.assertEqual([(part['needed'], part.get('missing')) for part in shown['parts']], [(6, 1), (3, 3)])
        self.use(
            'update_project',
            project_id=project,
            status='building',
            add_notes='Second.',
            add_links=[{'url': 'http://a.b'}],
        )
        shown = self.use('get_project', project_id=project)
        self.assertEqual((shown['status'], shown['notes'], len(shown['links'])), ('building', 'First.\n\nSecond.', 2))
        first, second = (part['line_id'] for part in shown['parts'])
        self.use('change_project_part', project_id=project, line_id=first, part='R2', quantity=1)
        self.use('remove_project_part', project_id=project, line_id=second)
        self.use('add_project_parts', project_id=project, parts=[{'part': 'R2', 'quantity': 3}])
        parts = self.use('get_project', project_id=project)['parts']
        self.assertEqual([(part['part'], part['quantity']) for part in parts], [('R2', 4)])
        self.assertEqual(self.part('R1')['quantity'], 5)

    def test_a_power_budget(self):
        project = self.create()['project_id']
        rail = {'project_id': project, 'name': 'Battery', 'kind': 'source', 'voltage_v': 3.7, 'battery_mah': 1000}
        source = self.use('set_supply_rail', **rail)['id']
        regulator = {'project_id': project, 'name': '3V3', 'kind': 'linear', 'voltage_v': 3.3, 'fed_by': source}
        rail = self.use('set_supply_rail', **regulator)['id']
        line = self.use('get_project', project_id=project)['parts'][0]['line_id']
        self.use('set_part_power', project_id=project, line_id=line, rail_id=rail, current_a='50 mA')
        budget = self.use('get_power_budget', project_id=project)
        # Two pieces for one unit.
        self.assertEqual((budget['battery_hours'], budget['rails'][1]['current_a']), (10, 0.1))
        flow = self.use('get_power_flow', project_id=project)
        self.assertAlmostEqual(flow['heat_w'], 0.04)
        self.assertIn('active or average', self.use_wrongly('get_power_flow', project_id=project, mode='peak'))
        # One of the two pieces on another rail, and back.
        split = self.use('split_part_pieces', project_id=project, line_id=line, pieces=1, rail_id=source)['id']
        rails = self.use('get_power_budget', project_id=project)['rails']
        self.assertEqual([rail['current_a'] for rail in rails], [0.1, 0.05])
        self.assertIn('only one', self.use_wrongly('split_part_pieces', project_id=project, line_id=line, pieces=1))
        self.use('join_part_pieces', project_id=project, line_id=line, other=split)
        supplies = self.use('get_block_diagram', project_id=project)['supplies']
        self.assertEqual([supply['name'] for supply in supplies], ['Battery', '3V3'])
        self.use('set_supply_rail', **regulator, rail_id=rail, max_current_a='80 mA')
        self.assertEqual(self.use('get_power_budget', project_id=project)['rails'][1]['state'], 'over')
        self.assertIn('Delete that first', self.use_wrongly('remove_supply_rail', project_id=project, rail_id=source))
        self.use('remove_supply_rail', project_id=project, rail_id=rail)
        self.assertEqual(len(self.use('get_power_budget', project_id=project)['rails']), 1)

    def test_a_supply_is_designed_and_used(self):
        cell = {'name': 'LiPo', 'voltage': '3.7 V', 'battery': '1000 mAh'}
        needs = [{'voltage': '1.8 V', 'current': '100 mA', 'average': '10 mA'}]
        found = self.use('get_supply_designs', source=cell, needs=needs)
        self.assertIn('Recommended', found['designs'][0]['goals'])
        self.assertGreater(found['designs'][0]['battery_hours'], 100)
        self.assertIn('Give source and needs', self.use_wrongly('get_supply_designs'))

        project = self.create()['project_id']
        self.assertIn('has none yet', self.use_wrongly('get_supply_designs', project_id=project))
        rail = {'project_id': project, 'name': 'USB', 'kind': 'source', 'voltage_v': 5, 'max_current_a': '500 mA'}
        source = self.use('set_supply_rail', **rail)['id']
        regulator = {'project_id': project, 'name': '3V3', 'kind': 'linear', 'voltage_v': 3.3, 'fed_by': source}
        old = self.use('set_supply_rail', **regulator)['id']
        line = self.use('get_project', project_id=project)['parts'][0]['line_id']
        self.use('set_part_power', project_id=project, line_id=line, rail_id=old, current_a='50 mA')
        # The source and the needs are those of the project.
        design = self.use('get_supply_designs', project_id=project)['designs'][0]
        self.assertAlmostEqual(design['rails'][0]['current_a'], 0.1)
        wrong = self.use_wrongly('use_supply_design', project_id=project, design='nope')
        self.assertIn('Choose one again', wrong)
        copy = self.use('use_supply_design', project_id=project, design=design['key'], as_copy=True)['project_id']
        self.assertNotEqual(copy, project)
        self.assertNotIn('made_by', str(self.use('get_power_budget', project_id=project)['rails']))
        # A part keeps its place when the agent asks for more current at its voltage.
        more = [{'voltage': '3.3 V', 'current': '300 mA'}]
        design = self.use('get_supply_designs', project_id=project, needs=more)['designs'][0]
        self.use('use_supply_design', project_id=project, needs=more, design=design['key'])
        budget = self.use('get_power_budget', project_id=project)
        [made] = [rail for rail in budget['rails'] if rail['name'] == '3.3 V']
        self.assertAlmostEqual(made['current_a'], 0.1)

    def test_parts_and_projects_make_their_rails(self):
        self.add_part('USB', description='CONN RCPT USB2.0 TYPE-C', category='Connectors - USB')
        rows = [{'name': name, 'value': value, 'source': 'Ratings'} for name, value in SOURCE.items()]
        self.use('set_datasheet_values', part='USB', values=rows)
        buck = self.use('create_project', name='Buck', parts=[{'part': 'R1', 'quantity': 3}])['project_id']
        values = [{'name': name, 'value': value} for name, value in BUCK.items()]
        self.use('set_project_supply', project_id=buck, values=values)
        parts = [{'part': 'USB', 'quantity': 1}, {'uses_project': buck, 'quantity': 2}]
        lamp = self.use('create_project', name='Lamp', parts=parts)
        self.assertEqual(lamp['too_few_for_one_unit'], ['R1'])
        project = lamp['project_id']
        [five] = self.use('get_power_budget', project_id=project)['rails']
        self.assertEqual((five['name'], five['voltage_v']), ('5 V', '5'))
        lines = self.use('get_project', project_id=project)['parts']
        line = next(part['line_id'] for part in lines if part.get('uses_project') == buck)
        self.use('set_part_power', project_id=project, line_id=line, rail_id=five['id'])
        rails = self.use('get_power_budget', project_id=project)['rails']
        self.assertEqual([rail['name'] for rail in rails], ['5 V', '3.3 V'])

    def test_wrong_supplies_of_a_project_change_nothing(self):
        project = self.create()['project_id']
        for values, message in (
            ([{'name': 'forward_v', 'value': '2 V'}], 'Use only these names'),
            ([{'name': 'source_v', 'value': '5 V'}, {'name': 'output_v', 'value': '5 V'}], 'not both'),
        ):
            with self.subTest(values=values):
                self.assertIn(message, self.use_wrongly('set_project_supply', project_id=project, values=values))
        self.assertEqual(self.get(f'projects/{project}/values')['values'], [])

    def test_mistakes_change_nothing(self):
        self.assertIn('Choose a status', self.use_wrongly('create_project', name='Lamp', status='lost'))
        self.assertIn('list of objects', self.use_wrongly('create_project', name='Lamp', parts=['R1']))
        self.assertEqual(self.use('list_projects')['projects'], [])
        self.assertIn('not found', self.use_wrongly('get_project', project_id=5))
        self.assertIn('number of a project', self.use_wrongly('get_project', project_id='Lamp'))

    def test_projects_are_planned_together_and_copied(self):
        project = self.create()['project_id']
        plan = self.use('get_project_plan', projects=[{'id': project, 'units': 3}])
        self.assertEqual({part['part_number']: part['missing'] for part in plan['parts']}, {'R1': 1, 'NE555P': 3})
        self.assertEqual(self.use('refill_for_plan', projects=[{'id': project, 'units': 3}])['added_or_raised'], 2)
        self.assertIn(
            'at least one project',
            self.use_wrongly('get_project_plan', projects=[{'units': 1}]).replace(
                'needs its number', 'at least one project'
            ),
        )
        copied = self.use('copy_project', project_id=project, name='Lamp v2')
        self.assertEqual(self.use('get_project', project_id=copied['project_id'])['name'], 'Lamp v2')

    def test_two_versions_of_a_project_are_compared(self):
        project = self.create()['project_id']
        copied = self.use('copy_project', project_id=project)['project_id']
        self.use('add_project_parts', project_id=copied, parts=[{'part': 'R2', 'quantity': 3}])
        found = self.use('compare_projects', first_id=project, second_id=copied)
        [row] = found['parts']
        self.assertEqual((row['change'], row['second']['part_number'], row['second']['quantity']), ('added', 'R2', 3))
        self.assertEqual((found['same_parts'], 'cost' in found), (2, False))
        self.assertIn('two different', self.use_wrongly('compare_projects', first_id=project, second_id=project))
        self.assertIn('numbers of projects', self.use_wrongly('compare_projects', first_id='Lamp', second_id=copied))

    def test_the_refill_list(self):
        parts = [{'part': 'R1', 'quantity': 30}, {'part': 'NE555P', 'quantity': 2}, {'part': 'R2'}]
        self.assertEqual(self.use('add_to_refill_list', parts=parts)['not_in_inventory'], ['NE555P'])
        self.use('add_to_refill_list', parts=[{'part': 'ne555p', 'quantity': 4}])
        items = self.use('get_refill_list')['items']
        self.assertEqual([(item['part'], item['quantity']) for item in items], [('R1', 30), ('NE555P', 4), ('R2', 10)])
        self.use('remove_from_refill_list', item_id=items[0]['item_id'])
        self.assertIn('not on the refill', self.use_wrongly('remove_from_refill_list', item_id=items[0]['item_id']))
        self.assertIn('at least 1', self.use_wrongly('add_to_refill_list', parts=[{'part': 'R1', 'quantity': 0}]))
        self.assertEqual(len(self.get('refill')['items']), 2)
        # Without a connected supplier there are no prices, and the agent is told why.
        self.assertIn('Settings', self.use_wrongly('get_refill_list', with_prices=True))

    def test_what_a_project_lacks_goes_on_the_refill_list(self):
        project = self.create()['project_id']
        self.use('refill_project', project_id=project, units=4)
        items = self.use('get_refill_list')['items']
        self.assertEqual({item['part']: item['quantity'] for item in items}, {'R1': 3, 'NE555P': 4})


class DatasheetTests(AgentTestCase):
    """What agents may fill in for a part."""

    def setUp(self):
        super().setUp()
        self.add_part('LED1', component_type='LEDs', led_color='Red', size_code='0603')
        self.add_part('U1', category='Integrated Circuits - Microcontrollers')
        self.add_part('C1', **CAPACITOR, quantity=5, location='Drawer 2')

    def fill(self, part='LED1', **values):
        rows = [{'name': name, 'value': value, 'source': 'Table 2', 'page': 3} for name, value in values.items()]
        return self.use('set_datasheet_values', part=part, values=rows)

    def test_values_are_marked_until_the_user_checks_them(self):
        [led] = self.use('list_datasheet_values', kind='led')['parts']
        self.assertEqual((led['id'], led['missing']), ('LED1', ['forward_v', 'current_a', 'max_current_a']))
        self.fill(forward_v='2.1 V', current_a='20mA')
        [value, _] = self.get('part/data', id='LED1')['values']
        self.assertEqual((value['text'], value['agent'], value['page']), ('2.1 V', 'Claude Code', 3))
        self.assertFalse(value['is_checked'])
        self.assertTrue(self.use('get_part', part='LED1')['datasheet_values']['forward_v']['not_checked_by_user'])
        # Until then, an agent can put it right.
        self.assertNotIn('kept', self.fill(forward_v='2.0 V'))
        self.post('part/checked', {'what': 'values'}, id='LED1')
        filled = self.fill(forward_v='3 V', current_a='20 mA', max_current_a='30 mA')
        self.assertEqual(filled['kept'], ['forward_v'])
        self.assertEqual([row['text'] for row in self.get('part/data', id='LED1')['values']], ['2 V', '20 mA', '30 mA'])
        parts = self.use('list_datasheet_values', only_missing=True)['parts']
        self.assertEqual([part['id'] for part in parts], ['U1'])

    def test_wrong_values_change_nothing(self):
        good = {'name': 'forward_v', 'value': '2.1 V', 'source': 'Table 2'}
        for wrong, message in (
            ({'name': 'current_a', 'value': '20', 'source': 'Table 2'}, 'add the unit'),
            ({'name': 'current_a', 'value': '20 mA'}, 'needs source'),
            ({'name': 'reference_v', 'value': '0.8 V', 'source': 'Table 2'}, 'different kinds'),
            ({'name': 'color', 'value': 'Red', 'source': 'Table 2'}, 'no value'),
        ):
            with self.subTest(wrong=wrong):
                self.assertIn(message, self.use_wrongly('set_datasheet_values', part='LED1', values=[good, wrong]))
        self.assertEqual(self.get('part/data', id='LED1')['values'], [])

    def test_the_rest_of_a_part_cannot_be_changed(self):
        before = self.part('LED1')
        self.fill(forward_v='2.1 V')
        self.assertEqual(self.part('LED1'), before)

    def test_companions_are_listed_and_matched(self):
        rows = [
            {'type': 'Capacitors', 'value': '100nF', 'rating': '10V', 'quantity': 4, 'purpose': 'One at each VDD pin'},
            {'type': 'Others', 'name': '8 MHz crystal', 'purpose': 'Clock'},
        ]
        rows = [{**row, 'source': 'Figure 12'} for row in rows]
        for _ in range(2):
            # Doing it again replaces them.
            self.assertEqual(self.use('set_companion_parts', part='U1', companions=rows)['added'], 2)
        first, second = self.use('get_companion_parts', part='U1', units=2)['companions']
        self.assertEqual((first['needed'], first['missing'], first['use_one_of'][0]['id']), (8, 3, 'C1'))
        self.assertEqual((second['what'], second['missing']), ('8 MHz crystal', 2))
        self.refused('POST', 'part/checked', {'what': 'everything'}, id='U1')
        self.post('part/checked', {'what': 'companions'}, id='U1')
        filled = self.use('set_companion_parts', part='U1', companions=rows[:1])
        self.assertEqual((filled['added'], filled['already_listed_by_user']), (0, 1))
        self.assertEqual(len(self.get('part/data', id='U1')['companions']), 2)

    def test_wrong_companions_change_nothing(self):
        good = {'type': 'Capacitors', 'value': '1uF', 'purpose': 'Input', 'source': 'Page 1'}
        self.use('set_companion_parts', part='U1', companions=[good])
        for wrong, message in (
            ({'value': 'large'}, 'Companion 2: Enter the value'),
            ({'source': ''}, 'Companion 2 needs source'),
            ({'part_id': 'Missing'}, 'not in the inventory'),
            ({'part_id': 'U1'}, 'itself'),
        ):
            with self.subTest(wrong=wrong):
                self.assertIn('Only LEDs', self.use_wrongly('set_companion_parts', part='C1', companions=[good]))
                rows = [good, {**good, **wrong}]
                self.assertIn(message, self.use_wrongly('set_companion_parts', part='U1', companions=rows))
        self.assertEqual(len(self.get('part/data', id='U1')['companions']), 1)

    def test_a_calculator_takes_values_from_the_part(self):
        self.add_part('R150', **{**RESISTOR, 'resistance_ohm': '150', 'power_w': '0.25'})
        self.fill(forward_v='2 V', current_a='20 mA', max_current_a='25 mA')
        found = self.use('calculate', kind='led', part='LED1', supply='5V')
        self.assertEqual(found['results'][0]['output'], '20 mA')
        self.assertEqual(found['taken_from_part'], {'forward': '2', 'current': '20m'})
        found = self.use('calculate', kind='led', part='LED1', supply='5V', current='30 mA')
        self.assertEqual(found['warnings'], ['This LED may get at most 25 mA.'])


class StockTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R1', quantity=5)

    def test_the_stock_needs_a_permission(self):
        self.assertFalse(STOCK_TOOLS & set(self.tools()))
        self.assertIn('Settings > Agents', self.use_wrongly('change_stock', part='R1', change=-1))
        self.assertIn('Settings > Agents', self.use_wrongly('build_project', project_id=1))
        self.allow_stock()
        self.assertLess(STOCK_TOOLS, set(self.tools()))
        self.use('change_stock', part='R1', change=-1)
        self.allow_stock(False)
        self.use_wrongly('change_stock', part='R1', change=-1)
        self.assertEqual(self.part('R1')['quantity'], 4)

    def test_a_change_has_the_name_of_the_agent_and_can_be_undone(self):
        self.allow_stock()
        self.assertEqual(self.use('change_stock', part='r1', change=-3, note='Lamp')['quantity'], 2)
        # A single piece is no step, which would join the user's own.
        self.use('change_stock', part='R1', change=1)
        changes = self.get('part', id='R1')['changes']
        self.assertEqual(
            [(change['reason'], change['note'], change['can_undo']) for change in changes[:2]],
            [('agent', 'Claude Code', True), ('agent', 'Claude Code, Lamp', True)],
        )
        self.post('part/stock/undo', {'change': changes[1]['id']}, id='R1')
        self.assertEqual(self.part('R1')['quantity'], 6)
        self.assertIn('below zero', self.use_wrongly('change_stock', part='R1', change=-7))
        self.assertIn('non-zero', self.use_wrongly('change_stock', part='R1', change=0))
        self.assertIn('at most', self.use_wrongly('change_stock', part='R1', change=1, note='x' * 200))
        self.assertEqual(self.part('R1')['quantity'], 6)

    def test_a_build_has_the_name_of_the_agent_and_can_be_undone(self):
        self.allow_stock()
        project = self.use('create_project', name='Lamp', parts=[{'part': 'R1', 'quantity': 2}])['project_id']
        self.assertIn('Missing: 1 of R1', self.use_wrongly('build_project', project_id=project, units=3))
        self.assertEqual(self.part('R1')['quantity'], 5)
        self.use('build_project', project_id=project, units=2, note='For the desk')
        self.use('build_project', project_id=project, parts=[{'part': 'R1', 'quantity': 1}])
        self.assertEqual(self.part('R1')['quantity'], 0)
        builds = self.use('get_project', project_id=project)['builds']
        self.assertEqual(
            [build['note'] for build in builds], ['Agent: Claude Code', 'Agent: Claude Code, For the desk']
        )
        self.post(f'projects/{project}/builds/{builds[1]["id"]}/undo')
        self.assertEqual(self.part('R1')['quantity'], 4)


if __name__ == '__main__':
    unittest.main()


class ProfileToolTests(AgentTestCase):
    """The power profiles that agents can fill in, try and use in projects."""

    PROFILE = {
        'params': [{'key': 'clock', 'label': 'Clock in MHz', 'default': '16'}],
        'inputs': [
            {'key': 'VDD', 'label': 'Digital', 'current': '=0.001 * params.clock'},
            {'key': 'VDDA', 'label': 'Analog', 'current': '2 mA'},
        ],
        'script': "companion('Capacitors', 100e-9, 'Decoupling')",
    }

    def setUp(self):
        super().setUp()
        self.add_part('MCU', description='IC MCU')
        self.add_part('USB', description='USB socket')
        self.call('PUT', 'part/values', data={'kind': 'source', 'values': SOURCE}, id='USB')

    def test_an_agent_fills_in_a_profile_that_the_user_checks(self):
        tried = self.use('try_power_profile', profile=self.PROFILE, params={'clock': '48'})
        self.assertAlmostEqual(tried['inputs']['VDD']['current'], 0.048)
        self.assertEqual(tried['companions'][0]['purpose'], 'Decoupling')
        self.use('set_power_profile', part='MCU', profile=self.PROFILE)
        shown = self.use('get_power_profile', part='MCU')
        self.assertEqual((shown['is_own'], shown['filled_in_by']), (True, 'Claude Code'))
        self.assertIn('led', [row['key'] for row in shown['templates']])
        self.assertFalse(self.get('part/profile', id='MCU')['is_checked'])
        self.post('part/profile/checked', id='MCU')
        message = self.use_wrongly('set_power_profile', part='MCU', profile={'inputs': []})
        self.assertIn('stays', message)

    def test_a_wrong_profile_is_explained(self):
        message = self.use_wrongly(
            'set_power_profile', part='MCU', profile={'inputs': [{'key': 'VDD', 'current': '=1 +'}]}
        )
        self.assertIn('not a formula', message)
        self.assertIn('Give part', self.use_wrongly('get_power_profile'))
        self.assertIn('There is no such template', self.use_wrongly('get_profile_template', template='nope'))
        self.assertEqual(self.use('get_profile_template', template='led')['key'], 'led')

    def test_a_project_uses_the_profile_with_its_parameters(self):
        self.use('set_power_profile', part='MCU', profile=self.PROFILE)
        project = self.use(
            'create_project', name='Board', parts=[{'part': 'USB', 'quantity': 1}, {'part': 'MCU', 'quantity': 1}]
        )['project_id']
        budget = self.use('get_power_budget', project_id=project)
        [five] = budget['rails']
        mcu = next(load for load in budget['loads'] if load['part_number'] == 'MCU')
        self.use('set_part_power', project_id=project, line_id=mcu['line_id'], rail_id=five['id'])
        self.use('set_part_power', project_id=project, line_id=mcu['line_id'], input='VDDA', rail_id=five['id'])
        self.use('set_part_parameters', project_id=project, line_id=mcu['line_id'], params={'clock': '100'})
        [five] = self.use('get_power_budget', project_id=project)['rails']
        self.assertAlmostEqual(five['current_a'], 0.102)
        wrong = self.use_wrongly('set_part_parameters', project_id=project, line_id=mcu['line_id'], params={'x': '1'})
        self.assertIn('no parameter x', wrong)
        [group] = [
            group for group in self.use('get_project_companions', project_id=project)['parts'] if group['part'] == 'MCU'
        ]
        self.assertEqual((group['companions'][0]['purpose'], group['companions'][0]['needed']), ('Decoupling', 1))

    def test_an_agent_chooses_pins_and_hears_about_companions(self):
        pins = [{'key': key, 'label': key, 'kind': 'passthrough', 'from': 'VDD'} for key in ('PA0', 'PA1')]
        self.use('set_power_profile', part='MCU', profile={'inputs': [{'key': 'VDD'}], 'outputs': pins})
        self.call('POST', 'part/companions', data={'type': 'Others', 'name': 'Crystal', 'purpose': 'Clock'}, id='MCU')
        project = self.use('create_project', name='Board', parts=[{'part': 'USB', 'quantity': 1}])['project_id']
        added = self.use('add_project_parts', project_id=project, parts=[{'part': 'MCU', 'quantity': 2}])
        [companion] = added['companions_to_add']
        self.assertEqual((companion['for_part'], companion['what'], companion['quantity']), ('MCU', 'Crystal', 2))
        budget = self.use('get_power_budget', project_id=project)
        line = next(load['line_id'] for load in budget['loads'] if load['part_number'] == 'MCU')
        self.use('set_part_power', project_id=project, line_id=line, rail_id=budget['rails'][0]['id'])
        self.use('set_part_outputs', project_id=project, line_id=line, outputs=['PA1'])
        rails = self.use('get_power_budget', project_id=project)['rails']
        self.assertEqual([rail['name'] for rail in rails], ['5 V', 'PA1'])

    def test_companions_can_have_conditions_and_formulas(self):
        companions = [
            {
                'type': 'Resistors',
                'formula': "nearest((inputs.VDD.voltage - 2) / 0.01, 'E24', 'up')",
                'condition': 'inputs.VDD.connected',
                'purpose': 'Series resistor',
                'source': 'Page 3',
            }
        ]
        self.use('set_power_profile', part='MCU', profile={'inputs': [{'key': 'VDD', 'label': 'Supply'}]})
        self.use('set_companion_parts', part='MCU', companions=companions)
        [row] = self.use('get_power_profile', part='MCU')['companions']
        self.assertEqual((row['condition'], row['formula']), (companions[0]['condition'], companions[0]['formula']))
        project = self.use(
            'create_project', name='Lamp', parts=[{'part': 'USB', 'quantity': 1}, {'part': 'MCU', 'quantity': 1}]
        )['project_id']
        [group] = self.use('get_project_companions', project_id=project)['parts']
        [row] = group['companions']
        self.assertEqual((row['is_needed'], row['state']), (False, 'not-needed'))
        self.use('set_power_profile', part='MCU', profile={'inputs': [{'key': 'VDD', 'max_v': '5.5 V'}]})
        connected = self.use('connect_power', project_id=project)['connected']
        self.assertEqual([(one['part'], one['rail']) for one in connected], [('MCU', '5 V')])

        def state():
            return self.use('get_project_companions', project_id=project)['parts'][0]['companions'][0]['state']

        self.assertEqual(state(), 'open')
        skip = {'project_id': project, 'line_id': group['line_id'], 'key': row['key']}
        self.use('skip_project_companion', **skip, is_skipped=True)
        self.assertEqual(state(), 'skipped')
        self.use('skip_project_companion', **skip, is_skipped=False)
        self.assertEqual(state(), 'open')
        usb = self.use('get_project', project_id=project)['parts'][0]['line_id']
        self.use('cover_project_companion', **skip, covered_by=usb)
        self.assertEqual(state(), 'covered')
        self.use('cover_project_companion', **skip)
        self.assertEqual(state(), 'open')

    def test_a_project_that_others_use_gets_companions_and_keeps_the_users_profile(self):
        module = self.use('create_project', name='Buck module', parts=[{'part': 'MCU', 'quantity': 1}])['project_id']
        added = self.use(
            'add_project_companions',
            project_id=module,
            companions=[{'type': 'Capacitors', 'value': '10uF', 'purpose': 'At its input'}],
        )
        self.assertEqual(added['added'], 1)
        [row] = self.use('get_power_profile', project_id=module)['companions']
        self.assertEqual(row['purpose'], 'At its input')
        board = self.use('create_project', name='Board', parts=[{'uses_project': module, 'quantity': 2}])['project_id']
        groups = self.use('get_project_companions', project_id=board)['parts']
        self.assertEqual(groups[0]['companions'][0]['needed'], 2)
        # What the user saves stays.
        self.call('PUT', f'projects/{module}/profile', data={'profile': {'inputs': [{'key': 'VIN', 'label': 'In'}]}})
        message = self.use_wrongly('set_power_profile', project_id=module, profile={'inputs': []})
        self.assertIn('stays', message)
