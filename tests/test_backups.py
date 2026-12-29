"""Saving the whole inventory, restoring it, and the copies made before an upgrade."""

import io
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from helpers import PASSWORD, AppTestCase

from component_inventory import __main__ as program
from component_inventory import backups, database
from component_inventory.app import HEADER, create_app
from component_inventory.background import Job
from component_inventory.paths import DATABASE_NAME

VERSION_1 = Path(__file__).parent / 'version_1.sql'


class BackupTestCase(AppTestCase):
    def save(self):
        with self.client.post('/api/settings/backups/save', headers={HEADER: '1'}, json={}) as response:
            self.assertEqual(response.status_code, 200)
            self.assertRegex(response.headers['Content-Disposition'], r'component-inventory-\d{4}-\d\d-\d\d\.sqlite3')
            content = response.get_data()
        self.assert_nothing_left_over()
        return content

    def upload(self, content, status=200):
        response = self.client.post('/api/settings/backups/upload', headers={HEADER: '1'}, data=content)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.get_json()

    def kept(self, reason=None):
        found = self.get('settings/backups')['backups']
        return [backup['name'] for backup in found if reason in (None, backup['reason'])]

    def change(self, statement, *values, path=None):
        with closing(sqlite3.connect(path or self.database)) as db:
            db.execute(statement, values)
            db.commit()

    def settings(self, path=None):
        with closing(sqlite3.connect(path or self.database)) as db:
            return dict(db.execute('SELECT name, value FROM settings'))

    def written(self, content):
        path = self.folder / 'saved.sqlite3'
        path.write_bytes(content)
        return path

    def assert_nothing_left_over(self):
        folder = self.folder / 'backups'
        self.assertEqual([path.name for path in folder.iterdir() if not backups.NAME.fullmatch(path.name)], [])


class SaveAndRestoreTests(BackupTestCase):
    def test_everything_comes_back(self):
        self.add_part('A', quantity=7, location='Drawer 1')
        files = {'files': [(io.BytesIO(b'%PDF-1.4 made up'), 'a.pdf')]}
        self.call('POST', 'part/files', files=files, id='A')
        self.post('refill/items', {'component_id': 'A'})
        tables = ('components', 'component_datasheet', 'refill_items', 'stock_changes', 'choices')
        before = {table: self.rows(f'SELECT * FROM {table}') for table in tables}
        saved = self.save()
        self.delete('part', id='A')
        self.add_part('B')
        self.assertIn('with 1 part was restored', self.upload(saved)['message'])
        self.assertEqual({table: self.rows(f'SELECT * FROM {table}') for table in tables}, before)
        self.assertEqual(self.listed(), ['A'])
        # What was there before the restore is one click away.
        (name,) = self.kept('before-restore')
        self.post('settings/backups/restore', {'name': name})
        self.assertEqual(self.listed(), ['B'])
        self.assertEqual(len(self.kept('before-restore')), 2)
        self.assertIn(name, self.kept())
        self.assert_nothing_left_over()

    def test_a_saved_backup_lets_nobody_sign_in(self):
        self.change("INSERT INTO settings VALUES ('digikey_refresh_token', 'made-up-token')")
        self.change("INSERT INTO settings VALUES ('digikey_client_id', 'made-up-client')")
        password_hash = self.settings()['password_hash']
        content = self.save()
        for secret in (password_hash, 'made-up-token', self.rows('SELECT token_hash FROM sessions')[0]['token_hash']):
            self.assertNotIn(secret.encode(), content)
        self.assertEqual(self.settings(self.written(content))['digikey_client_id'], 'made-up-client')

    def test_password_sessions_and_network_access_stay(self):
        self.change("INSERT INTO settings VALUES ('digikey_client_id', 'one')")
        self.change("INSERT INTO settings VALUES ('digikey_refresh_token', 'current')")
        path = self.written(self.save())
        for name, value in (('password_hash', 'other'), ('instance_id', 'other'), ('network_access', 'yes')):
            self.change('INSERT OR REPLACE INTO settings VALUES (?, ?)', name, value, path=path)
        self.change("INSERT INTO settings VALUES ('digikey_refresh_token', 'stale')", path=path)
        self.change("INSERT INTO settings VALUES ('find_url', 'http://127.0.0.1/find')", path=path)
        self.change("INSERT INTO sessions VALUES ('stranger', 0, 9e9)", path=path)
        before = self.settings()
        self.upload(path.read_bytes())
        self.assertEqual(self.settings(), {**before, 'find_url': 'http://127.0.0.1/find'})
        self.assertEqual(self.get('session')['state'], 'signed-in')
        self.assertEqual(len(self.rows('SELECT * FROM sessions')), 1)
        self.post('session', {'password': PASSWORD})
        # The sign-in for lists only works with the key it was made with.
        self.change("UPDATE settings SET value = 'two' WHERE name = 'digikey_client_id'", path=path)
        self.upload(path.read_bytes())
        self.assertNotIn('digikey_refresh_token', self.settings())

    def test_the_choice_to_have_no_password_belongs_to_the_inventory_and_not_to_its_backup(self):
        with_password = self.save()
        self.post('session/password/off', {'current': PASSWORD})
        without = self.save()
        self.assertNotIn('no_password', self.settings(self.written(without)))
        self.upload(with_password)
        self.assertEqual(self.settings()['no_password'], 'yes')
        self.assertEqual(self.get('session')['has_password'], False)
        self.post('session/setup', {'password': PASSWORD})
        path = self.written(without)
        self.change("INSERT INTO settings VALUES ('no_password', 'yes')", path=path)
        self.upload(path.read_bytes())
        self.assertNotIn('no_password', self.settings())
        self.assertEqual(self.get('session')['has_password'], True)

    def test_backup_of_an_older_version_is_upgraded(self):
        path = self.folder / 'old.sqlite3'
        with closing(sqlite3.connect(path)) as db:
            db.executescript(VERSION_1.read_text(encoding='utf-8'))
        self.assertIn('3 parts', self.upload(path.read_bytes())['message'])
        self.assertEqual(self.part('MCU')['cad'], {'footprint': 'f.kicad_mod'})
        self.restart()
        self.assertEqual(self.kept('before-upgrade'), [])

    def test_files_that_cannot_be_restored_change_nothing(self):
        self.add_part('A')
        good = self.save()
        path = self.written(good)
        self.change('PRAGMA user_version = 99', path=path)
        other = self.folder / 'other.sqlite3'
        self.change('CREATE TABLE note (text)', path=other)
        for content, message in (
            (b'', 'not a backup'),
            (b'not a database at all' * 100, 'not a backup'),
            (other.read_bytes(), 'not a backup'),
            (good[: len(good) // 2], 'damaged'),
            (path.read_bytes(), 'newer version'),
        ):
            with self.subTest(message=message, size=len(content)):
                self.assertIn(message, self.upload(content, 400)['error'])
                self.assertEqual(self.listed(), ['A'])
        self.assertEqual(self.kept(), [])
        self.assert_nothing_left_over()

    def test_without_a_copy_of_the_current_inventory_nothing_is_replaced(self):
        saved = self.save()
        self.add_part('A')
        with patch.object(backups, 'keep_copy', side_effect=backups.BackupError('The disk is full.')):
            self.assertEqual(self.upload(saved, 400)['error'], 'The disk is full.')
        self.assertEqual(self.listed(), ['A'])

    def test_a_full_disk_is_explained(self):
        with patch('component_inventory.api.backups.shutil.copyfileobj', side_effect=OSError('No space left')):
            self.assertIn('No space left', self.upload(b'x' * 100, 400)['error'])

    def test_only_backups_in_the_list_can_be_restored(self):
        for name in ('', f'../{self.database.name}', 'before-restore-2026-01-01-000000.sqlite3'):
            self.assertIn('no longer there', self.refused('POST', 'settings/backups/restore', {'name': name}))

    def test_a_backup_can_be_larger_than_other_requests(self):
        self.app.config['MAX_CONTENT_LENGTH'] = 1000
        self.assertEqual(len(self.save()) > 1000, True)
        self.upload(self.save())
        with patch('component_inventory.api.backups.MAX_BACKUP', 1000):
            self.assertIn('must be smaller', self.upload(self.save(), 413)['error'])

    def test_background_work_for_the_old_parts_is_given_up(self):
        job = Job(lambda component_id, option: None, 'failed')
        job.queue = [('A', ''), ('B', ''), ('C', '')]
        job.total, job.running = 5, True
        job.cancel()
        self.assertEqual((job.queue, job.total), ([('A', '')], 3))
        job.run(self.app)
        self.assertEqual((job.saved, job.running), (['A'], False))
        job.cancel()
        self.assertEqual(job.total, 3)


class AutomaticBackupTests(BackupTestCase):
    def test_a_copy_is_made_before_each_upgrade_and_only_then(self):
        self.assertEqual(self.kept(), [])
        self.add_part('A')
        self.restart()
        self.assertEqual(self.kept(), [])
        with patch.object(database, '__version__', '99.0.0'):
            self.restart()
            self.restart()
        (name,) = self.kept('before-upgrade')
        copy = self.folder / 'backups' / name
        self.assertNotEqual(self.settings(copy)['app_version'], '99.0.0')
        self.assert_nothing_left_over()

    def test_an_inventory_from_before_backups_is_copied_as_it_was(self):
        self.database = self.folder / 'version_1.sqlite3'
        with closing(sqlite3.connect(self.database)) as db:
            db.executescript(VERSION_1.read_text(encoding='utf-8'))
        before = self.rows('SELECT * FROM components')
        self.restart()
        (name,) = self.kept('before-upgrade')
        self.database, new = self.folder / 'backups' / name, self.database
        self.assertEqual(self.rows('SELECT * FROM components'), before)
        self.database = new
        self.delete('part', id='MCU')
        self.post('settings/backups/restore', {'name': name})
        self.assertIn('MCU', self.listed())

    def test_a_change_of_the_tables_counts_as_an_upgrade_without_a_new_version(self):
        self.change('ALTER TABLE components DROP COLUMN minimum_quantity')
        self.restart()
        self.assertEqual(len(self.kept('before-upgrade')), 1)

    def test_only_the_newest_are_kept_for_each_reason(self):
        with self.app.app_context():
            for day in range(1, 6):
                with patch.object(backups, 'datetime', wraps=datetime) as clock:
                    clock.now.return_value = datetime(2026, 1, day)
                    backups.keep_copy(backups.BEFORE_UPGRADE)
            backups.keep_copy(backups.BEFORE_RESTORE)
        expected = [f'before-upgrade-2026-01-0{day}-000000.sqlite3' for day in (5, 4, 3)]
        self.assertEqual(self.kept('before-upgrade'), expected)
        self.assertEqual(len(self.kept('before-restore')), 1)

    def test_no_upgrade_without_a_copy(self):
        path = self.folder / DATABASE_NAME
        with closing(sqlite3.connect(path)) as db:
            db.executescript(VERSION_1.read_text(encoding='utf-8'))
        before = path.read_bytes()
        with (
            patch.object(backups, 'TemporaryDirectory', side_effect=OSError('No space left')),
            self.assertRaises(SystemExit) as caught,
        ):
            program.open_inventory(self.folder)
        self.assertIn('No space left', str(caught.exception))
        self.assertEqual(path.read_bytes(), before)

    def test_an_inventory_of_a_newer_version_is_left_alone(self):
        path = self.folder / DATABASE_NAME
        create_app({'DATABASE': str(path)})
        self.change(f'PRAGMA user_version = {database.DATABASE_FORMAT + 1}', path=path)
        before = path.read_bytes()
        with self.assertRaises(SystemExit) as caught:
            program.open_inventory(self.folder)
        self.assertIn('newer version', str(caught.exception))
        self.assertEqual(path.read_bytes(), before)
