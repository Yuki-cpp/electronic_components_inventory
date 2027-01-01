"""The KiCad files of a part. They can come from several sources, whose files are never mixed. One source is in use."""

import re
import zlib

from . import kicad
from .database import MY_FILES, get_db

MAX_NAME = 60
# What the files that the user downloads by hand look like: a pattern for the name of the zip, or of a file inside it.
VENDORS = (
    ('Ultra Librarian', re.compile(r'^ul_', re.IGNORECASE), re.compile(r'(^|/)KiCADv\d', re.IGNORECASE)),
    ('Component Search Engine', re.compile(r'^LIB_'), re.compile(r'(^|/)how_to_import', re.IGNORECASE)),
    ('SnapMagic', re.compile(r'snapeda|snapmagic', re.IGNORECASE), re.compile(r'(^|/)how-to-import', re.IGNORECASE)),
)
# Suggested when the user says where files are from.
KNOWN_NAMES = [MY_FILES, *(name for name, _zip, _inside in VENDORS)]


def list_sources(component_ids):
    """Return {component_id: [source]} with the names of the files, but without the files themselves."""
    db = get_db()
    sources = {component_id: {} for component_id in component_ids}
    for row in db.execute('SELECT * FROM cad_sources ORDER BY is_fetched, rowid'):
        if row['component_id'] in sources:
            sources[row['component_id']][row['source'].casefold()] = {
                'name': row['source'],
                'is_used': bool(row['is_used']),
                'is_fetched': bool(row['is_fetched']),
                'details': row['details'],
                'license': row['license'],
                'url': row['url'],
                'files': {},
                'edited_pins': 0,
                # Changes whenever the pins are changed, so that the interface knows when to draw the symbol again.
                'pins_version': 0,
            }
    for row in db.execute('SELECT component_id, source, kind, filename FROM component_cad'):
        if row['component_id'] in sources:
            sources[row['component_id']][row['source'].casefold()]['files'][row['kind']] = row['filename']
    for row in db.execute('SELECT * FROM symbol_pins ORDER BY component_id, source, pin'):
        if row['component_id'] in sources:
            source = sources[row['component_id']][row['source'].casefold()]
            source['edited_pins'] += 1
            source['pins_version'] = zlib.crc32(repr(tuple(row)).encode(), source['pins_version'])
    return {component_id: list(found.values()) for component_id, found in sources.items()}


def used_source(component_id):
    """Return the name of the source in use, or None if the part has no KiCad files."""
    row = (
        get_db()
        .execute('SELECT source FROM cad_sources WHERE component_id = ? AND is_used = 1', (component_id,))
        .fetchone()
    )
    return row['source'] if row else None


def read_files(component_id, source=None):
    """Return {kind: (filename, content)} of a source, or of the one in use."""
    rows = get_db().execute(
        'SELECT kind, filename, content FROM component_cad WHERE component_id = ? AND source = ?',
        (component_id, source or used_source(component_id)),
    )
    return {row['kind']: (row['filename'], row['content']) for row in rows}


def save_files(component_id, source, files):
    """Add files to one of the user's own sources, replacing what it has of the same kind."""
    db = get_db()
    row = db.execute(
        'SELECT is_fetched FROM cad_sources WHERE component_id = ? AND source = ?', (component_id, source)
    ).fetchone()
    if row and row['is_fetched']:
        raise kicad.KicadError(f'The files from {source} were fetched. Give yours another name, so they are not mixed.')
    db.execute('INSERT OR IGNORE INTO cad_sources (component_id, source) VALUES (?, ?)', (component_id, source))
    store(db, component_id, source, files)
    if files.keys() & {'footprint', 'model'}:
        forget_placement(component_id, source)


def save_fetched(component_id, found):
    """Save a source as a website has it now. Return whether anything about it is new."""
    db = get_db()
    before = read_files(component_id, found['source'])
    db.execute(
        """INSERT INTO cad_sources (component_id, source, is_fetched, details, license, url) VALUES (?, ?, 1, ?, ?, ?)
        ON CONFLICT DO UPDATE SET is_fetched = 1, details = excluded.details, license = excluded.license,
        url = excluded.url""",
        (component_id, found['source'], found['details'], found['license'], found['url']),
    )
    for kind in before.keys() - found['files'].keys():
        remove_file(component_id, found['source'], kind)
    store(db, component_id, found['source'], found['files'])
    if any(before.get(kind) != found['files'].get(kind) for kind in ('footprint', 'model')):
        forget_placement(component_id, found['source'])
    return before != found['files']


def store(db, component_id, source, files):
    db.executemany(
        'INSERT OR REPLACE INTO component_cad (component_id, source, kind, filename, content) VALUES (?, ?, ?, ?, ?)',
        [(component_id, source, kind, filename, content) for kind, (filename, content) in files.items()],
    )


def use_source(component_id, source):
    """Make a source the one in use. Return whether the part has it."""
    db = get_db()
    if not db.execute(
        'SELECT 1 FROM cad_sources WHERE component_id = ? AND source = ?', (component_id, source)
    ).fetchone():
        return False
    db.execute('UPDATE cad_sources SET is_used = (source = ?) WHERE component_id = ?', (source, component_id))
    return True


def use_any_source(component_id):
    """If no source is in use, use the one with the most kinds of files, and the oldest of those."""
    if used_source(component_id) is None:
        sources = list_sources([component_id])[component_id]
        if sources:
            use_source(component_id, max(sources, key=lambda source: len(source['files']))['name'])


def remove_file(component_id, source, kind):
    get_db().execute(
        'DELETE FROM component_cad WHERE component_id = ? AND source = ? AND kind = ?', (component_id, source, kind)
    )
    if kind == 'symbol':
        get_db().execute('DELETE FROM symbol_pins WHERE component_id = ? AND source = ?', (component_id, source))
    else:
        forget_placement(component_id, source)


def remove_source(component_id, source):
    get_db().execute('DELETE FROM cad_sources WHERE component_id = ? AND source = ?', (component_id, source))
    use_any_source(component_id)


def forget_placement(component_id, source):
    """A placement only fits the files it was made for."""
    get_db().execute('DELETE FROM component_placement WHERE component_id = ? AND source = ?', (component_id, source))


def recognize_source(uploads):
    """Return the website that a zip among [(filename, data)] is from, or MY_FILES."""
    for filename, data in uploads:
        if kicad.suffix_of(filename) != '.zip':
            continue
        names = kicad.zip_names(data)
        for vendor, zip_name, inside in VENDORS:
            if zip_name.search(filename) or any(inside.search(name) for name in names):
                return vendor
    return MY_FILES
