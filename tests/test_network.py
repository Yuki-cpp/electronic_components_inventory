"""Opening the app to other devices on the local network, and what they may not do."""

import contextlib
import io
import json
import socket
import unittest
from ipaddress import IPv4Network
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from helpers import AppTestCase

from component_inventory import __main__ as program
from component_inventory import auth, network
from component_inventory.app import HEADER, create_app
from component_inventory.server import read_to_the_end

ADDRESS = 'http://192.168.1.20:8765'
# Stand-ins for a computer with two addresses. They lead back to this computer, so that the tests can listen there.
WIFI = network.OwnNetwork('127.0.0.2', IPv4Network('192.168.1.0/24'), 'Wi-Fi')
CABLE = network.OwnNetwork('127.0.0.3', IPv4Network('10.0.0.0/8'), 'Ethernet')
# No computer has this address, because it is only for examples.
GONE = '192.0.2.5'


class NetworkTests(AppTestCase):
    def setUp(self):
        super().setUp()
        # The tests listen on this computer only, and on any free port.
        self.app.config.update(NETWORK_HOST='127.0.0.1', NETWORK_PORT=0)
        self.network = self.app.extensions['network']
        self.addCleanup(self.network.close)
        self.set_own_networks(WIFI, CABLE)

    def set_own_networks(self, *networks):
        change = patch.object(network, 'own_networks', return_value=list(networks))
        change.start()
        self.addCleanup(change.stop)

    def allow(self, is_open=True, status=None, address='', clients=''):
        data = {'is_open': is_open, 'address': address, 'clients': clients}
        return self.call('PUT', 'settings/network', status, data)

    def shown(self):
        return self.get('settings')['network']

    def from_phone(self, path, base_url=ADDRESS, headers=None, phone='192.168.1.50', **options):
        """Send a request from another device that is signed in."""
        with self.app.app_context():
            cookie = f'{auth.cookie_name()}=test'
        headers = {HEADER: '1', 'Cookie': cookie, **(headers or {})}
        client = self.app.test_client(use_cookies=False)
        return client.open(
            path, base_url=base_url, headers=headers, environ_overrides={'REMOTE_ADDR': phone}, **options
        )

    def test_only_this_computer_can_open_it_at_first(self):
        shown = self.shown()
        self.assertEqual((shown['is_on'], shown['urls'], shown['problem']), (False, [], ''))
        self.assertIsNone(self.network.server)
        self.assertEqual(self.from_phone('/api/parts').status_code, 400)
        self.assertEqual(self.from_phone('/api/parts', 'http://localhost').status_code, 400)
        self.assertEqual(self.from_phone('/').status_code, 400)

    def test_access_starts_and_stops_at_once(self):
        self.assertIn('Other devices', self.allow()['message'])
        port = self.network.server.port
        self.assertEqual(self.shown()['urls'], [f'http://127.0.0.2:{port}/', f'http://127.0.0.3:{port}/'])
        with urlopen(f'http://127.0.0.1:{port}/api/session', timeout=10) as response:
            self.assertEqual(json.load(response)['state'], 'signed-out')
        self.assertEqual(self.from_phone('/api/parts').status_code, 200)
        self.assertIn('Only this computer', self.allow(False)['message'])
        with self.assertRaises(URLError):
            urlopen(f'http://127.0.0.1:{port}/api/session', timeout=5)
        self.assertEqual(self.from_phone('/api/parts').status_code, 400)

    def test_choice_is_kept_for_the_next_start(self):
        for is_open in (True, False):
            with self.subTest(is_open=is_open):
                self.allow(is_open)
                self.network.close()
                program.open_to_network(self.app)
                self.assertEqual(self.network.server is not None, is_open)

    def test_another_port_is_used_if_the_usual_one_is_taken(self):
        with socket.create_server(('127.0.0.1', 0)) as taken:
            self.app.config['NETWORK_PORT'] = taken.getsockname()[1]
            self.allow()
            self.assertNotEqual(self.network.server.port, taken.getsockname()[1])

    def test_two_programs_cannot_share_the_port(self):
        self.allow()
        self.app.config['NETWORK_PORT'] = self.network.server.port
        second = network.NetworkAccess(self.app)
        self.addCleanup(second.close)
        second.open()
        self.assertNotEqual(second.server.port, self.network.server.port)

    def test_failure_is_explained_and_not_remembered(self):
        with patch.object(network.WebServer, 'listen', side_effect=OSError):
            self.assertIn('could not be opened to the network', self.allow(status=500)['error'])
        with self.app.app_context():
            self.assertFalse(network.is_wanted())

    def test_other_devices_cannot_reach_settings_or_downloads(self):
        self.allow()
        routes = [
            (method, rule.rule)
            for rule in self.app.url_map.iter_rules()
            for method in rule.methods - {'HEAD', 'OPTIONS'}
            if rule.rule.startswith('/api/settings')
        ]
        self.assertGreater(len(routes), 10)
        for method, path in (*routes, ('POST', '/api/session/password'), ('POST', '/api/session/setup')):
            with self.subTest(method=method, path=path):
                response = self.from_phone(path, method=method, json={'is_open': False, 'confirm': 'RESET'})
                self.assertEqual(response.status_code, 403)
                self.assertIn('only available on the computer', response.get_json()['error'])
        self.assertIsNotNone(self.network.server)
        self.assertFalse(self.from_phone('/api/overview').get_json()['can_manage'])
        with patch('component_inventory.api.files.find_kicad_zips', return_value=[self.downloads / 'a.zip']):
            self.assertEqual(self.get('downloads', since=0)['files'], ['a.zip'])
            self.assertEqual(self.from_phone('/api/downloads?since=0').get_json()['files'], [])

    def test_other_devices_sign_in_but_cannot_choose_the_first_password(self):
        self.allow()
        with self.app.app_context():
            auth.forget_password()
        state = self.from_phone('/api/session').get_json()
        self.assertEqual((state['state'], state['can_manage']), ('setup', False))
        reply = self.from_phone('/api/session', method='POST', json={'password': 'x'})
        self.assertIn('on the computer the app runs on', reply.get_json()['error'])

    def test_other_devices_can_change_parts(self):
        self.allow()
        data = {'id': 'A', 'component_type': 'Others', 'quantity': 1, 'description': 'x'}
        for origin, status in (('https://evil.example', 403), (ADDRESS, 201)):
            with self.subTest(origin=origin):
                response = self.from_phone('/api/parts', method='POST', json=data, headers={'Origin': origin})
                self.assertEqual(response.status_code, status)

    def test_internet_and_other_host_names_are_refused(self):
        self.allow()
        self.assertEqual(self.from_phone('/api/parts', 'http://evil.example:8765').status_code, 400)
        internet = {'REMOTE_ADDR': '8.8.8.8'}
        response = self.client.get('/api/session', base_url=ADDRESS, environ_overrides=internet)
        self.assertEqual(response.status_code, 400)
        with patch('socket.gethostname', return_value='Leos-PC'):
            for host in ('leos-pc', 'leos-pc.local'):
                self.assertEqual(self.from_phone('/api/parts', f'http://{host}:8765').status_code, 200)

    def test_other_host_names_are_refused_by_the_real_server(self):
        self.allow()
        request = Request(f'http://127.0.0.1:{self.network.server.port}/', headers={'Host': 'evil.example'})
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=10)
        caught.exception.close()
        self.assertEqual(caught.exception.code, 400)

    def test_real_server_survives_a_refused_upload(self):
        """The reply must arrive although nobody reads the file."""
        self.allow()
        request = Request(
            f'http://127.0.0.1:{self.network.server.port}/api/part/files?id=A',
            data=b'x' * 20_000_000,
            headers={HEADER: '1', 'Content-Type': 'application/octet-stream'},
        )
        with self.assertRaises(HTTPError) as caught:
            urlopen(request, timeout=20)
        self.assertEqual(json.load(caught.exception)['error'], 'Sign in first.')
        caught.exception.close()

    def is_reachable(self, address):
        with socket.socket() as probe:
            probe.settimeout(3)
            return probe.connect_ex((address, self.network.server.port)) == 0

    def test_it_listens_on_the_chosen_address_only(self):
        self.assertIn('at 127.0.0.2', self.allow(address='127.0.0.2')['message'])
        self.assertEqual(self.shown()['urls'], [f'http://127.0.0.2:{self.network.server.port}/'])
        self.assertTrue(self.is_reachable('127.0.0.2'))
        self.assertFalse(self.is_reachable('127.0.0.3'))
        self.assertFalse(self.is_reachable('127.0.0.1'))
        self.allow(address='127.0.0.3')
        self.assertFalse(self.is_reachable('127.0.0.2'))
        self.assertTrue(self.is_reachable('127.0.0.3'))

    def test_only_the_chosen_devices_get_an_answer(self):
        for clients, phone, status in (
            ('192.168.1.0/24', '192.168.1.50', 200),
            ('192.168.1.0/255.255.255.0', '192.168.1.50', 200),
            ('192.168.1.0/24', '192.168.2.50', 400),
            ('192.168.1.0/24', '10.0.0.5', 400),
            ('192.168.1.50', '192.168.1.50', 200),
            ('192.168.1.50', '192.168.1.51', 400),
            ('192.168.1.0/24, 10.0.0.5', '10.0.0.5', 200),
            ('', '10.0.0.5', 200),
        ):
            with self.subTest(clients=clients, phone=phone):
                self.allow(clients=clients)
                for path in ('/api/session', '/api/parts'):
                    self.assertEqual(self.from_phone(path, phone=phone).status_code, status)
                self.assertEqual(self.client.get('/api/parts').status_code, 200)

    def test_real_server_refuses_a_device_that_was_not_chosen(self):
        """The request really comes from 127.0.0.1, which counts as this computer, so that is switched off here."""
        self.allow(address='127.0.0.2', clients='192.168.1.0/24')
        url = f'http://127.0.0.2:{self.network.server.port}/api/session'
        with urlopen(url, timeout=10) as response:
            self.assertEqual(response.status, 200)
        with patch.object(self.network, 'answers', return_value=False), self.assertRaises(HTTPError) as caught:
            urlopen(url, timeout=10)
        caught.exception.close()
        self.assertEqual(caught.exception.code, 400)

    def test_ranges_are_shown_in_one_way(self):
        for text, shown in (
            ('192.168.1.7/24', '192.168.1.0/24'),
            (' 10.0.0.0/255.0.0.0 ,192.168.1.5,', '10.0.0.0/8, 192.168.1.5'),
            ('192.168.1.5, 192.168.1.5/32', '192.168.1.5'),
        ):
            with self.subTest(text=text):
                self.allow(clients=text)
                self.assertEqual(self.shown()['clients'], shown)

    def test_wrong_choices_are_explained_and_change_nothing(self):
        self.allow(address='127.0.0.2', clients='192.168.1.0/24')
        for choice, problem in (
            ({'clients': 'my phone'}, 'not a range'),
            ({'clients': '192.168.1.0/33'}, 'not a range'),
            ({'clients': '192.168.1.0 255.255.255.0'}, 'not a range'),
            ({'clients': 'fe80::/10'}, 'not a range'),
            ({'clients': '192.168.1.0'}, 'Add a netmask'),
            ({'clients': '0.0.0.0/0'}, 'internet'),
            ({'clients': '192.168.1.0/24, 8.8.8.0/24'}, 'internet'),
            ({'address': GONE}, GONE),
            ({'address': '0.0.0.0'}, '0.0.0.0'),
        ):
            with self.subTest(choice=choice):
                self.assertIn(problem, self.allow(status=400, **choice)['error'])
                shown = self.shown()
                self.assertEqual((shown['address'], shown['clients']), ('127.0.0.2', '192.168.1.0/24'))
                self.assertEqual(self.from_phone('/api/parts', phone='10.0.0.5').status_code, 400)
        # Leaving the choice out must not open it to everyone.
        self.refused('PUT', 'settings/network', {'is_open': True})

    def test_choice_of_address_and_devices_is_kept(self):
        self.allow(address='127.0.0.2', clients='192.168.1.0/24')
        self.network.close()
        program.open_to_network(self.app)
        self.assertEqual(self.network.server.bind_addr[0], '127.0.0.2')
        self.assertEqual(self.from_phone('/api/parts', phone='10.0.0.5').status_code, 400)
        self.allow(False)
        shown = self.shown()
        self.assertEqual((shown['is_on'], shown['address'], shown['clients']), (False, '127.0.0.2', '192.168.1.0/24'))

    def test_it_stays_closed_while_the_chosen_address_is_gone(self):
        self.allow(address='127.0.0.2', clients='192.168.1.0/24')
        self.network.close()
        with self.app.app_context():
            network.save_settings(network_address=GONE)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            program.open_to_network(self.app)
        self.assertIn(GONE, output.getvalue())
        self.assertIsNone(self.network.server)
        self.assertEqual(self.from_phone('/api/parts').status_code, 400)
        shown = self.shown()
        self.assertEqual((shown['is_on'], shown['urls'], shown['address']), (True, [], GONE))
        self.assertIn(f'does not have the address {GONE}', shown['problem'])
        # This computer still gets in, and can choose another address.
        self.allow(address='127.0.0.3')
        self.assertEqual(self.shown()['problem'], '')

    def test_an_address_that_goes_away_while_the_app_runs_is_reported(self):
        self.allow(address='127.0.0.2')
        self.set_own_networks(CABLE)
        shown = self.shown()
        self.assertEqual(shown['urls'], [])
        self.assertIn('does not have the address 127.0.0.2', shown['problem'])

    def test_a_change_that_fails_keeps_the_old_choice_working(self):
        self.allow(address='127.0.0.2', clients='192.168.1.0/24')
        self.set_own_networks(WIFI, network.OwnNetwork(GONE, IPv4Network('192.0.2.0/24'), 'Broken'))
        self.assertIn('could not be opened', self.allow(address=GONE, status=500)['error'])
        self.assertTrue(self.is_reachable('127.0.0.2'))
        self.assertEqual(self.network.clients, (IPv4Network('192.168.1.0/24'),))
        self.assertEqual(self.shown()['address'], '127.0.0.2')


class OwnNetworksTests(unittest.TestCase):
    def test_addresses_come_with_their_range_and_connection(self):
        def adapter(name, address, prefix):
            return SimpleNamespace(
                ips=[SimpleNamespace(ip=address, network_prefix=prefix, nice_name=name, is_IPv4=':' not in address[0])]
            )

        adapters = [
            adapter('Loopback', '127.0.0.1', 8),
            adapter('Not connected', '169.254.0.169', 16),
            adapter('Wi-Fi', ('fe80::1', 0, 4), 64),
            adapter('vEthernet (WSL)', '172.30.128.1', 20),
            adapter('Wi-Fi', '192.168.1.7', 24),
        ]
        with (
            patch.object(network.ifaddr, 'get_adapters', return_value=adapters),
            patch.object(network.socket, 'socket') as probe,
        ):
            probe.return_value.__enter__.return_value.getsockname.return_value = ('192.168.1.7', 1)
            found = network.own_networks()
        self.assertEqual(
            [(own.address, str(own.network), own.name) for own in found],
            [('192.168.1.7', '192.168.1.0/24', 'Wi-Fi'), ('172.30.128.1', '172.30.128.0/20', 'vEthernet (WSL)')],
        )

    def test_the_real_ones_can_be_read(self):
        for own in network.own_networks():
            self.assertIn(network.ip_address(own.address), own.network)


class ReadToTheEndTests(unittest.TestCase):
    def test_the_app_answers_after_the_whole_request_has_arrived(self):
        """Whether an unread upload breaks the connection depends on timing, so this looks at what is left."""
        body = io.BytesIO(b'x' * 1_000_000)
        app = read_to_the_end(lambda environ, start_response: [b'refused'])
        self.assertEqual(app({'wsgi.input': body}, None), [b'refused'])
        self.assertEqual(body.read(), b'')

    def test_a_connection_that_breaks_does_not_lose_the_answer(self):
        class Broken:
            def read(self, size):
                raise TimeoutError

        app = read_to_the_end(lambda environ, start_response: [b'refused'])
        self.assertEqual(app({'wsgi.input': Broken()}, None), [b'refused'])


class ServerTests(AppTestCase):
    """The app on a machine of its own, such as in a container. Every request then comes from another device."""

    def restart(self):
        self.app = create_app(
            {
                'TESTING': True,
                'DATABASE': str(self.database),
                'DOWNLOADS': str(self.downloads),
                'IS_SERVER': True,
                'HOST_NAMES': ('inventory.example.com',),
            }
        )
        self.client = self.app.test_client()

    def ask(self, method, path, data=None, base_url='http://192.168.1.20:8765', address='192.168.1.50', origin=None):
        headers = {HEADER: '1', **({'Origin': origin} if origin else {})}
        return self.client.open(
            f'/api/{path}',
            method=method,
            json=data,
            base_url=base_url,
            headers=headers,
            environ_overrides={'REMOTE_ADDR': address},
        )

    def code(self):
        with self.app.app_context():
            return auth.get_setup_code()

    def set_up(self, code, **options):
        return self.ask('POST', 'session/setup', {'password': 'a long password', 'code': code}, **options)

    def test_first_password_needs_the_code_from_the_log(self):
        state = self.ask('GET', 'session')
        self.assertTrue(state.get_json()['is_server'])
        self.assertNotIn(self.code(), state.get_data(as_text=True))
        for code in ('', 'AAAA-AAAA-AAAA', 'ä', ['x']):
            with self.subTest(code=code):
                self.assertEqual(self.set_up(code).status_code, 403)
        self.assertEqual(self.ask('GET', 'parts').status_code, 401)
        # Typed on a phone, without the dashes.
        self.assertEqual(self.set_up(f' {self.code().replace("-", "").lower()} ').status_code, 200)
        self.assertEqual(self.ask('GET', 'parts').status_code, 200)
        self.assertEqual(self.rows("SELECT * FROM settings WHERE name = 'setup_code'"), [])

    def test_a_used_code_does_not_work_again(self):
        code = self.code()
        self.assertEqual(self.set_up(code).status_code, 200)
        self.assertEqual(self.set_up(code).status_code, 409)

    def test_guessing_the_code_is_slowed_down(self):
        statuses = [self.set_up(f'WRNG-{number}').status_code for number in range(6)]
        self.assertEqual(statuses[0], 403)
        self.assertEqual(statuses[-1], 429)
        self.assertEqual(self.set_up(self.code()).status_code, 429)

    def test_code_stays_the_same_until_it_is_used(self):
        code = self.code()
        self.restart()
        self.assertEqual(self.code(), code)

    def test_settings_are_within_reach_after_signing_in_only(self):
        self.assertEqual(self.ask('GET', 'settings').status_code, 401)
        self.set_up(self.code())
        self.assertEqual(self.ask('GET', 'settings').status_code, 200)
        overview = self.ask('GET', 'overview').get_json()
        self.assertEqual((overview['can_manage'], overview['is_server']), (True, True))
        self.assertEqual(self.ask('PUT', 'settings/network', {'is_open': False}).status_code, 400)
        change = {'current': 'a long password', 'password': 'a longer password'}
        self.assertEqual(self.ask('POST', 'session/password', change).status_code, 200)

    def test_downloads_of_the_server_are_not_offered(self):
        self.set_up(self.code())
        with patch('component_inventory.api.files.find_kicad_zips', return_value=[self.downloads / 'a.zip']):
            for address in ('192.168.1.50', '127.0.0.1'):
                reply = self.ask('GET', 'downloads?since=0', address=address)
                self.assertEqual(reply.get_json()['files'], [])

    def test_only_its_own_names_and_networks_open_it(self):
        for base_url, address, status in (
            # A request from the machine itself comes through the container's network.
            ('http://localhost:8765', '172.17.0.1', 200),
            ('https://inventory.example.com', '172.17.0.2', 200),
            ('http://evil.example:8765', '192.168.1.50', 400),
            ('http://192.168.1.20:8765', '8.8.8.8', 400),
        ):
            with self.subTest(base_url=base_url, address=address):
                self.assertEqual(self.ask('GET', 'session', base_url=base_url, address=address).status_code, status)

    def test_changes_work_through_a_proxy_that_encrypts(self):
        base = 'http://inventory.example.com'
        for origin, status in (
            ('https://evil.example', 403),
            ('null', 403),
            ('https://inventory.example.com:444', 403),
            ('https://inventory.example.com', 200),
        ):
            with self.subTest(origin=origin):
                self.assertEqual(self.set_up(self.code(), base_url=base, origin=origin).status_code, status)


if __name__ == '__main__':
    unittest.main()
