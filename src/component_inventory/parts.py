"""Finding, saving, deleting and restoring parts."""

import base64
import json
import re
from decimal import Decimal
from difflib import get_close_matches
from urllib.parse import quote

from . import digikey, kicad, lcsc, mouser
from .cad_sources import list_sources
from .categories import normalize_category
from .database import MY_FILES, get_db
from .forms import capacitance_field, decimal_input, inductance_field
from .specs import COMPONENT_TYPES, describe_specs, value_key
from .units import CURRENT_SUFFIXES, RESISTANCE_SUFFIXES, decimal_text
from .values import read_value, split_search

# Everything that belongs to a part, and the column that names the part. Deleted parts keep a copy of it all.
PART_TABLES = (
    ('components', 'id'),
    ('component_fields', 'component_id'),
    ('cad_sources', 'component_id'),
    ('component_cad', 'component_id'),
    ('component_placement', 'component_id'),
    ('symbol_pins', 'component_id'),
    ('component_datasheet', 'component_id'),
    ('library_items', 'component_id'),
    ('stock_changes', 'component_id'),
    ('imported_lines', 'component_id'),
    ('order_marks', 'component_id'),
    ('part_values', 'component_id'),
    ('part_companions', 'component_id'),
    ('part_pins', 'component_id'),
    ('part_profiles', 'component_id'),
    ('part_tags', 'component_id'),
    ('part_files', 'component_id'),
)
# Many of Mouser's KiCad files come from here. The terms of its owner, Supplyframe, forbid automated searches and
# letting others use an account, so the app only opens this page for the user.
COMPONENT_SEARCH_URL = 'https://componentsearchengine.com/search?term='
MAX_DELETED_PARTS = 20
# The longest tag, and how many a part can have.
MAX_TAG = 40
MAX_TAGS = 20
# Custom fields that hold the maker's number of a part.
NUMBER_FIELDS = ('manufacturer part number', 'mpn')
TEXT_FILTERS = (
    'id',
    'description',
    'location',
    'category',
    'size_code',
    'capacitor_type',
    'led_color',
    'diode_type',
)
NUMBER_FILTERS = {
    'resistance_ohm': ('Resistance', RESISTANCE_SUFFIXES),
    'tolerance_percent': ('Tolerance', None),
    'power_w': ('Power', None),
    'voltage_v': ('Voltage rating', None),
    'current_a': ('Current rating', CURRENT_SUFFIXES),
}
SEARCH_WORD = """(
    instr(lower(
        id || ' ' || component_type || ' ' || coalesce(description, '') || ' ' || coalesce(category, '') || ' '
        || coalesce(location, '') || ' ' || coalesce(size_code, '') || ' ' || coalesce(capacitor_type, '') || ' '
        || coalesce(led_color, '') || ' ' || coalesce(diode_type, '')
    ), lower(?))
    OR EXISTS (
        SELECT 1 FROM component_fields WHERE component_id = components.id AND instr(lower(value), lower(?))
    )
    OR EXISTS (SELECT 1 FROM part_tags WHERE component_id = components.id AND lower(tag) = lower(?))
)"""
IS_LOW = '(minimum_quantity IS NOT NULL AND quantity < minimum_quantity)'


def is_low(component):
    """Tell whether a part is below its own minimum. A part without a minimum never is."""
    return component['minimum_quantity'] is not None and component['quantity'] < component['minimum_quantity']


def get_component(component_id):
    db = get_db()
    row = db.execute('SELECT * FROM components WHERE id = ?', (component_id,)).fetchone()
    if row is None:
        return None
    component = dict(row)
    component['has_datasheet'] = (
        db.execute('SELECT 1 FROM component_datasheet WHERE component_id = ?', (component_id,)).fetchone() is not None
    )
    component['custom_fields'] = [
        dict(field)
        for field in db.execute(
            'SELECT name, value FROM component_fields WHERE component_id = ? ORDER BY id', (component_id,)
        )
    ]
    return component


def find_components(filters):
    """Return the parts that match the filters, and what is wrong with the filters."""
    clauses, values, errors = build_search(filters)
    where_clause = f' WHERE {" AND ".join(clauses)}' if clauses else ''
    rows = get_db().execute(f'SELECT * FROM components{where_clause} ORDER BY component_type, id', values)
    components = add_related_data([dict(row) for row in rows])
    if filters.get('kicad') in ('missing', 'complete'):
        wants_complete = filters['kicad'] == 'complete'
        components = [
            component for component in components if (len(component['cad']) == len(kicad.KINDS)) == wants_complete
        ]
    return components, errors


def build_search(filters):
    """Turn the search filters into SQL conditions and their values."""
    clauses = []
    values = []
    errors = []

    def must_equal(column, value):
        if value is not None:
            clauses.append(f'{column} = ?')
            values.append(value)

    if filters.get('component_type') in COMPONENT_TYPES:
        must_equal('component_type', filters['component_type'])
    for column in TEXT_FILTERS:
        value = filters.get(column, '').strip()
        if column == 'category':
            value = normalize_category(value)
        if value:
            clauses.append(f'{column} LIKE ? COLLATE NOCASE')
            values.append(f'%{value}%')
    # One storage location exactly, as a label of it says, where location also finds Drawer A10 for Drawer A1.
    if place := filters.get('place', '').strip():
        clauses.append('TRIM(location) = ? COLLATE NOCASE')
        values.append(place)
    for word in split_search(filters.get('q', '')):
        clause, word_values = search_word(word)
        clauses.append(clause)
        values.extend(word_values)
    if filters.get('stock') == 'low':
        clauses.append(IS_LOW)
    if filters.get('favorite') == 'yes':
        clauses.append('is_favorite = 1')
    if filters.get('review') == 'yes':
        clauses.append('needs_review = 1')
    tag = filters.get('tag', '').strip()
    if tag:
        clauses.append('EXISTS (SELECT 1 FROM part_tags WHERE component_id = components.id AND tag = ?)')
        values.append(tag)
    for column, (label, suffixes) in NUMBER_FILTERS.items():
        must_equal(column, decimal_input(filters, column, label, errors, suffixes=suffixes))
    # The unit is only checked when a value was given, because the form always sends one.
    if filters.get('capacitance', '').strip():
        must_equal('capacitance_pf', capacitance_field(filters, errors))
    if filters.get('inductance', '').strip():
        must_equal('inductance_nh', inductance_field(filters, errors))
    return clauses, values, errors


def suggest_search(filters):
    """Return a search that finds something, for one that finds nothing because of a typing mistake, or ''."""
    words = split_search(filters.get('q', ''))
    known = {}
    for component in find_components({})[0]:
        texts = [component[column] for column in ('component_type', *TEXT_FILTERS)]
        texts += [field['value'] for field in component['custom_fields']]
        for text in texts:
            for word in re.findall(r'\w[\w./-]*\w', text or ''):
                known.setdefault(word.casefold(), word)
    better = []
    for word in words:
        # Another value or size is another part, not a typing mistake.
        if len(word) < 4 or word.isdecimal() or read_value(word) or find_components({'q': word})[0]:
            better.append(word)
            continue
        close = get_close_matches(word.casefold(), known, 1, 0.7)
        if not close:
            return ''
        better.append(known[close[0]])
    suggestion = ' '.join(better)
    return suggestion if better != words and find_components({**filters, 'q': suggestion})[0] else ''


def search_word(word):
    """Return the condition for one word of the search box, and its values."""
    meanings = read_value(word)
    if meanings:
        # A part with such a specification must have exactly this value, so that "10k" does not find 110k.
        equal = ' OR '.join(f'{column} = ?' for column in meanings)
        unknown = ' AND '.join(f'{column} IS NULL' for column in meanings)
        # A place can look like a value too, such as "box 2A".
        place = "instr(lower(coalesce(location, '')), lower(?))"
        return f'({equal} OR {place} OR ({unknown} AND {SEARCH_WORD}))', (*meanings.values(), word, word, word, word)
    if re.fullmatch(r'[1-9]\d*(\.\d+)?|0?\.\d+', word):
        # A plain number can be a resistance, but also a piece of a part number or a size.
        return f'(resistance_ohm = ? OR {SEARCH_WORD})', (decimal_text(Decimal(word)), word, word, word)
    return SEARCH_WORD, (word, word, word)


def add_related_data(components):
    """Add each part's custom fields, files and formatted specifications."""
    if not components:
        return components
    db = get_db()
    custom_fields = {component['id']: [] for component in components}
    for row in db.execute('SELECT component_id, name, value FROM component_fields ORDER BY id'):
        if row['component_id'] in custom_fields:
            custom_fields[row['component_id']].append({'name': row['name'], 'value': row['value']})
    cad_sources = list_sources(custom_fields)
    with_datasheet = {row[0] for row in db.execute('SELECT component_id FROM component_datasheet')}
    in_refill = {row[0] for row in db.execute('SELECT component_id FROM refill_items')}
    on_order = {row['component_id']: dict(row) for row in db.execute('SELECT * FROM order_marks')}
    in_library = {row[0] for row in db.execute('SELECT component_id FROM library_items')}
    tags = {component['id']: [] for component in components}
    for row in db.execute('SELECT component_id, tag FROM part_tags ORDER BY tag COLLATE NOCASE'):
        if row['component_id'] in tags:
            tags[row['component_id']].append(row['tag'])
    for component in components:
        component_id = component['id']
        component.update(
            custom_fields=custom_fields[component_id],
            cad_sources=cad_sources[component_id],
            # What counts for the part are the files of the source in use.
            cad=next((source['files'] for source in cad_sources[component_id] if source['is_used']), {}),
            is_low=is_low(component),
            tags=tags[component_id],
            is_favorite=bool(component.get('is_favorite')),
            needs_review=bool(component.get('needs_review')),
            in_library=component_id in in_library,
            in_refill=component_id in in_refill,
            on_order=on_order.get(component_id),
            has_datasheet=component_id in with_datasheet,
            search_urls={
                'digikey': digikey.search_url(component_id),
                'mouser': mouser.search_url(component_id),
                'lcsc': lcsc.search_url(lcsc_number(custom_fields[component_id]) or component_id),
                'componentsearch': COMPONENT_SEARCH_URL + quote(component_id, safe=''),
            },
            specs=describe_specs(component),
            value_key=value_key(component),
        )
    return components


def part_exists(component_id, other_than=None):
    """Tell whether a part has this ID in any mix of upper and lower case."""
    return (
        get_db()
        .execute('SELECT 1 FROM components WHERE id = ? COLLATE NOCASE AND id IS NOT ?', (component_id, other_than))
        .fetchone()
        is not None
    )


def part_numbers(component, supplier_key):
    """Return the numbers to look for at a supplier. Its own number comes first, because it means exactly one part."""
    fields = {field['name'].casefold(): field['value'].strip() for field in component['custom_fields']}
    return fields.get(f'{supplier_key} part number'), fields.get('manufacturer part number'), component['id']


def lcsc_number(custom_fields):
    return next((field['value'] for field in custom_fields if field['name'].casefold() == 'lcsc part number'), '')


def find_by_part_number(components, part_number):
    """Return the components with this ID or manufacturer part number."""
    wanted = part_number.strip().casefold()
    return [
        component
        for component in components
        if wanted
        and (
            component['id'].strip().casefold() == wanted
            or any(
                field['name'].strip().casefold() in NUMBER_FIELDS and field['value'].strip().casefold() == wanted
                for field in component['custom_fields']
            )
        )
    ]


def insert_component(db, component, custom_fields):
    marks = ', '.join('?' for _ in component)
    db.execute(f'INSERT INTO components ({", ".join(component)}) VALUES ({marks})', list(component.values()))
    insert_custom_fields(db, component['id'], custom_fields)
    link_to_projects(db, component['id'], custom_fields)
    return component['id']


def update_component(db, component_id, component, custom_fields):
    """Replace a component's details and custom fields. Its ID may change too."""
    db.execute('DELETE FROM component_fields WHERE component_id = ?', (component_id,))
    assignments = ', '.join(f'{column} = ?' for column in component)
    db.execute(f'UPDATE components SET {assignments} WHERE id = ?', [*component.values(), component_id])
    insert_custom_fields(db, component['id'], custom_fields)
    link_to_projects(db, component['id'], custom_fields)


def insert_custom_fields(db, component_id, custom_fields):
    db.executemany(
        'INSERT INTO component_fields (component_id, name, value) VALUES (?, ?, ?)',
        [(component_id, name, value) for name, value in custom_fields],
    )


def link_to_projects(db, component_id, custom_fields):
    """Connect a part to the projects that list its number, but were made before it was in the inventory."""
    numbers = [component_id, *(value for name, value in custom_fields if name.casefold() in NUMBER_FIELDS)]
    db.executemany(
        'UPDATE project_parts SET component_id = ? WHERE component_id IS NULL AND module_id IS NULL '
        'AND part_number = ? COLLATE NOCASE',
        [(component_id, number) for number in numbers],
    )
    db.execute(
        'UPDATE build_parts SET component_id = ? WHERE component_id IS NULL AND part_number = ?',
        (component_id, component_id),
    )


def move_to_deleted(db, component_id):
    """Delete a part but keep a copy of its rows. Return the copy's ID, or None if there is no such part."""

    def encode(value):
        return {'base64': base64.b64encode(value).decode()} if isinstance(value, bytes) else value

    tables = {
        table: [
            {column: encode(value) for column, value in dict(row).items()}
            for row in db.execute(f'SELECT * FROM {table} WHERE {column} = ?', (component_id,))
        ]
        for table, column in PART_TABLES
    }
    if not tables['components']:
        return None
    cursor = db.execute(
        'INSERT INTO deleted_parts (component_id, description, deleted_at, data) '
        "VALUES (?, ?, datetime('now', 'localtime'), ?)",
        (component_id, tables['components'][0]['description'], json.dumps(tables)),
    )
    db.execute(
        'DELETE FROM deleted_parts WHERE id NOT IN (SELECT id FROM deleted_parts ORDER BY id DESC LIMIT ?)',
        (MAX_DELETED_PARTS,),
    )
    # Projects go on listing the part, but as one that is not in the inventory.
    db.execute(
        'UPDATE project_parts SET part_number = ?, description = ? WHERE component_id = ?',
        (component_id, tables['components'][0]['description'], component_id),
    )
    db.execute('UPDATE build_parts SET part_number = ? WHERE component_id = ?', (component_id, component_id))
    db.execute('DELETE FROM components WHERE id = ?', (component_id,))
    return cursor.lastrowid


def restore_rows(db, tables):
    if 'cad_sources' not in tables and tables.get('component_cad'):
        # Deleted before v1.2.0, when a part had files from one source.
        component_id = tables['component_cad'][0]['component_id']
        tables['cad_sources'] = [{'component_id': component_id, 'source': MY_FILES, 'is_used': 1}]
        for table in ('component_cad', 'component_placement'):
            tables[table] = [{**row, 'source': MY_FILES} for row in tables.get(table, [])]
    for table, _column in PART_TABLES:
        for row in tables.get(table, []):
            if table in ('component_fields', 'part_companions'):
                del row['id']
            if table == 'part_companions' and row['part_id'] and get_component(row['part_id']) is None:
                # That one was deleted in the meantime.
                row['part_id'] = None
            values = [base64.b64decode(value['base64']) if isinstance(value, dict) else value for value in row.values()]
            marks = ', '.join('?' for _ in values)
            db.execute(f'INSERT INTO {table} ({", ".join(row)}) VALUES ({marks})', values)
    custom_fields = [(row['name'], row['value']) for row in tables.get('component_fields', [])]
    for component in tables['components']:
        link_to_projects(db, component['id'], custom_fields)
