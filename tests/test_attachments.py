"""Photos and other files of a part."""

import io

from helpers import AppTestCase

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 20
HTML = b'<html><script>alert(1)</script></html>'


class AttachmentTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('U1')

    def upload(self, *files, status=None):
        data = {'files': [(io.BytesIO(content), name) for name, content in files]}
        return self.call('POST', 'part/attachments', status, files=data, id='U1')

    def test_photos_and_files_belong_to_a_part(self):
        self.upload(('bag.png', PNG), ('note.html', HTML))
        files = self.get('part', id='U1')['files']
        self.assertEqual(
            [(row['filename'], row['is_photo']) for row in files], [('bag.png', True), ('note.html', False)]
        )
        photo = self.client.get(f'/api/part/attachments/{files[0]["id"]}?id=U1')
        self.assertEqual(photo.mimetype, 'image/png')
        # Anything else is only downloaded, so that it cannot run in the app.
        other = self.client.get(f'/api/part/attachments/{files[1]["id"]}?id=U1')
        self.assertEqual(other.mimetype, 'application/octet-stream')
        self.assertIn('attachment', other.headers['Content-Disposition'])
        self.delete(f'part/attachments/{files[1]["id"]}', id='U1')
        self.assertEqual(len(self.get('part/attachments', id='U1')['files']), 1)
        self.delete(f'part/attachments/{files[1]["id"]}', status=404, id='U1')

    def test_files_go_with_a_deleted_part_and_come_back(self):
        self.upload(('bag.png', PNG))
        deleted = self.delete('part', id='U1')['deleted']
        self.assertEqual(self.rows('SELECT COUNT(*) AS n FROM part_files'), [{'n': 0}])
        self.post('deleted/restore', {'ids': deleted})
        self.assertEqual(len(self.get('part', id='U1')['files']), 1)

    def test_empty_or_missing_files_are_refused(self):
        self.assertIn('empty file', self.upload(('a.txt', b''), status=400)['error'])
        self.assertIn('at least one', self.call('POST', 'part/attachments', 400, files={}, id='U1')['error'])
        self.get('part/attachments/1', 404, id='NOPE')

    def test_a_file_of_parts_cannot_make_a_page_look_like_a_photo(self):
        import json

        self.upload(('bag.png', PNG))
        content = self.client.post(
            '/api/exchange/export', json={'files': True}, headers={'X-Inventory': '1'}
        ).get_data()
        data = json.loads(content)
        row = data['parts'][0]['part_files'][0]
        row['content'] = {'base64': __import__('base64').b64encode(HTML).decode()}
        row['photo_type'] = 'text/html'
        self.delete('part', id='U1')
        files = {'file': (io.BytesIO(json.dumps(data).encode()), 'parts.json'), 'choices': '{}'}
        self.call('POST', 'exchange/import', None, files=files)
        [found] = self.get('part', id='U1')['files']
        self.assertFalse(found['is_photo'])
        response = self.client.get(f'/api/part/attachments/{found["id"]}?id=U1')
        self.assertEqual(response.mimetype, 'application/octet-stream')
