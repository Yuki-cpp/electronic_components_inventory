"""Photos and other files of a part, such as a picture of its bag or an application note."""

import io

from flask import Blueprint, request, send_file

from ..database import get_db
from ..photos import photo_type
from ..web import is_pdf
from .common import ApiError
from .parts import list_attachments, require_part

bp = Blueprint('attachments', __name__, url_prefix='/api/part/attachments')

MAX_UPLOAD = 50 * 1024 * 1024
MAX_FILES = 100
GONE = 'That file is no longer with the part.'


@bp.get('')
def show_attachments():
    return {'files': list_attachments(require_part()['id'])}


@bp.post('')
def add_attachments():
    request.max_content_length = MAX_UPLOAD
    component_id = require_part()['id']
    uploads = [
        (upload.filename.replace('\\', '/').rsplit('/', 1)[-1], upload.read())
        for upload in request.files.getlist('files')
        if upload.filename
    ]
    if not uploads:
        raise ApiError('Choose at least one file.')
    if not all(content for _name, content in uploads):
        raise ApiError('An empty file cannot be added.')
    db = get_db()
    if len(list_attachments(component_id)) + len(uploads) > MAX_FILES:
        raise ApiError(f'A part can have at most {MAX_FILES} files.')
    db.executemany(
        'INSERT INTO part_files (component_id, filename, photo_type, size, content) VALUES (?, ?, ?, ?, ?)',
        [(component_id, name[:200], photo_type(content), len(content), content) for name, content in uploads],
    )
    db.commit()
    return {'message': f'Added {len(uploads)} file{"" if len(uploads) == 1 else "s"}.'}, 201


@bp.get('/<int:file_id>')
def send_attachment(file_id):
    """Send a file. Only pictures and PDFs open in the browser, because others could run as part of the app."""
    component_id = require_part()['id']
    row = (
        get_db()
        .execute('SELECT * FROM part_files WHERE id = ? AND component_id = ?', (file_id, component_id))
        .fetchone()
    )
    if row is None:
        raise ApiError(GONE, status=404)
    kind = row['photo_type'] or ('application/pdf' if is_pdf(row['content']) else '')
    return send_file(
        io.BytesIO(row['content']),
        mimetype=kind or 'application/octet-stream',
        download_name=row['filename'],
        as_attachment=not kind,
    )


@bp.delete('/<int:file_id>')
def delete_attachment(file_id):
    component_id = require_part()['id']
    db = get_db()
    deleted = db.execute('DELETE FROM part_files WHERE id = ? AND component_id = ?', (file_id, component_id)).rowcount
    db.commit()
    if not deleted:
        raise ApiError(GONE, status=404)
    return {'message': 'The file was deleted.'}
