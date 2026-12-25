"""The Find button, which asks an address chosen by the user."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from helpers import AppTestCase

from component_inventory import web

ADDRESS = 'http://192.168.1.5/find?key=secret'


class FindTests(AppTestCase):
    def answer(self, error=None):
        """Stand in for the device. Return the requests it got."""
        requests = []

        def urlopen(request, timeout):
            requests.append(request)
            if error:
                raise error
            return io.BytesIO(b'ok')

        patcher = patch.object(web, 'urlopen', urlopen)
        patcher.start()
        self.addCleanup(patcher.stop)
        return requests

    def save(self, url, status=None):
        return self.call('PUT', 'settings/find', status, {'url': url})

    def test_button_sends_the_part_and_its_place(self):
        requests = self.answer()
        self.add_part('A/1', location='Drawer A15')
        self.assertFalse(self.overview()['can_find'])
        self.save(ADDRESS)
        overview = self.overview()
        self.assertTrue(overview['can_find'])
        # The address can hold a secret, so only Settings shows it.
        self.assertNotIn('secret', json.dumps(overview))
        self.assertEqual(self.get('settings')['find']['url'], ADDRESS)
        self.assertEqual(requests, [])
        self.assertEqual(self.post('find', {'id': 'A/1'})['message'], 'Asked to show Drawer A15.')
        self.post('find', {'location': 'Shelf 2'})
        self.assertEqual([(request.full_url, request.get_method()) for request in requests], [(ADDRESS, 'POST')] * 2)
        sent = {'part': 'A/1', 'description': 'Part A/1', 'location': 'Drawer A15', 'quantity': 4}
        self.assertEqual([json.loads(request.data) for request in requests], [sent, {'location': 'Shelf 2'}])
        self.save('')
        self.assertFalse(self.overview()['can_find'])

    def test_nothing_is_sent_without_an_address_or_a_place(self):
        requests = self.answer()
        self.add_part('A', location='Box')
        self.add_part('NOWHERE')
        self.assertIn('in Settings first', self.refused('POST', 'find', {'id': 'A'}))
        for wrong in ('drawers', 'file:///etc/passwd', 'ftp://host/x', 'http://', 'http://[x'):
            with self.subTest(url=wrong):
                self.assertIn('starts with http', self.save(wrong, 400)['error'])
        self.save(ADDRESS)
        self.assertIn('no storage location', self.refused('POST', 'find', {'id': 'NOWHERE'}))
        self.refused('POST', 'find', {'id': 'GONE'}, 404)
        self.refused('POST', 'find', {})
        self.assertEqual(requests, [])

    def test_problems_are_explained_without_the_address(self):
        self.add_part('A', location='Box')
        self.save(ADDRESS)
        for error, message in (
            (HTTPError(ADDRESS, 404, 'x', {}, io.BytesIO()), 'answered with error 404'),
            (URLError('down'), 'could not be reached'),
            (TimeoutError(), 'could not be reached'),
        ):
            with self.subTest(message=message):
                self.answer(error)
                text = self.refused('POST', 'find', {'id': 'A'}, 502)
                self.assertIn(message, text)
                self.assertNotIn('secret', text)


if __name__ == '__main__':
    unittest.main()
