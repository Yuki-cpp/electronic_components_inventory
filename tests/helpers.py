"""What the tests share: an app with its own empty database and Downloads folder, and a signed-in client."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from time import time

from werkzeug.security import generate_password_hash

from component_inventory import auth
from component_inventory.app import HEADER, create_app

PASSWORD = 'correct horse battery'
# Making one takes a while on purpose, so all tests share it.
PASSWORD_HASH = generate_password_hash(PASSWORD, 'scrypt')
RESISTOR = {
    'component_type': 'Resistors',
    'resistance_ohm': '10k',
    'tolerance_percent': '1',
    'power_w': '0.1',
    'size_code': '0603',
}
CAPACITOR = {
    'component_type': 'Capacitors',
    'capacitance': '100',
    'capacitance_unit': 'nF',
    'capacitor_type': 'X7R',
    'tolerance_percent': '10',
    'voltage_v': '50',
    'size_code': '0402',
}


class AppTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.downloads = self.folder / 'downloads'
        self.downloads.mkdir()
        self.database = self.folder / 'inventory.sqlite3'
        self.restart()

    def restart(self):
        """Start the app, or start it again with the same database."""
        self.app = create_app({'TESTING': True, 'DATABASE': str(self.database), 'DOWNLOADS': str(self.downloads)})
        self.client = self.signed_in_client()

    def signed_in_client(self):
        client = self.app.test_client()
        with self.app.app_context():
            db = auth.get_db()
            now = time()
            db.execute("INSERT OR IGNORE INTO settings VALUES ('password_hash', ?)", (PASSWORD_HASH,))
            db.execute(
                'INSERT OR REPLACE INTO sessions (token_hash, renewed_at, expires_at) VALUES (?, ?, ?)',
                (auth.hash_token('test'), now, now + 3600),
            )
            db.commit()
            client.set_cookie(auth.cookie_name(), 'test', domain='localhost')
        return client

    def call(self, method, path, status=None, data=None, files=None, client=None, **query):
        """Send a request like the interface does, and return the JSON of the reply."""
        options = {'data': files} if files is not None else {'json': data} if data is not None else {}
        response = (client or self.client).open(
            f'/api/{path}', method=method, query_string=query, headers={HEADER: '1'}, **options
        )
        expected = status if isinstance(status, set) else {status} if status else {200, 201}
        self.assertIn(response.status_code, expected, response.get_data(as_text=True)[:500])
        return response.get_json()

    def get(self, path, status=None, **query):
        return self.call('GET', path, status, **query)

    def post(self, path, data=None, status=None, **query):
        return self.call('POST', path, status, data or {}, **query)

    def delete(self, path, status=None, **query):
        return self.call('DELETE', path, status, **query)

    def refused(self, method, path, data=None, status=400, **query):
        """Send a request that must fail, and return the message."""
        return self.call(method, path, status, data, **query)['error']

    def add_part(self, part_id, status=None, **fields):
        data = {'id': part_id, 'component_type': 'Others', 'description': f'Part {part_id}', 'quantity': 4, **fields}
        return self.post('parts', data, status)

    def part(self, part_id):
        return self.get('part', id=part_id)['part']

    def listed(self, **query):
        """Return the IDs of the parts in the list."""
        return [part['id'] for part in self.get('parts', **query)['parts']]

    def overview(self):
        return self.get('overview')

    def rows(self, query, *values):
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, values)]
