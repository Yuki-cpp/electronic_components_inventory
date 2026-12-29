"""Signing in, and what nobody else may do."""

import re
import unittest
from contextlib import closing
from sqlite3 import connect
from unittest.mock import patch

from helpers import PASSWORD, AppTestCase

from component_inventory import auth, network
from component_inventory.api import session
from component_inventory.app import HEADER, create_app

OTHER = 'another good password'
HEADERS = {HEADER: '1'}


class FreshAppTestCase(AppTestCase):
    """An app that has no password yet, and a browser that never opened it."""

    def setUp(self):
        super().setUp()
        with self.app.app_context():
            auth.forget_password()
        self.client = self.app.test_client()

    def state(self, client=None):
        return self.call('GET', 'session', client=client)['state']

    def set_up(self):
        return self.post('session/setup', {'password': PASSWORD})

    def sign_in(self, password=PASSWORD, status=None, client=None):
        return self.call('POST', 'session', status, {'password': password}, client=client)


class SignInTests(FreshAppTestCase):
    def test_first_visit_chooses_the_password(self):
        self.assertEqual(self.state(), 'setup')
        for wrong in ('short', '', None, ['x' * 12], 'x' * 201):
            with self.subTest(wrong=wrong):
                self.assertIn('password', self.refused('POST', 'session/setup', {'password': wrong}))
        self.assertIn('Choose a password', self.refused('POST', 'session', {'password': 'x'}, 409))
        self.set_up()
        self.assertEqual(self.state(), 'signed-in')
        self.assertEqual(self.overview()['counts']['parts'], 0)
        # Nobody can choose another one afterwards.
        stranger = self.app.test_client()
        self.call('POST', 'session/setup', 409, {'password': OTHER}, client=stranger)
        self.assertEqual(self.state(stranger), 'signed-out')

    def test_signing_in_and_out(self):
        self.set_up()
        self.delete('session')
        self.assertEqual(self.state(), 'signed-out')
        self.assertIn('not right', self.sign_in('wrong password', 403)['error'])
        self.assertEqual(self.state(), 'signed-out')
        self.sign_in()
        self.assertEqual(self.state(), 'signed-in')

    def test_old_cookie_is_useless_after_signing_out(self):
        self.set_up()
        name = self.cookie().key
        token = self.cookie().value
        self.delete('session')
        thief = self.app.test_client()
        thief.set_cookie(name, token, domain='localhost')
        self.assertEqual(self.state(thief), 'signed-out')

    def cookie(self):
        with self.app.app_context():
            return self.client.get_cookie(auth.cookie_name())

    def test_cookie_is_kept_from_scripts_and_other_websites(self):
        reply = self.client.post('/api/session/setup', json={'password': PASSWORD}, headers=HEADERS)
        cookie = reply.headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)

    def test_neither_password_nor_session_can_be_read_from_the_database(self):
        self.set_up()
        content = self.database.read_bytes()
        self.assertNotIn(PASSWORD.encode(), content)
        self.assertNotIn(self.cookie().value.encode(), content)

    def test_sign_in_survives_a_restart_and_ends_after_a_while(self):
        self.set_up()
        cookie = self.cookie()
        self.restart()
        client = self.app.test_client()
        client.set_cookie(cookie.key, cookie.value, domain='localhost')
        self.assertEqual(self.state(client), 'signed-in')
        now = auth.time()
        with patch.object(auth, 'time', return_value=now + 20 * 86400):
            # Using it makes it last longer, so the browser gets the cookie again.
            reply = client.get('/api/session')
            self.assertIn(cookie.value, reply.headers['Set-Cookie'])
        with patch.object(auth, 'time', return_value=now + 49 * 86400):
            self.assertEqual(self.state(client), 'signed-in')
        with patch.object(auth, 'time', return_value=now + 80 * 86400):
            self.assertEqual(self.state(client), 'signed-out')

    def test_guessing_is_slowed_down_more_and_more(self):
        self.set_up()
        self.delete('session')
        for _attempt in range(4):
            self.sign_in('wrong', 403)
        reply = self.sign_in('wrong', 429)
        self.assertIn('Wait 30 seconds', reply['error'])
        # Not even the right password is looked at meanwhile.
        self.sign_in(PASSWORD, 429)
        now = auth.time()
        with patch.object(auth, 'time', return_value=now + 31):
            self.assertIn('Wait 1 minute', self.sign_in('wrong', 429)['error'].replace('60 seconds', '1 minute'))
        with patch.object(auth, 'time', return_value=now + 95):
            self.sign_in()
            self.delete('session')
            self.sign_in('wrong', 403)

    def test_waiting_time_has_a_limit_and_is_per_device(self):
        throttle = auth.Throttle()
        for _attempt in range(60):
            throttle.failed('192.168.1.50')
        self.assertAlmostEqual(throttle.wait('192.168.1.50'), auth.LONGEST_WAIT, delta=1)
        self.assertEqual(throttle.wait('192.168.1.51'), 0)

    def test_changing_the_password_signs_the_others_out(self):
        self.set_up()
        phone = self.app.test_client()
        self.sign_in(client=phone)
        change = {'current': 'wrong', 'password': OTHER}
        self.assertIn('current password', self.refused('POST', 'session/password', change, 403))
        self.assertIn('at least', self.refused('POST', 'session/password', {'current': PASSWORD, 'password': 'x'}))
        self.post('session/password', {'current': PASSWORD, 'password': OTHER})
        self.assertEqual((self.state(), self.state(phone)), ('signed-in', 'signed-out'))
        self.sign_in(PASSWORD, 403, phone)
        self.sign_in(OTHER, client=phone)
        self.assertIn('1 other browser.', self.post('session/sign-out-others')['message'])
        self.assertEqual((self.state(), self.state(phone)), ('signed-in', 'signed-out'))
        self.assertIn('No other', self.post('session/sign-out-others')['message'])

    def test_forgotten_password_can_be_replaced_without_losing_parts(self):
        self.set_up()
        self.add_part('KEPT')
        with self.app.app_context():
            auth.forget_password()
        self.assertEqual(self.state(), 'setup')
        self.get('parts', 401)
        self.post('session/setup', {'password': OTHER})
        self.assertEqual(self.listed(), ['KEPT'])


class NoPasswordTests(FreshAppTestCase):
    """The user can decide that the app needs no password."""

    PHONE = {'REMOTE_ADDR': '192.168.1.50'}

    def go_without(self, **data):
        return self.post('session/setup', {'no_password': True, **data})

    def turn_off(self, current=PASSWORD, status=None):
        return self.post('session/password/off', {'current': current}, status)

    def session(self, client=None):
        reply = self.call('GET', 'session', client=client)
        return reply['state'], reply['has_password']

    def test_a_password_is_asked_for_unless_the_user_says_otherwise(self):
        self.assertEqual(self.session(), ('setup', False))
        for data in ({}, {'no_password': False}, {'no_password': 'yes'}, {'no_password': None}):
            with self.subTest(data=data):
                self.refused('POST', 'session/setup', data)
        self.get('parts', 401)

    def test_starting_without_a_password_lets_every_browser_in(self):
        self.go_without()
        self.add_part('A')
        stranger = self.app.test_client()
        for client in (self.client, stranger):
            self.assertEqual(self.session(client), ('signed-in', False))
        self.assertEqual(self.call('GET', 'parts', client=stranger)['parts'][0]['id'], 'A')
        # A page to sign in that was still open gets on, whatever is typed there.
        self.sign_in('anything', client=stranger)

    def test_the_choice_survives_a_restart(self):
        self.go_without()
        app = create_app({'TESTING': True, 'DATABASE': str(self.database), 'DOWNLOADS': str(self.downloads)})
        self.assertEqual(self.session(app.test_client()), ('signed-in', False))

    def test_turning_the_password_off_needs_it(self):
        self.set_up()
        stranger = self.app.test_client()
        self.call('POST', 'session/password/off', 401, {'current': PASSWORD}, client=stranger)
        self.assertIn('not right', self.turn_off('wrong', 403)['error'])
        # Nor can the first page be used again to get rid of it.
        self.call('POST', 'session/setup', 409, {'no_password': True}, client=stranger)
        self.assertEqual(self.session(stranger), ('signed-out', True))
        self.turn_off()
        self.assertEqual(self.session(stranger), ('signed-in', False))
        self.assertEqual(self.rows('SELECT * FROM sessions'), [])
        self.assertIn('no password', self.turn_off(status=409)['error'])
        self.post('session/password', {'current': '', 'password': OTHER}, 409)

    def test_guessing_the_password_to_turn_it_off_is_slowed_down(self):
        self.set_up()
        for _attempt in range(4):
            self.turn_off('wrong', 403)
        self.turn_off('wrong', 429)
        self.turn_off(PASSWORD, 429)

    def test_turning_it_on_again_signs_everyone_else_out(self):
        self.set_up()
        old = self.app.test_client()
        self.sign_in(client=old)
        self.turn_off()
        self.assertIn('at least', self.refused('POST', 'session/setup', {'password': 'short'}))
        self.post('session/setup', {'password': OTHER})
        self.assertEqual(self.session(), ('signed-in', True))
        self.assertEqual(self.session(old), ('signed-out', True))
        self.call('GET', 'parts', 401, client=old)
        self.sign_in(PASSWORD, 403, old)
        self.sign_in(OTHER, client=old)

    def test_a_reset_asks_for_a_password_again(self):
        self.go_without()
        with self.app.app_context():
            auth.forget_password()
        self.assertEqual(self.session(), ('setup', False))
        self.get('parts', 401)

    def test_other_devices_get_in_but_not_to_the_settings(self):
        self.go_without()
        self.add_part('A')
        access = self.app.extensions['network']
        phone = self.app.test_client()

        def ask(method, path, **data):
            return phone.open(
                f'/api/{path}',
                method=method,
                json=data,
                headers=HEADERS,
                base_url='http://192.168.1.7:8765',
                environ_overrides=self.PHONE,
            ).status_code

        # Nobody gets in from outside while the app is closed to the network.
        self.assertEqual(ask('GET', 'parts'), 400)
        with patch.object(access, 'server', object()):
            self.assertEqual(ask('GET', 'parts'), 200)
            for method, path in (
                ('GET', 'settings'),
                ('GET', 'agents'),
                ('POST', 'agents'),
                ('POST', 'settings/reset'),
                ('POST', 'settings/backups/save'),
                ('POST', 'session/setup'),
                ('POST', 'session/password/off'),
            ):
                with self.subTest(path=path):
                    self.assertEqual(ask(method, path, password=OTHER, name='x'), 403)
            with patch.object(access, 'clients', network.read_clients('10.0.0.0/24')):
                self.assertEqual(ask('GET', 'parts'), 400)
        self.assertEqual(self.session(), ('signed-in', False))

    def test_a_server_needs_its_setup_code_to_go_without(self):
        self.app.config['IS_SERVER'] = True
        self.assertIn('setup code', self.refused('POST', 'session/setup', {'no_password': True}, 403))
        self.assertEqual(self.session(), ('setup', False))
        with self.app.app_context():
            code = auth.get_setup_code()
        self.go_without(code=code)
        self.assertEqual(self.session(), ('signed-in', False))
        # Everyone who gets here can change everything, so a code would protect nothing.
        self.set_up()
        self.assertEqual(self.session(), ('signed-in', True))

    def test_agents_still_need_their_key(self):
        self.go_without()
        self.assertEqual(self.client.post('/mcp', json={}).status_code, 401)

    def test_other_websites_are_still_refused(self):
        self.go_without()
        data = {'id': 'A', 'component_type': 'Others', 'quantity': 1, 'description': 'x'}
        for headers in ({}, {**HEADERS, 'Origin': 'https://evil.example'}):
            self.assertEqual(self.client.post('/api/parts', json=data, headers=headers).status_code, 403)
        for site, status in (('cross-site', 403), ('same-origin', 200), ('none', 200)):
            with self.subTest(site=site):
                reply = self.client.get('/api/parts', headers={'Sec-Fetch-Site': site})
                self.assertEqual(reply.status_code, status)
        self.assertEqual(self.client.get('/api/parts', headers={'Host': 'evil.example'}).status_code, 400)


class ProtectionTests(FreshAppTestCase):
    def every_route(self):
        for rule in self.app.url_map.iter_rules():
            if rule.rule.startswith('/api/'):
                for method in rule.methods - {'HEAD', 'OPTIONS'}:
                    yield method, rule.endpoint, rule.rule.replace('<name>', 'sizes')

    def test_everything_needs_the_sign_in(self):
        self.set_up()
        self.add_part('A')
        stranger = self.app.test_client()
        routes = list(self.every_route())
        self.assertGreater(len(routes), 45)
        for method, endpoint, path in routes:
            if endpoint in session.PUBLIC:
                continue
            with self.subTest(method=method, path=path):
                reply = stranger.open(path, method=method, headers=HEADERS, json={}, query_string={'id': 'A'})
                self.assertEqual((reply.status_code, reply.get_json()['error']), (401, 'Sign in first.'))
        self.assertEqual(self.listed(), ['A'])
        self.assertLessEqual(set(session.PUBLIC), {endpoint for _method, endpoint, _path in routes})

    def test_nothing_is_open_before_there_is_a_password(self):
        self.assertEqual(self.client.get('/api/parts').status_code, 401)
        self.assertEqual(self.client.get('/api/settings').status_code, 401)

    def test_changes_from_other_websites_are_refused(self):
        self.set_up()
        data = {'id': 'A', 'component_type': 'Others', 'quantity': 1, 'description': 'x'}
        for headers, status in (
            ({}, 403),
            ({'Origin': 'http://localhost'}, 403),
            ({**HEADERS, 'Origin': 'https://evil.example'}, 403),
            ({**HEADERS, 'Origin': 'null'}, 403),
            ({**HEADERS, 'Origin': 'http://localhost:9999'}, 403),
            ({**HEADERS, 'Origin': 'http://localhost'}, 201),
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.post('/api/parts', json=data, headers=headers).status_code, status)

    def test_reading_never_changes_anything(self):
        self.set_up()
        self.add_part('A')
        with closing(connect(self.database)) as db:
            before = list(db.iterdump())
            for method, _endpoint, path in self.every_route():
                if method == 'GET' and path != '/api/part/product-page':
                    self.client.get(path, query_string={'id': 'A'})
            self.assertEqual(list(db.iterdump()), before)

    def test_other_host_names_are_refused(self):
        self.assertEqual(self.client.get('/api/session', headers={'Host': 'evil.example'}).status_code, 400)
        self.assertEqual(self.client.get('/api/session', headers={'Host': '127.0.0.1:5000'}).status_code, 200)

    def test_replies_are_not_kept_or_framed(self):
        self.set_up()
        reply = self.client.get('/api/overview')
        self.assertEqual(reply.headers['Cache-Control'], 'no-store')
        self.assertEqual(reply.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(reply.headers['X-Frame-Options'], 'DENY')

    def test_mistakes_are_answered_in_json(self):
        self.set_up()
        self.assertEqual(self.refused('GET', 'nothing', status=404), 'That does not exist.')
        self.assertEqual(self.refused('PUT', 'overview', {}, 405), 'That request was refused.')
        for content in (b'', b'{', b'[]', b'"x"'):
            with self.subTest(content=content):
                reply = self.client.post('/api/parts', data=content, headers=HEADERS)
                self.assertEqual(reply.status_code, 400)
                self.assertIn('component type', reply.get_json()['error'])


class PageTests(FreshAppTestCase):
    """The interface itself. It holds no data, so it can be opened before signing in."""

    def setUp(self):
        super().setUp()
        self.static = self.folder / 'static'
        (self.static / 'assets').mkdir(parents=True)
        patcher = patch('component_inventory.frontend.FOLDER', self.static)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fetch(self, path):
        with self.client.get(path) as reply:
            return reply.status_code, reply.get_data(as_text=True), reply.headers

    def test_missing_build_is_explained(self):
        status, page, _headers = self.fetch('/')
        self.assertEqual(status, 503)
        self.assertIn('npm run build', page)

    def test_every_page_gets_the_interface_with_its_protection(self):
        (self.static / 'index.html').write_text('<p>app</p>')
        (self.static / 'assets' / 'app-1234.js').write_text('1')
        (self.folder / 'secret.txt').write_text('secret')
        for path in ('/', '/parts', '/matrix?type=LEDs', '/settings/lists'):
            with self.subTest(path=path):
                status, page, headers = self.fetch(path)
                self.assertEqual((status, page), (200, '<p>app</p>'))
                self.assertIn("script-src 'self'", headers['Content-Security-Policy'])
                self.assertNotRegex(headers['Content-Security-Policy'], r'https?:|\*')
                self.assertEqual(headers['Cache-Control'], 'no-cache')
        status, _script, headers = self.fetch('/assets/app-1234.js')
        self.assertEqual(status, 200)
        self.assertIn('immutable', headers['Cache-Control'])
        self.assertRegex(headers['Content-Type'], 'javascript')
        self.assertEqual(self.fetch('/assets/gone.js')[0], 404)
        for path in ('/../secret.txt', '/%2e%2e/secret.txt', '/assets/..%2f..%2fsecret.txt', '/..%5csecret.txt'):
            with self.subTest(path=path):
                self.assertNotIn('secret', self.fetch(path)[1])


class BuiltInterfaceTests(unittest.TestCase):
    def test_interface_loads_nothing_from_other_websites(self):
        from component_inventory.frontend import FOLDER

        if not (FOLDER / 'index.html').is_file():
            self.skipTest('The interface has not been built.')
        page = (FOLDER / 'index.html').read_text(encoding='utf-8')
        addresses = re.findall(r'(?:src|href)="([^"]*)"', page)
        self.assertTrue(addresses)
        self.assertEqual([address for address in addresses if not re.match(r'/(?!/)', address)], [])
        for style in (FOLDER / 'assets').glob('*.css'):
            text = style.read_text(encoding='utf-8')
            self.assertNotRegex(text, r'@import|url\([\'"]?(?:https?:)?//')


if __name__ == '__main__':
    unittest.main()
