"""The program around the app: data folder, moving over from an older version, and the launcher."""

import contextlib
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from component_inventory import __main__ as program
from component_inventory import __version__, paths
from component_inventory.app import HEADER


class DataFolderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def make_old_database(self, folder=None):
        path = (folder or self.folder / 'program' / 'instance') / paths.OLD_DATABASE_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE note (text)')
            db.execute("INSERT INTO note VALUES ('mine')")
            db.commit()
        return path

    def read_note(self, path):
        with contextlib.closing(sqlite3.connect(path)) as db:
            return db.execute('SELECT text FROM note').fetchone()[0]

    def test_folder_can_be_chosen_and_is_the_users_own_otherwise(self):
        with patch.dict(os.environ, {'COMPONENT_INVENTORY_DATA': str(self.folder)}):
            self.assertEqual(paths.data_folder(), self.folder)
        with patch.dict(os.environ):
            os.environ.pop('COMPONENT_INVENTORY_DATA', None)
            self.assertEqual(paths.data_folder().name, 'component-inventory')
            self.assertTrue(paths.data_folder().is_relative_to(Path.home()))

    def test_old_inventory_is_copied_once_and_kept(self):
        # Spaces and signs that mean something in an address must not lead elsewhere.
        target = self.folder / 'my data #1?&%20' if os.name != 'nt' else self.folder / 'my data #1&%20'
        old = self.make_old_database(target)
        before = old.read_bytes()
        self.assertTrue(paths.carry_over(old, target))
        new = target / paths.DATABASE_NAME
        self.assertEqual(self.read_note(new), 'mine')
        self.assertCountEqual([path.name for path in target.iterdir()], [old.name, new.name])
        with contextlib.closing(sqlite3.connect(new)) as db:
            db.execute("UPDATE note SET text = 'newer'")
            db.commit()
        self.assertFalse(paths.carry_over(old, target))
        self.assertEqual(self.read_note(new), 'newer')
        self.assertEqual(old.read_bytes(), before)
        self.assertFalse(paths.carry_over(None, self.folder / 'other'))

    def test_sign_in_that_only_one_program_can_use_stays_with_the_old_one(self):
        old = self.make_old_database(self.folder)
        with contextlib.closing(sqlite3.connect(old)) as db:
            db.execute('CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.executemany(
                'INSERT INTO settings VALUES (?, ?)', [('digikey_client_id', 'ID'), ('digikey_refresh_token', 'R')]
            )
            db.commit()
        paths.carry_over(old, self.folder)
        query = 'SELECT name, value FROM settings ORDER BY name'
        with contextlib.closing(sqlite3.connect(self.folder / paths.DATABASE_NAME)) as db:
            self.assertEqual(db.execute(query).fetchall(), [('copied_from', str(old)), ('digikey_client_id', 'ID')])
        with contextlib.closing(sqlite3.connect(old)) as db:
            self.assertEqual(len(db.execute(query).fetchall()), 2)

    def test_damaged_old_inventory_is_explained_and_nothing_is_created(self):
        old = self.folder / paths.OLD_DATABASE_NAME
        old.write_bytes(b'not a database at all' * 100)
        with self.assertRaises(SystemExit) as caught:
            program.copy_older_inventory(self.folder, False)
        self.assertIn('Open and close the older version once', str(caught.exception))
        self.assertFalse((self.folder / paths.DATABASE_NAME).exists())

    def test_old_inventory_is_looked_for_in_the_data_folder_first(self):
        old = self.make_old_database()
        data = self.folder / 'data'
        self.assertIsNone(paths.find_old_database(data))
        with (
            patch.object(sys, 'frozen', True, create=True),
            patch.object(sys, 'executable', str(self.folder / 'program' / 'app.exe')),
        ):
            self.assertEqual(paths.find_old_database(data), old)
            # With --data-dir, only that folder counts.
            self.assertIsNone(paths.find_old_database(data, is_own_folder=False))
            newer = self.make_old_database(data)
            self.assertEqual(paths.find_old_database(data), newer)


class ChangelogTests(unittest.TestCase):
    def test_current_version_is_the_newest_in_the_changelog(self):
        changelog = (Path(__file__).parent.parent / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'^## \[(.+?)\]', changelog, re.MULTILINE)[:2], ['Unreleased', __version__])


class LauncherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / 'data'

    @contextlib.contextmanager
    def running(self, *arguments):
        """Run the program until the end of the with block. Return the address it opened, and what it printed."""
        opened = threading.Event()
        servers, addresses = [], []

        class RememberedServer(program.WebServer):
            def __init__(self, *args):
                super().__init__(*args)
                servers.append(self)

        def open_browser(url):
            addresses.append(url)
            opened.set()
            return True

        with (
            patch.object(program, 'WebServer', RememberedServer),
            # The usual port may be taken by the user's own program.
            patch.object(program, 'LOCAL_PORT', 0),
            patch.object(program.webbrowser, 'open', open_browser),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            thread = threading.Thread(target=program.main, args=(['--data-dir', str(self.folder), *arguments],))
            thread.start()
            try:
                self.assertTrue(opened.wait(20))
                yield addresses[0], output
            finally:
                servers[0].stop()
                thread.join(20)
        self.assertFalse(thread.is_alive())

    def session(self, address):
        with urlopen(f'{address}api/session', timeout=10) as response:
            return json.load(response)

    def test_program_starts_serves_and_opens_the_browser(self):
        with self.running() as (address, output):
            state = self.session(address)
        self.assertEqual((state['version'], state['state'], state['was_copied']), (__version__, 'setup', False))
        self.assertIn(address, output.getvalue())
        self.assertTrue((self.folder / paths.DATABASE_NAME).is_file())

    def run_server(self, *arguments):
        """Run the program as a server until it prints that it is ready. Return what it printed."""
        ready = threading.Event()
        servers = []

        class RememberedServer(program.WebServer):
            def serve(self):
                servers.append(self)
                ready.set()
                super().serve()

        with (
            patch.object(program, 'WebServer', RememberedServer),
            # The tests must not open this computer to the network.
            patch.object(program, 'ALL_ADDRESSES', '127.0.0.1'),
            patch.object(program, 'NETWORK_PORT', 0),
            # Only the main thread of a program may set what a signal does.
            patch.object(program.signal, 'signal') as signal,
            patch.object(program.webbrowser, 'open') as open_browser,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            arguments = ['--data-dir', str(self.folder), '--server', *arguments]
            thread = threading.Thread(target=program.main, args=(arguments,))
            thread.start()
            if '--reset-password' not in arguments:
                self.assertTrue(ready.wait(20))
                self.assertTrue(self.session(f'http://127.0.0.1:{servers[0].port}/')['is_server'])
                self.assertEqual(signal.call_args.args[0], program.signal.SIGTERM)
                servers[0].stop()
            thread.join(20)
        self.assertFalse(thread.is_alive())
        open_browser.assert_not_called()
        return output.getvalue()

    def test_server_prints_the_setup_code_until_there_is_a_password(self):
        find = re.compile(r'setup code is (\S+)')
        code = find.search(self.run_server())[1]
        self.assertRegex(code, r'^\w{4}-\w{4}-\w{4}$')
        self.assertEqual(find.search(self.run_server())[1], code)
        app = program.create_app({'DATABASE': str(self.folder / paths.DATABASE_NAME)})
        with app.app_context():
            program.auth.create_password('a good password')
        self.assertNotIn('code', self.run_server())
        # Only prints a new code, because the server is usually running already.
        self.assertNotEqual(find.search(self.run_server('--reset-password'))[1], code)
        with app.app_context():
            self.assertFalse(program.auth.has_password())
            program.auth.go_without_password()
        output = self.run_server()
        self.assertNotIn('code', output)
        self.assertIn('It has no password', output)

    def test_host_names_come_from_the_options_or_the_environment(self):
        with patch.dict(os.environ, {'COMPONENT_INVENTORY_HOST_NAMES': 'NAS, inventory.example.com,'}):
            self.assertEqual(program.read_names(None), ('nas', 'inventory.example.com'))
            self.assertEqual(program.read_names(['other']), ('other',))
        with patch.dict(os.environ):
            os.environ.pop('COMPONENT_INVENTORY_HOST_NAMES', None)
            self.assertEqual(program.read_names(None), ())

    def test_inventory_of_version_1_is_moved_over_and_the_password_can_be_reset(self):
        self.folder.mkdir()
        old = self.folder / paths.OLD_DATABASE_NAME
        with contextlib.closing(sqlite3.connect(old)) as db:
            db.executescript((Path(__file__).parent / 'version_1.sql').read_text(encoding='utf-8'))
        before = old.read_bytes()
        with self.running() as (address, output):
            self.assertTrue(self.session(address)['was_copied'])
            self.assertIn('stays as it is', output.getvalue())
            self.request(f'{address}api/session/setup', {'password': 'a good password'})
            self.assertEqual(self.session(address)['state'], 'signed-out')
        with self.running() as (address, output):
            self.assertEqual(self.session(address)['state'], 'signed-out')
            self.assertNotIn('copied', output.getvalue())
        with self.running('--reset-password') as (address, output):
            self.assertIn('The password was removed.', output.getvalue())
            self.assertEqual(self.session(address)['state'], 'setup')
        self.assertEqual(old.read_bytes(), before)
        with contextlib.closing(sqlite3.connect(self.folder / paths.DATABASE_NAME)) as db:
            for table, count in (
                ('components', 3),
                ('component_fields', 2),
                ('component_cad', 1),
                ('component_datasheet', 1),
                ('library_items', 1),
                ('refill_items', 2),
                ('deleted_parts', 1),
            ):
                with self.subTest(table=table):
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], count)

    @staticmethod
    def request(url, data):
        headers = {'Content-Type': 'application/json', HEADER: '1'}
        with urlopen(Request(url, data=json.dumps(data).encode(), headers=headers), timeout=10) as response:
            return json.load(response)

    def test_program_uses_the_same_port_each_time_unless_it_is_taken(self):
        app = program.create_app({'DATABASE': str(self.folder / paths.DATABASE_NAME)})
        with socket.create_server(('127.0.0.1', 0)) as taken:
            usual = taken.getsockname()[1]
            with patch.object(program, 'LOCAL_PORT', usual):
                other = program.listen_locally(0, app)
                other.stop()
        self.assertNotIn(other.port, (0, usual))
        with patch.object(program, 'LOCAL_PORT', usual):
            for _ in range(2):
                server = program.listen_locally(0, app)
                server.stop()
                self.assertEqual(server.port, usual)

    def test_port_in_use_is_explained(self):
        with socket.create_server(('127.0.0.1', 0)) as taken:
            port = taken.getsockname()[1]
            result = subprocess.run(
                [
                    sys.executable,
                    '-m',
                    'component_inventory',
                    '--no-browser',
                    '--data-dir',
                    str(self.folder),
                    '--port',
                    str(port),
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--port', result.stderr)

    def test_packaged_program_gives_the_browser_the_original_libraries(self):
        for original in ('/usr/lib', None):
            seen = []
            values = {'LD_LIBRARY_PATH': '/bundled'} | ({'LD_LIBRARY_PATH_ORIG': original} if original else {})
            with (
                self.subTest(original=original),
                patch.dict(os.environ, values),
                patch.object(sys, 'frozen', True, create=True),
                patch.object(
                    program.webbrowser, 'open', lambda url, seen=seen: seen.append(os.environ.get('LD_LIBRARY_PATH'))
                ),
            ):
                program.open_browser('http://127.0.0.1/')
                self.assertEqual(seen, [original])


if __name__ == '__main__':
    unittest.main()
