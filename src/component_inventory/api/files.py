"""The files that belong to a part: KiCad files and datasheets."""

import io
import json
import math

from flask import Blueprint, current_app, request, send_file

from .. import cad_sources, kicad, kicad_preview
from ..cad_search import fetch_cad_files, parts_without_footprint, start_fetching
from ..database import get_db, use_symbol_datasheet
from ..datasheets import (
    download_datasheet,
    find_component_product,
    save_datasheet,
    start_datasheet_downloads,
)
from ..downloads import MAX_CAD_UPLOAD, find_kicad_zips
from ..network import shares_downloads
from ..parts import find_components
from ..suppliers import SUPPLIERS, connect, search_url
from ..web import SupplierError, is_pdf
from .common import ApiError, body, text_field
from .parts import NOT_FOUND, require_part

bp = Blueprint('files', __name__, url_prefix='/api')

NO_SOURCE = 'That part has no files from there.'
# Larger models would take a browser too long, above all on a phone.
MAX_MODEL_PREVIEW = 30 * 1024 * 1024


@bp.post('/part/files')
def add_files():
    """Add uploaded files, or one from the Downloads folder, to a part."""
    component_id = request.args.get('id', '')
    request.max_content_length = MAX_CAD_UPLOAD
    uploads = [
        (upload.filename.replace('\\', '/').rsplit('/', 1)[-1], upload.read())
        for upload in request.files.getlist('files')
        if upload.filename
    ]
    db = get_db()
    if not db.execute('SELECT 1 FROM components WHERE id = ?', (component_id,)).fetchone():
        raise ApiError(NOT_FOUND, status=404)
    try:
        if request.form.get('download'):
            uploads.append(read_download(request.form['download']))
        if not uploads:
            raise kicad.KicadError('Choose at least one file.')
        datasheet = read_uploaded_datasheet(uploads)
        files = read_uploaded_cad(uploads, request.form, request.form.get('symbol_name') or component_id)
        source = ' '.join(request.form.get('source', '').split()) or cad_sources.recognize_source(uploads)
        if len(source) > cad_sources.MAX_NAME:
            raise kicad.KicadError(f'The name of the source can have at most {cad_sources.MAX_NAME} characters.')
        if files:
            cad_sources.save_files(component_id, source, files)
            cad_sources.use_source(component_id, source)
    except kicad.ChoiceNeeded as error:
        raise ApiError(str(error), status=409, choice={'field': error.field, 'options': error.options}) from None
    except kicad.KicadError as error:
        raise ApiError(str(error)) from None

    if 'symbol' in files:
        use_symbol_datasheet(db, component_id, files['symbol'][1])
    if datasheet:
        save_datasheet(db, component_id, datasheet)
    db.commit()
    added = [kicad.KIND_LABELS[kind] for kind in kicad.KINDS if kind in files] + ['Datasheet'] * bool(datasheet)
    place = f' to “{source}”' if files else ''
    return {'message': f'Added{place}: {", ".join(added)}.', **file_state(component_id)}


@bp.post('/part/files/fetch')
def fetch_files():
    """Look for the part's KiCad files on the websites that allow it, and add what they have as sources."""
    component = require_part()
    try:
        sites = fetch_cad_files(component)
    except SupplierError as error:
        raise ApiError(str(error), status=404) from None
    return {'sites': sites, **file_state(component['id'])}


@bp.put('/part/source')
def change_source():
    """Choose whose files the previews and the KiCad library use for a part."""
    component_id = require_part()['id']
    source = text_field(body(), 'source')
    if not cad_sources.use_source(component_id, source):
        raise ApiError(NO_SOURCE, status=404)
    get_db().commit()
    return {'message': f'This part now uses the files from “{source}”.', **file_state(component_id)}


@bp.delete('/part/source')
def remove_source():
    component_id = require_part()['id']
    source = read_source(component_id)
    cad_sources.remove_source(component_id, source)
    get_db().commit()
    return {'message': f'The files from “{source}” were removed.', **file_state(component_id)}


def read_source(component_id):
    """Return the source that the address names, or else the one in use."""
    source = request.args.get('source') or cad_sources.used_source(component_id)
    if source is None:
        raise ApiError(NO_SOURCE, status=404)
    return source


def read_download(name):
    """Read a file the page offered. Names that were not on offer are refused."""
    # Downloads on another device are not in the folder the app can see.
    zips = find_kicad_zips() if shares_downloads() else ()
    path = next((path for path in zips if path.name == name), None)
    try:
        return name, path.read_bytes()
    except (AttributeError, OSError):
        raise kicad.KicadError('That file is no longer in your Downloads folder.') from None


def read_uploaded_datasheet(uploads):
    datasheets = [data for filename, data in uploads if kicad.suffix_of(filename) == '.pdf']
    if len(datasheets) > 1:
        raise kicad.KicadError('Add one PDF at a time.')
    if datasheets and not is_pdf(datasheets[0]):
        raise kicad.KicadError('The datasheet is not a valid PDF.')
    return datasheets[0] if datasheets else None


def read_uploaded_cad(uploads, choices, wanted_symbol):
    """Return {kind: (filename, checked content)} for the KiCad and STEP files, also from inside zips."""
    others = [upload for upload in uploads if kicad.suffix_of(upload[0]) != '.pdf']
    files = {}
    for kind, (filename, data) in kicad.select_files(others, choices).items():
        try:
            files[kind] = (filename, kicad.read_file(kind, data, wanted_symbol))
        except kicad.ChoiceNeeded:
            raise
        except kicad.KicadError as error:
            raise kicad.KicadError(f'{filename}: {error}') from None
    return files


@bp.delete('/part/files')
def remove_cad_file():
    component_id = require_part()['id']
    kind = request.args.get('kind')
    if kind not in kicad.KINDS:
        raise ApiError('Choose which file to remove.')
    source = read_source(component_id)
    cad_sources.remove_file(component_id, source, kind)
    if not cad_sources.read_files(component_id, source):
        cad_sources.remove_source(component_id, source)
    get_db().commit()
    return {'message': f'{kicad.KIND_LABELS[kind]} removed.', **file_state(component_id)}


@bp.get('/part/drawing')
def show_drawing():
    """Return the lines and texts of a part's symbol or footprint, for the interface to draw."""
    kind = request.args.get('kind')
    if kind not in ('symbol', 'footprint'):
        raise ApiError('Choose which file to show.')
    filename, content = require_cad_file(kind)
    try:
        return kicad_preview.draw(kind, content)
    except kicad.KicadError as error:
        raise ApiError(f'{filename}: {error}') from None


@bp.get('/part/model')
def send_model():
    """Return a part's STEP file. The browser turns it into a picture."""
    filename, content = require_cad_file('model')
    if len(content) > MAX_MODEL_PREVIEW:
        raise ApiError(f'{filename}: it is too large for a preview.')
    return send_file(io.BytesIO(content), mimetype='application/octet-stream', download_name='model.step')


@bp.get('/part/placement')
def show_placement():
    """Return where the 3D model is on the footprint, and where the footprint itself has it."""
    filename, model = require_cad_file('model')
    try:
        footprint = kicad.parse(require_cad_file('footprint')[1])
    except ApiError:
        footprint = None
    except kicad.KicadError as error:
        raise ApiError(f'The footprint: {error}') from None
    supplied = kicad.read_placement(footprint, filename, model)
    row = (
        get_db()
        .execute(
            'SELECT placement FROM component_placement WHERE component_id = ? AND source = ?',
            (request.args['id'], read_source(request.args['id'])),
        )
        .fetchone()
    )
    return {'placement': json.loads(row['placement']) if row else supplied, 'supplied': supplied}


@bp.put('/part/placement')
def change_placement():
    require_cad_file('model')
    require_cad_file('footprint')
    placement = read_placement(body())
    db = get_db()
    db.execute(
        'INSERT OR REPLACE INTO component_placement (component_id, source, placement) VALUES (?, ?, ?)',
        (request.args['id'], read_source(request.args['id']), json.dumps(placement)),
    )
    db.commit()
    return {'message': 'The placement of the 3D model was saved.'}


@bp.delete('/part/placement')
def reset_placement():
    component_id = require_part()['id']
    source = request.args.get('source') or cad_sources.used_source(component_id)
    cad_sources.forget_placement(component_id, source)
    get_db().commit()
    return {'message': "The 3D model is back where the supplier's files have it."}


def read_placement(form):
    placement = {}
    for tag, low, high, problem in (
        ('offset', -1000, 1000, 'The position must be between -1000 and 1000 mm.'),
        ('scale', 0.0001, 10_000, 'The scale must be between 0.0001 and 10,000.'),
        ('rotate', -360, 360, 'The rotation must be between -360 and 360 degrees.'),
    ):
        values = form.get(tag)
        is_valid = isinstance(values, list) and len(values) == 3
        # Python counts True as a number.
        if not is_valid or not all(
            type(value) in (int, float) and math.isfinite(value) and low <= value <= high for value in values
        ):
            raise ApiError(problem)
        placement[tag] = [float(value) for value in values]
    return placement


def require_cad_file(kind):
    """Return the name and content of a file from the source that the address names, or from the one in use."""
    component_id = request.args.get('id', '')
    source = request.args.get('source') or cad_sources.used_source(component_id)
    row = (
        get_db()
        .execute(
            'SELECT filename, content FROM component_cad WHERE component_id = ? AND source = ? AND kind = ?',
            (component_id, source, kind),
        )
        .fetchone()
    )
    if row is None:
        raise ApiError(f'That part has no {kicad.KIND_LABELS[kind]} file.', status=404)
    return row['filename'], row['content']


@bp.get('/downloads')
def new_downloads():
    """List the zips with KiCad files that were downloaded after a time in milliseconds."""
    since = request.args.get('since', type=int)
    if since is None:
        raise ApiError('Give a start time.')
    zips = find_kicad_zips(since / 1000) if shares_downloads() else ()
    return {'files': [path.name for path in zips]}


@bp.get('/part/product-page')
def find_product_page():
    """Return the address of the part at a supplier: its own page if the supplier knows it, or a search for it."""
    component = require_part()
    supplier_key = request.args.get('supplier')
    if supplier_key not in SUPPLIERS:
        supplier_key = 'digikey'
    try:
        product = find_component_product(component, connect(supplier_key))
    except SupplierError:
        product = None
    return {'url': product['url'] if product and product['url'] else search_url(supplier_key, component['id'])}


@bp.get('/part/datasheet')
def open_datasheet():
    component = require_part()
    row = (
        get_db()
        .execute('SELECT content FROM component_datasheet WHERE component_id = ?', (component['id'],))
        .fetchone()
    )
    if row is None:
        raise ApiError('That part has no saved datasheet.', status=404)
    return send_file(
        io.BytesIO(row['content']), mimetype='application/pdf', download_name=f'{kicad.safe_name(component["id"])}.pdf'
    )


@bp.post('/part/datasheet')
def fetch_datasheet():
    """Download the part's datasheet from its link, or from what a supplier links to."""
    component = require_part()
    try:
        download_datasheet(component, text_field(body(), 'supplier'))
    except SupplierError as error:
        raise ApiError(str(error), **file_state(component['id'])) from None
    return {'message': 'Datasheet saved.', **file_state(component['id'])}


@bp.delete('/part/datasheet')
def remove_datasheet():
    component_id = require_part()['id']
    db = get_db()
    db.execute('DELETE FROM component_datasheet WHERE component_id = ?', (component_id,))
    db.commit()
    return {'message': 'Saved datasheet removed.', **file_state(component_id)}


@bp.get('/datasheets')
def datasheet_status():
    """Tell how many parts have no datasheet yet."""
    missing = [part for part in find_components({})[0] if not part['has_datasheet']]
    return {
        'missing': len(missing),
        'with_link': sum(1 for part in missing if part['datasheet_url']),
    }


@bp.post('/datasheets')
def download_missing_datasheets():
    components, _errors = find_components({})
    count = start_datasheet_downloads([component['id'] for component in components], text_field(body(), 'supplier'))
    if not count:
        raise ApiError('There are no datasheets to download.')
    return {'message': f'Downloading {count} datasheet{"" if count == 1 else "s"}.'}


@bp.post('/datasheets/seen')
def mark_datasheets_seen():
    """The user has read how the downloads ended, so no page has to show it again."""
    current_app.extensions['datasheet_job'].mark_seen()
    return {}


@bp.get('/cad-files')
def missing_cad_files():
    return {'missing': len(parts_without_footprint())}


@bp.post('/cad-files')
def fetch_many_files():
    """Fetch KiCad files in the background, for the given parts or for all that lack a footprint."""
    ids = body().get('ids')
    if ids is None:
        ids = parts_without_footprint()
    elif not (isinstance(ids, list) and all(isinstance(component_id, str) for component_id in ids)):
        raise ApiError('Choose parts from the list.')
    count = start_fetching(ids)
    if not count:
        raise ApiError('There are no KiCad files to fetch.')
    return {'message': f'Looking for the KiCad files of {count} part{"" if count == 1 else "s"}.'}


@bp.post('/cad-files/seen')
def mark_cad_files_seen():
    current_app.extensions['cad_job'].mark_seen()
    return {}


def file_state(component_id):
    """Describe a part's files for the side panel, after they changed."""
    db = get_db()
    row = db.execute('SELECT datasheet_url FROM components WHERE id = ?', (component_id,)).fetchone()
    saved = db.execute('SELECT 1 FROM component_datasheet WHERE component_id = ?', (component_id,)).fetchone()
    sources = cad_sources.list_sources([component_id])[component_id]
    return {
        'files': {
            'cad': next((source['files'] for source in sources if source['is_used']), {}),
            'cad_sources': sources,
            'datasheet_url': row['datasheet_url'] if row else None,
            'has_datasheet': saved is not None,
        }
    }
