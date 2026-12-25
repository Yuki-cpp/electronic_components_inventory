"""Merging the KiCad files of the selected parts into one library."""

import io
import json

from flask import Blueprint, request, send_file

from .. import kicad
from ..database import get_db, get_setting, save_settings
from ..parts import find_components
from .common import ApiError, body, text_field
from .parts import NOT_FOUND, describe_part

bp = Blueprint('library', __name__, url_prefix='/api/library')

DEFAULT_NAME = 'MyParts'


@bp.get('')
def show_library():
    parts = find_library_parts()
    return {
        'name': get_setting('library_name') or DEFAULT_NAME,
        'parts': [describe_part(part) for part in parts],
        'can_export': any(can_export(part) for part in parts),
    }


@bp.post('/items')
def add_library_item():
    db = get_db()
    component_id = text_field(body(), 'id')
    if not db.execute('SELECT 1 FROM components WHERE id = ?', (component_id,)).fetchone():
        raise ApiError(NOT_FOUND, status=404)
    db.execute('INSERT OR IGNORE INTO library_items (component_id) VALUES (?)', (component_id,))
    db.commit()
    return count_items()


@bp.delete('/items')
def remove_library_items():
    """Take one part out of the selection, or everything with ?all=1."""
    db = get_db()
    if request.args.get('all') == '1':
        db.execute('DELETE FROM library_items')
    else:
        db.execute('DELETE FROM library_items WHERE component_id = ?', (request.args.get('id', ''),))
    db.commit()
    return count_items()


def count_items():
    return {'count': get_db().execute('SELECT COUNT(*) FROM library_items').fetchone()[0]}


@bp.post('/export')
def export_library():
    entered = text_field(body(), 'name')
    if not entered:
        raise ApiError('Enter a name for the library.')
    # The name becomes a file name and part of every symbol's link to its footprint.
    name = kicad.safe_name(entered)
    save_settings(library_name=name)
    placements = {
        row['component_id']: json.loads(row['placement'])
        for row in get_db().execute('SELECT component_id, placement FROM component_placement')
    }
    parts = [
        {**part, 'files': read_cad_files(part['id']), 'placement': placements.get(part['id'])}
        for part in find_library_parts()
        if can_export(part)
    ]
    if not parts:
        raise ApiError('None of the selected parts has a symbol or footprint yet.')
    try:
        content = kicad.build_library(name, parts)
    except kicad.KicadError as error:
        raise ApiError(str(error)) from None
    return send_file(io.BytesIO(content), mimetype='application/zip', as_attachment=True, download_name=f'{name}.zip')


def find_library_parts():
    return [component for component in find_components({})[0] if component['in_library']]


def can_export(part):
    return 'symbol' in part['cad'] or 'footprint' in part['cad']


def read_cad_files(component_id):
    rows = get_db().execute('SELECT kind, filename, content FROM component_cad WHERE component_id = ?', (component_id,))
    return {row['kind']: (row['filename'], row['content']) for row in rows}
