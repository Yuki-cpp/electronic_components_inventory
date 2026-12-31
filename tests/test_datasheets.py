"""Datasheets, order numbers and looking up parts at DigiKey."""

import io
import json
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from helpers import AppTestCase

from component_inventory import web

PDF = b'%PDF-1.7 test'
SECRET = 'very-secret'


class FakeInternet:
    """Stands in for urlopen: answers by URL prefix and records the requests."""

    def __init__(self, **replies):
        self.replies = {'token': {'access_token': 'T', 'expires_in': 600}, **replies}
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        url = request.full_url
        key = (
            'token'
            if url.endswith('/token')
            else 'order'
            if '/orderstatus/' in url
            else 'product'
            if 'api.digikey.com' in url
            else 'pdf'
        )
        reply = self.replies[key]
        if isinstance(reply, int):
            raise HTTPError(url, reply, 'error', {}, None)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply if isinstance(reply, bytes) else json.dumps(reply).encode())


class DatasheetTests(AppTestCase):
    def add_part(self, part_id='P/1', **fields):
        return super().add_part(part_id, **{'quantity': 1, 'description': 'Part', **fields})

    def online(self, **replies):
        internet = FakeInternet(**replies)
        patcher = patch.object(web, 'urlopen', internet)
        patcher.start()
        self.addCleanup(patcher.stop)
        return internet

    def connect(self, status=None, client_secret=SECRET):
        return self.call('PUT', 'settings/digikey', status, {'client_id': 'ID', 'client_secret': client_secret})

    def fetch(self, status=None):
        return self.post('part/datasheet', status=status, id='P/1')

    def test_link_is_found_on_digikey_and_the_pdf_saved(self):
        internet = self.online(product={'Product': {'DatasheetUrl': '//example.com/a.pdf'}}, pdf=PDF)
        self.assertIn('Connected to DigiKey', self.connect()['message'])
        self.assertNotIn(SECRET, json.dumps(self.get('settings')))
        self.add_part()
        files = self.fetch()['files']
        self.assertEqual((files['datasheet_url'], files['has_datasheet']), ('https://example.com/a.pdf', True))
        self.assertIn('/search/P%2F1/productdetails', internet.requests[-2].full_url)
        self.assertEqual(internet.requests[-2].get_header('Authorization'), 'Bearer T')
        self.assertIsNone(internet.requests[-1].get_header('Authorization'))
        saved = self.client.get('/api/part/datasheet?id=P/1')
        self.assertEqual((saved.data, saved.mimetype), (PDF, 'application/pdf'))
        self.assertFalse(self.delete('part/datasheet', id='P/1')['files']['has_datasheet'])
        self.get('part/datasheet', 404, id='P/1')

    def test_known_link_needs_no_digikey_connection(self):
        internet = self.online(pdf=PDF)
        self.add_part(datasheet_url='https://example.com/b.pdf')
        self.fetch()
        self.assertEqual(len(internet.requests), 1)

    def test_link_is_kept_when_the_pdf_cannot_be_downloaded(self):
        for reply in (403, URLError('down'), TimeoutError(), b'<html>'):
            with self.subTest(reply=reply):
                self.online(product={'Product': {'DatasheetUrl': 'https://example.com/a.pdf'}}, pdf=reply)
                self.connect()
                self.add_part()
                reply = self.fetch(400)
                self.assertEqual(reply['files']['datasheet_url'], 'https://example.com/a.pdf')
                self.assertIn('upload it to the part', reply['error'])
                self.delete('part', id='P/1')

    def import_order(self, count=1, options=None, **changes):
        items = [
            {
                'line_number': number,
                'supplier': 'digikey',
                'supplier_part_number': f'DK-{number}',
                'ordered_quantity': 5,
                'available_quantity': 5,
                'backordered_quantity': 0,
                'manufacturer': 'Maker',
                'manufacturer_part_number': f'P-{number}',
                'description': 'IC FROM PDF',
            }
            for number in range(count)
        ]
        with patch('component_inventory.api.orders.parse_sales_order_pdf', return_value=items):
            token = self.call('POST', 'orders/pdf', files={'pdf': (io.BytesIO(PDF), 'order.pdf')})['token']
        review = self.get('orders/review', token=token)
        lines = [
            {**row['form'], 'component_type': 'Others', 'quantity': 5, 'action': 'new', **changes}
            for row in review['rows']
        ]
        self.post('orders/commit', {'token': token, 'lines': lines, 'download_datasheets': True, **(options or {})})
        return review

    def wait_for_downloads(self):
        for _attempt in range(200):
            job = self.overview()['datasheet_job']
            if not job['running']:
                return job
            time.sleep(0.02)
        self.fail('The downloads did not finish.')

    def test_import_can_fetch_kicad_files(self):
        self.online(pdf=PDF)
        with patch('component_inventory.api.orders.start_fetching_missing') as start:
            self.import_order(count=2, options={'fetch_cad_files': True})
        start.assert_called_once_with(['P-0', 'P-1'])
        self.wait_for_downloads()

    def test_import_takes_details_from_digikey_and_downloads_datasheets(self):
        internet = self.online(
            pdf=PDF,
            product={
                'Product': {
                    'Description': {'ProductDescription': 'IC FROM API'},
                    'DatasheetUrl': 'https://example.com/a.pdf',
                    'Category': {'Name': 'Integrated Circuits (ICs)', 'ChildCategories': []},
                }
            },
        )
        self.connect()
        review = self.import_order(count=3)
        self.assertEqual(review['rows'][0]['line']['attribute_source'], 'Details from DigiKey')
        self.assertFalse(self.overview()['datasheet_job']['seen'])
        job = self.wait_for_downloads()
        self.assertEqual((job['saved'], job['failed']), (['P-0', 'P-1', 'P-2'], []))
        self.post('datasheets/seen')
        self.assertTrue(self.overview()['datasheet_job']['seen'])
        self.assertEqual({part['description'] for part in self.get('parts')['parts']}, {'IC FROM API'})
        self.assertEqual(self.client.get('/api/part/datasheet?id=P-2').data, PDF)
        # All three share one datasheet, so it is downloaded once.
        self.assertEqual([request.full_url for request in internet.requests].count('https://example.com/a.pdf'), 1)

    def test_failed_downloads_and_lookups_do_not_stop_the_import(self):
        self.online(product=500)
        self.connect()
        self.assertIn('error 500', self.import_order(count=2)['lookup_error'])
        job = self.wait_for_downloads()
        self.assertEqual([failure['id'] for failure in job['failed']], ['P-0', 'P-1'])
        self.assertEqual(len(self.listed()), 2)

    def test_restocked_part_gets_its_own_datasheet(self):
        internet = self.online(pdf=PDF, product={'Product': {'DatasheetUrl': 'https://example.com/a.pdf'}})
        self.connect()
        self.add_part(datasheet_url='https://example.com/own.pdf')
        self.import_order(action='update', target_id='P/1')
        self.assertEqual(self.wait_for_downloads()['saved'], ['P/1'])
        self.assertEqual(internet.requests[-1].full_url, 'https://example.com/own.pdf')

    def test_without_a_connection_the_pdf_is_used_and_nothing_is_downloaded(self):
        internet = self.online()
        review = self.import_order()
        self.assertEqual((review['supplier']['is_ready'], review['lookup_error']), (False, ''))
        self.assertEqual((internet.requests, self.wait_for_downloads()['total']), ([], 0))

    def by_number(self, number, status=None):
        """Ask for an order by its number, and for its review if that is accepted."""
        reply = self.post('orders/number', {'order_number': number}, {200, 400})
        return self.get('orders/review', status, token=reply['token']) if 'token' in reply else reply

    def test_order_is_imported_by_its_number(self):
        line = {
            'DigiKeyProductNumber': '541-ND',
            'ManufacturerProductNumber': 'CRCW',
            'QuantityOrdered': 500,
            'QuantityBackOrder': 0,
            'Description': 'RES SMD 60.4 OHM 1% 1/8W 0603',
        }
        internet = self.online(
            product=404,
            order={
                'ShippingAddress': {'LastName': 'Private'},
                'LineItems': [line, {'Description': 'Shipping'}],
            },
        )
        self.connect()
        token = self.post('orders/number', {'order_number': ' 123 456 789 '})['token']
        # Only opening the review asks DigiKey, and only once however often it is opened.
        self.assertEqual([request.full_url for request in internet.requests if 'orderstatus' in request.full_url], [])
        review = self.get('orders/review', token=token)
        self.assertEqual(self.get('orders/review', token=token), review)
        (row,) = review['rows']
        self.assertEqual((row['line']['line_number'], row['form']['quantity']), (1, '500'))
        self.assertEqual(row['line']['attribute_source'], 'Details from the order only')
        self.assertEqual(row['form']['resistance_ohm'], '60.4')
        self.assertNotIn('Private', json.dumps(review))
        urls = [request.full_url for request in internet.requests]
        self.assertEqual(urls.count('https://api.digikey.com/orderstatus/v4/salesorder/123456789'), 1)

    def test_order_number_problems_are_explained(self):
        self.assertIn('Connect to DigiKey', self.by_number('1')['error'])
        internet = self.online()
        self.connect()
        for number, reply, message in (
            ('12a', None, 'only digits'),
            ('', None, 'only digits'),
            ('123', 404, 'found no parts for order 123'),
            ('123', 403, 'Order Status'),
            ('123', {'LineItems': [None]}, 'unexpected reply'),
            ('123', URLError('x'), 'Could not reach DigiKey'),
        ):
            with self.subTest(number=number, reply=reply):
                internet.replies['order'] = reply
                self.assertIn(message, self.by_number(number, 400)['error'])

    def test_part_is_added_from_its_part_number(self):
        self.online(
            pdf=PDF,
            product={
                'ExactMatches': [
                    {
                        'ManufacturerProductNumber': 'BAT54S,215',
                        'Manufacturer': {'Name': 'Nexperia'},
                        'Description': {'ProductDescription': 'DIODE ARRAY'},
                        'DatasheetUrl': 'https://example.com/a.pdf',
                    }
                ]
            },
        )
        self.connect()
        form = self.get('lookup', part_number='bat54s,215')['form']
        self.assertEqual((form['id'], form['description']), ('BAT54S,215', 'DIODE ARRAY'))
        self.assertEqual(form['datasheet_url'], 'https://example.com/a.pdf')
        fields = {field['name']: field['value'] for field in form['custom_fields']}
        self.assertEqual(fields['Manufacturer'], 'Nexperia')
        self.assertNotIn('DigiKey Part Number', fields)
        self.post('parts', {**form, 'component_type': 'Others', 'quantity': 1, 'download_datasheet': True})
        self.assertEqual(self.wait_for_downloads()['saved'], ['BAT54S,215'])
        again = self.get('lookup', part_number='BAT54S,215')
        self.assertEqual((again['existing']['id'], again['form']), ('BAT54S,215', None))

    def test_part_number_problems_are_explained(self):
        self.assertIn('Connect to DigiKey', self.refused('GET', 'lookup', part_number='X1'))
        self.assertIn('Enter a part number', self.refused('GET', 'lookup', part_number=' '))
        self.online(product=404)
        self.connect()
        self.assertIn('DigiKey does not know', self.refused('GET', 'lookup', status=404, part_number='X1'))

    def test_missing_datasheets_are_downloaded_from_settings(self):
        self.online(pdf=PDF)
        self.assertIn('no datasheets to download', self.refused('POST', 'datasheets', {}))
        self.add_part(datasheet_url='https://example.com/own.pdf')
        self.add_part('NO-LINK')
        state = self.get('datasheets')
        self.assertEqual((state['missing'], state['with_link']), (2, 1))
        self.post('datasheets')
        self.assertEqual(self.wait_for_downloads()['saved'], ['P/1'])

    def test_missing_connection_or_datasheet_is_explained(self):
        self.add_part()
        self.assertIn('Connect to DigiKey', self.fetch(400)['error'])
        for reply in (404, {}, {'Product': None}, {'Product': {'DatasheetUrl': 'javascript:x'}}):
            self.online(product=reply)
            self.connect()
            self.assertIn('lists no datasheet', self.fetch(400)['error'])
        self.online(product=429)
        self.assertIn('limit', self.fetch(400)['error'])

    def test_rejected_key_is_not_saved_and_blank_secret_keeps_the_old_one(self):
        self.online(token=401)
        self.assertIn('Not saved', self.connect(400)['error'])
        self.assertFalse(self.get('settings')['digikey']['client_id'])
        internet = self.online()
        self.connect()
        self.connect(client_secret='')
        self.assertIn(SECRET.encode(), internet.requests[-1].data)
        self.delete('settings/digikey')
        self.assertFalse(self.get('settings')['digikey']['client_id'])


if __name__ == '__main__':
    unittest.main()
