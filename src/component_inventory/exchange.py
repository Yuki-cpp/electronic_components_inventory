"""Saving some or all parts to a file, and adding the parts of such a file to an inventory.

The file is JSON. Each part has the rows of its tables, as in the copies of deleted parts, so that nothing is lost on
the way. Files such as datasheets are in base64. When a part of the file is in the inventory already, the user chooses
what happens: keep their own part, take the one of the file, or add it under another ID. Its stock can be added to
theirs.
"""

import base64
import binascii
import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from . import __version__, kicad
from .categories import normalize_category
from .database import get_db
from .forms import MAX_MINIMUM, MAX_STOCK
from .i2c import read_addresses
from .part_data import ADDRESS, COMPANION_TYPES, FIELDS, MAX_NOTE, DataError
from .part_pins import MAX_PINS, read_list, read_pin
from .parts import MAX_TAG, MAX_TAGS, link_to_projects
from .photos import photo_type
from .power_sources import sync_rails
from .profiles import ProfileError, read_profile
from .scripting import check_formula
from .specs import COMPONENT_TYPES, SPEC_COLUMNS, TEXT_FIELDS
from .stock_history import record_change, write_time
from .symbol_pins import FIELDS as PIN_FIELDS
from .symbol_pins import is_edit
from .units import decimal_text

FORMAT = 'component-inventory-parts'
VERSION = 1
MAX_PARTS = 20_000
MAX_ID = 200
MAX_TEXT = 20_000
# As many as a part can have when its files are added one by one, and the longest name of one.
MAX_FILES = 100
MAX_FILENAME = 200
# Larger or smaller values are mistakes, and some would be too large to show.
LARGEST = Decimal('1e18')
SMALLEST = Decimal('1e-18')
# The tables of a part that a file carries, and the column that names the part. The details come first.
DETAIL_TABLES = ('component_fields', 'part_values', 'part_companions', 'part_pins', 'part_profiles', 'part_tags')
# What the datasheet says about a part, which the action data takes from a file and nothing else.
DATA_TABLES = ('part_values', 'part_companions', 'part_pins', 'part_profiles')
FILE_TABLES = (
    'cad_sources',
    'component_cad',
    'component_placement',
    'symbol_pins',
    'component_datasheet',
    'part_files',
)
HISTORY_TABLES = ('stock_changes',)
# Columns that belong to this inventory, not to the part.
LOCAL_COLUMNS = {'id', 'component_id'}
# What is compared to find out whether two parts are the same. The stock is not.
COMPARED_COLUMNS = ('description', 'component_type', 'category', 'location', 'datasheet_url', 'minimum_quantity')
NUMBER_COLUMNS = tuple(
    column for column in SPEC_COLUMNS if column not in (*TEXT_FIELDS, 'capacitor_type', 'diode_type')
)
ACTIONS = ('add', 'skip', 'keep', 'replace', 'data', 'copy')
STOCK_ACTIONS = ('add', 'keep', 'replace')
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
LABELS = {
    'description': 'Description',
    'component_type': 'Type',
    'category': 'Category',
    'location': 'Storage location',
    'datasheet_url': 'Datasheet link',
    'minimum_quantity': 'Minimum stock',
    'is_favorite': 'Favorite',
    'needs_review': 'Needs review',
    'resistance_ohm': 'Resistance',
    'tolerance_percent': 'Tolerance',
    'power_w': 'Power',
    'capacitance_pf': 'Capacitance',
    'capacitor_type': 'Capacitor type',
    'voltage_v': 'Voltage rating',
    'size_code': 'Size',
    'inductance_nh': 'Inductance',
    'current_a': 'Current rating',
    'led_color': 'LED color',
    'diode_type': 'Diode type',
    'component_fields': 'Custom fields',
    'part_values': 'Datasheet values',
    'part_companions': 'Companion parts',
    'part_pins': 'Pin table',
    'part_profiles': 'Power profile',
    'part_tags': 'Tags',
    'component_datasheet': 'Datasheet',
    'part_files': 'Photos and files',
    'cad_sources': 'KiCad files',
}


class ExchangeError(Exception):
    """A file that cannot be read, or a choice that cannot be made, with a message for the user."""


def columns_of(db, table):
    return [row['name'] for row in db.execute('SELECT name FROM pragma_table_info(?)', (table,))]


def encode(value):
    return {'base64': base64.b64encode(value).decode()} if isinstance(value, bytes) else value


def decode(value):
    if isinstance(value, dict):
        try:
            return base64.b64decode(value.get('base64', ''), validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise ExchangeError('A file in it is damaged.') from None
    return value


def export_parts(component_ids=None, with_files=False, with_history=False):
    """Return the file for these parts, or for all of them."""
    db = get_db()
    if component_ids is None:
        component_ids = [row['id'] for row in db.execute('SELECT id FROM components ORDER BY component_type, id')]
    tables = (*DETAIL_TABLES, *(FILE_TABLES if with_files else ()), *(HISTORY_TABLES if with_history else ()))
    parts = []
    for component_id in dict.fromkeys(component_ids):
        row = db.execute('SELECT * FROM components WHERE id = ?', (component_id,)).fetchone()
        if row is None:
            continue
        part = {'components': [dict(row)]}
        for table in tables:
            part[table] = [
                {column: encode(value) for column, value in dict(found).items() if column != 'id'}
                for found in db.execute(f'SELECT * FROM {table} WHERE component_id = ? ORDER BY rowid', (component_id,))
            ]
        parts.append(part)
    return {
        'format': FORMAT,
        'version': VERSION,
        'app_version': __version__,
        'exported_at': f'{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}',
        'has_files': with_files,
        'has_history': with_history,
        'parts': parts,
    }


def read_file(content):
    """Return the parts of a file, each checked, or raise ExchangeError."""
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        raise ExchangeError(
            'This is not a file of parts from the app. It must be a .json file that the app saved.'
        ) from None
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise ExchangeError('This is not a file of parts from the app. It must be a .json file that the app saved.')
    if not isinstance(data.get('version'), int) or data['version'] > VERSION:
        raise ExchangeError('This file comes from a newer version of the app. Update the app to add its parts.')
    parts = data.get('parts')
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        raise ExchangeError(f'The file must have a list of at most {MAX_PARTS:,} parts.')
    db = get_db()
    known = {table: columns_of(db, table) for table in ('components', *DETAIL_TABLES, *FILE_TABLES, *HISTORY_TABLES)}
    found, seen = [], set()
    for number, part in enumerate(parts, 1):
        checked = read_part(part, number, known)
        key = checked['component']['id'].casefold()
        if key in seen:
            raise ExchangeError(f'{checked["component"]["id"]} is twice in the file.')
        seen.add(key)
        found.append(checked)
    return {'parts': found, 'has_files': bool(data.get('has_files')), 'exported_at': str(data.get('exported_at', ''))}


def read_part(part, number, known):
    if not isinstance(part, dict) or not isinstance(part.get('components'), list) or len(part['components']) != 1:
        raise ExchangeError(f'Part {number} of the file is damaged.')
    raw = part['components'][0]
    if not isinstance(raw, dict):
        raise ExchangeError(f'Part {number} of the file is damaged.')
    component = {column: raw.get(column) for column in known['components'] if column in raw}
    name = component.get('id')
    if not isinstance(name, str) or not name.strip() or len(name) > MAX_ID or CONTROL.search(name) or not is_text(name):
        raise ExchangeError(f'Part {number} of the file has no usable ID.')
    component['id'] = name.strip()
    label = component['id']
    if component.get('component_type') not in COMPONENT_TYPES:
        raise ExchangeError(f'{label} has a type the app does not know.')
    for column, value in list(component.items()):
        if column in ('quantity', 'minimum_quantity', 'is_favorite', 'needs_review'):
            continue
        if value is not None and (not is_text(value) or len(value) > MAX_TEXT):
            raise ExchangeError(f'{label} has a {LABELS.get(column, column)} that is not text.')
    for column in NUMBER_COLUMNS:
        if component.get(column) not in (None, ''):
            try:
                value = Decimal(component[column])
            except InvalidOperation:
                raise ExchangeError(f'{label} has a {LABELS[column]} that is not a number.') from None
            if not is_usable(value):
                raise ExchangeError(f'{label} has a {LABELS[column]} that is not a number.')
            component[column] = decimal_text(value)
    quantity = component.get('quantity')
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 0 <= quantity <= MAX_STOCK:
        raise ExchangeError(f'{label} has a stock that is not a whole number from 0 to {MAX_STOCK:,}.')
    minimum = component.get('minimum_quantity')
    if minimum is not None and (not isinstance(minimum, int) or not 0 < minimum <= MAX_MINIMUM):
        component['minimum_quantity'] = None
    for flag in ('is_favorite', 'needs_review'):
        if flag in component:
            component[flag] = 1 if component[flag] in (1, True) else 0
    url = component.get('datasheet_url')
    if url and not re.match(r'https?://\S+$', url, re.IGNORECASE):
        component['datasheet_url'] = None
    if 'category' in component:
        component['category'] = normalize_category(component['category']) or None
    component.setdefault('description', '')
    tables = {}
    for table in (*DETAIL_TABLES, *FILE_TABLES, *HISTORY_TABLES):
        rows = part.get(table, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ExchangeError(f'{label} is damaged in the file.')
        tables[table] = [read_row(table, row, known[table], label) for row in rows]
    tables['component_fields'] = [
        row for row in tables['component_fields'] if all(isinstance(row.get(key), str) for key in ('name', 'value'))
    ]
    tables['part_values'] = [row for row in tables['part_values'] if is_value(row)]
    tables['part_companions'] = [row for row in tables['part_companions'] if is_companion(row)]
    tables['part_pins'] = read_pin_rows(tables['part_pins'])
    tables['stock_changes'] = [row for row in tables['stock_changes'] if is_change(row)]
    tags = {}
    for row in tables['part_tags']:
        tag = ' '.join(str(row.get('tag') or '').split())
        if tag and len(tag) <= MAX_TAG:
            tags.setdefault(tag.casefold(), {'tag': tag})
    tables['part_tags'] = list(tags.values())[:MAX_TAGS]
    profiles = []
    for row in tables['part_profiles'][:1]:
        try:
            read_profile(row.get('profile') or '')
        except ProfileError:
            continue
        profiles.append(row)
    tables['part_profiles'] = profiles
    # What a file is comes from its content, so that a file cannot pass for a picture that the browser shows.
    tables['part_files'] = [
        {**row, 'filename': name, 'photo_type': photo_type(row['content']), 'size': len(row['content'])}
        for row in tables['part_files']
        if isinstance(row.get('content'), bytes) and row['content'] and (name := file_name(row.get('filename')))
    ][:MAX_FILES]
    tables['component_datasheet'] = [
        row for row in tables['component_datasheet'] if isinstance(row.get('content'), bytes) and row['content']
    ]
    # The files of a source come with that source, so that none is left without one.
    sources = {str(row.get('source', '')).casefold() for row in tables['cad_sources']}
    tables['component_cad'] = [
        row
        for row in tables['component_cad']
        if row.get('kind') in ('symbol', 'footprint', 'model')
        and isinstance(row.get('content'), bytes)
        and str(row.get('source', '')).casefold() in sources
    ]
    tables['component_placement'] = [
        row
        for row in tables['component_placement']
        if str(row.get('source', '')).casefold() in sources and is_placement(row.get('placement'))
    ]
    # Later rows for the same pin could not be saved.
    edits = {
        (str(row.get('source', '')).casefold(), row['pin']): {
            **row,
            'agent': str(row.get('agent') or ''),
            'agent_fields': ' '.join(field for field in PIN_FIELDS if field in str(row.get('agent_fields') or '')),
        }
        for row in tables['symbol_pins']
        if str(row.get('source', '')).casefold() in sources and is_edit(row)
    }
    tables['symbol_pins'] = list(edits.values())
    # A file from before a table existed has no list for it, which is not the same as an empty one.
    present = [table for table in DATA_TABLES if table in part]
    return {'component': component, 'tables': tables, 'present': present}


def is_text(value):
    """Whether it is a text that can be saved. JSON can hold half of a character, which cannot."""
    if not isinstance(value, str):
        return False
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def is_placement(text):
    try:
        kicad.check_placement(json.loads(text))
    except (TypeError, ValueError, RecursionError, kicad.KicadError):
        return False
    return True


def is_usable(value):
    return value.is_finite() and (value == 0 or SMALLEST <= value < LARGEST)


def as_number(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and abs(number) < LARGEST else None
    except ArithmeticError:
        return None


def is_value(row):
    """Whether a datasheet value is one that the app could have saved itself."""
    field = FIELDS.get(row.get('name'))
    value = row.get('value')
    if field is None or not isinstance(value, str):
        return False
    if field.choices:
        return value in field.choices
    if field.unit == ADDRESS:
        try:
            return ', '.join(read_addresses(value)) == value
        except ValueError:
            return False
    number = as_number(value)
    return number is not None and field.lowest * 0.999 <= float(number) <= field.highest * 1.001


def is_companion(row):
    if row.get('type') not in COMPANION_TYPES:
        return False
    quantity = row.get('quantity')
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 0 < quantity <= 1_000_000:
        return False
    for column in ('value', 'highest', 'rating', 'tolerance_percent'):
        if row.get(column) not in (None, '') and (
            not isinstance(row[column], str) or (number := as_number(row[column])) is None or number < 0
        ):
            return False
    for column in ('formula', 'condition'):
        text = row.get(column)
        if text not in (None, '') and (not isinstance(text, str) or check_formula(text)):
            return False
    if row.get('note') is None:
        row['note'] = ''
    return isinstance(row['note'], str) and len(row['note']) <= MAX_NOTE


def read_pin_rows(rows):
    """Return the pins of a pin table that the app could have saved itself, each pin number once, in their order."""
    found, seen = [], set()

    def place(item):
        index, row = item
        position = row.get('position')
        # Rows without a place of their own come last, in the order of the file.
        is_placed = isinstance(position, int) and not isinstance(position, bool)
        return (0, position, index) if is_placed else (1, 0, index)

    for _index, row in sorted(enumerate(rows), key=place):
        try:
            pin = read_pin({**row, 'functions': read_list(row.get('functions'))})
        except DataError:
            continue
        if pin['pin'].casefold() in seen:
            continue
        if len(found) >= MAX_PINS:
            break
        seen.add(pin['pin'].casefold())
        page = row.get('page')
        found.append(
            {
                **pin,
                'functions': json.dumps(pin['functions'], ensure_ascii=False),
                'position': len(found),
                'agent': str(row.get('agent') or '')[:200],
                'source': str(row.get('source') or '')[:200],
                'page': page if isinstance(page, int) and not isinstance(page, bool) and page > 0 else None,
                'is_checked': 0 if row.get('is_checked') in (0, False) else 1,
                'changed_at': str(row.get('changed_at') or write_time(datetime.now(UTC)))[:40],
            }
        )
    return found


def is_change(row):
    numbers = [row.get(column) for column in ('delta', 'quantity')]
    if not all(isinstance(number, int) and not isinstance(number, bool) for number in numbers):
        return False
    return abs(numbers[0]) <= MAX_STOCK and 0 <= numbers[1] <= MAX_STOCK and isinstance(row.get('changed_at'), str)


def file_name(name):
    """Return the name of a file without a folder, as an upload has, or None."""
    if not isinstance(name, str):
        return None
    name = CONTROL.sub('', name.replace('\\', '/').rsplit('/', 1)[-1]).strip()
    return name[:MAX_FILENAME] if name not in ('', '.', '..') else None


def read_row(table, row, columns, label):
    found = {}
    for column in columns:
        if column in LOCAL_COLUMNS or column not in row:
            continue
        value = decode(row[column])
        if not (value is None or isinstance(value, (str, int, float, bytes))) or isinstance(value, bool):
            raise ExchangeError(f'{label} is damaged in the file.')
        if isinstance(value, str) and not is_text(value):
            raise ExchangeError(f'{label} is damaged in the file.')
        if isinstance(value, str) and len(value) > MAX_TEXT and table not in ('part_profiles', 'component_cad'):
            raise ExchangeError(f'{label} is damaged in the file.')
        found[column] = value
    return found


def find_own(component_id):
    row = get_db().execute('SELECT * FROM components WHERE id = ? COLLATE NOCASE', (component_id,)).fetchone()
    return dict(row) if row else None


def own_tables(component_id):
    db = get_db()
    tables = {}
    for table in (*DETAIL_TABLES, *FILE_TABLES):
        columns = [column for column in columns_of(db, table) if column not in LOCAL_COLUMNS]
        tables[table] = [
            {column: row[column] for column in columns}
            for row in db.execute(f'SELECT * FROM {table} WHERE component_id = ? ORDER BY rowid', (component_id,))
        ]
    return tables


def fingerprint(table, rows):
    """Return what tells two lists of rows apart, without the order of rows that have none of their own."""

    def text(row):
        return json.dumps(
            {
                key: hashlib.sha256(value).hexdigest() if isinstance(value, bytes) else value
                for key, value in row.items()
                # Who filled it in and when do not make it another part.
                if key
                not in ('agent', 'agent_fields', 'changed_at', 'is_checked', 'source', 'page', 'is_fetched', 'is_used')
            },
            sort_keys=True,
            default=str,
        )

    found = [text(row) for row in rows]
    return found if table == 'component_fields' else sorted(found)


def differences(own, own_rows, theirs, with_files):
    """Return what differs between a part of the inventory and that of the file, as labels with both values."""
    found = []
    columns = [*COMPARED_COLUMNS, *SPEC_COLUMNS, 'is_favorite', 'needs_review']
    for column in columns:
        if column not in theirs['component']:
            continue
        mine, other = own.get(column), theirs['component'][column]
        if (mine or None) != (other or None) and str(mine) != str(other):
            if column in ('is_favorite', 'needs_review'):
                mine, other = ('Yes' if value else 'No' for value in (mine, other))
            found.append({'field': LABELS.get(column, column), 'mine': show(mine), 'theirs': show(other)})
    compared = ('component_datasheet', 'cad_sources', 'component_cad', 'symbol_pins', 'part_files')
    tables = DETAIL_TABLES + (compared if with_files else ())
    # A file from before a table existed says nothing about it.
    missing = [table for table in DATA_TABLES if table not in theirs.get('present', DATA_TABLES)]
    for table in (table for table in tables if table not in missing):
        if fingerprint(table, own_rows.get(table, [])) != fingerprint(table, theirs['tables'].get(table, [])):
            label = LABELS.get(table, LABELS['cad_sources'])
            if not any(row['field'] == label for row in found):
                found.append(
                    {
                        'field': label,
                        'mine': summarize(table, own_rows.get(table, [])),
                        'theirs': summarize(table, theirs['tables'].get(table, [])),
                    }
                )
    return found


def show(value):
    if value is None or value == '':
        return '—'
    return str(value)


def summarize(table, rows):
    if not rows:
        return '—'
    if table == 'component_fields':
        return ', '.join(f'{row.get("name")}: {row.get("value")}' for row in rows)
    if table == 'part_tags':
        return ', '.join(str(row.get('tag')) for row in rows)
    if table == 'part_values':
        return ', '.join(f'{row.get("name")} {row.get("value")}' for row in rows)
    if table in ('component_datasheet', 'part_profiles'):
        return 'Yes'
    return f'{len(rows)} entries'


def review(content):
    """Return each part of a file with what would happen to it: new, the same as one of the inventory, or different."""
    data = read_file(content)
    parts = []
    for part in data['parts']:
        component = part['component']
        own = find_own(component['id'])
        row = {
            'id': component['id'],
            'description': component.get('description', ''),
            'component_type': component['component_type'],
            'quantity': component['quantity'],
            'has_datasheet': bool(part['tables']['component_datasheet']),
            'has_cad': bool(part['tables']['component_cad']),
        }
        if own is None:
            parts.append({**row, 'status': 'new', 'own_quantity': None, 'differences': []})
            continue
        found = differences(own, own_tables(own['id']), part, data['has_files'])
        parts.append(
            {
                **row,
                'own_id': own['id'],
                'status': 'conflict' if found else 'same',
                'own_quantity': own['quantity'],
                'differences': found,
            }
        )
    counts = {status: sum(part['status'] == status for part in parts) for status in ('new', 'same', 'conflict')}
    return {'parts': parts, 'counts': counts, 'has_files': data['has_files'], 'exported_at': data['exported_at']}


def free_id(component_id, taken=()):
    """Return an ID like this one that no part has yet, and that is not one of those taken."""
    number = 2
    while True:
        end = f' ({number})'
        candidate = component_id[: MAX_ID - len(end)] + end
        if find_own(candidate) is None and candidate.casefold() not in taken:
            return candidate
        number += 1


def apply(content, choices, note='', before=None):
    """Add the parts of a file as the user chose. Return how many were added, changed and skipped.

    choices has the action and the stock of each part that is in the inventory already, by its ID. A part that is
    not has the action add or skip. The whole file is added, or nothing. before runs once the file and the choices are
    checked, just before anything changes, such as to save a backup.
    """
    data = read_file(content)
    if not isinstance(choices, dict):
        raise ExchangeError('Choose what happens to each part.')
    db = get_db()
    planned = []
    for part in data['parts']:
        component = part['component']
        own = find_own(component['id'])
        choice = choices.get(component['id']) or {}
        if not isinstance(choice, dict):
            raise ExchangeError(f'Choose what happens to {component["id"]}.')
        action = choice.get('action') or ('add' if own is None else None)
        stock = choice.get('stock') or 'add'
        if own is None and action not in ('add', 'skip'):
            raise ExchangeError(f'{component["id"]} is new, so it can only be added or skipped.')
        if own is not None and action not in ('skip', 'keep', 'replace', 'data', 'copy'):
            if differences(own, own_tables(own['id']), part, data['has_files']):
                raise ExchangeError(f'Choose what happens to {component["id"]}, which differs from yours.')
            action = 'keep'
        if stock not in STOCK_ACTIONS:
            raise ExchangeError(f'Choose what happens to the stock of {component["id"]}.')
        if action == 'data':
            # Only what its datasheet says changes.
            stock = 'keep'
        planned.append((part, own, action, stock))
    if before is not None:
        # A trial first, which changes nothing, so that a file that cannot be added leaves no backup behind.
        add_all(db, planned, data['has_files'], note, keep=False)
        before()
    return add_all(db, planned, data['has_files'], note, keep=True)


def add_all(db, planned, has_files, note, keep):
    """Add the parts as planned, and keep them or only find out whether they can be added."""
    result = {'added': 0, 'changed': 0, 'skipped': 0, 'copied': 0}
    touched = []
    taken = {part['component']['id'].casefold() for part, *_rest in planned}
    db.execute('BEGIN IMMEDIATE')
    # A companion can name a part that comes later in the file. Those that never come are let go at the end.
    db.execute('PRAGMA defer_foreign_keys = ON')
    try:
        # What was wrong already is not the file's fault.
        known = set() if keep else broken_links(db)
        for part, own, action, stock in planned:
            component = part['component']
            if action == 'skip':
                result['skipped'] += 1
                continue
            if action == 'add':
                touched.append(component['id'])
                insert_part(db, part, component['id'], note)
                result['added'] += 1
            elif action == 'copy':
                copy = free_id(component['id'], taken)
                taken.add(copy.casefold())
                touched.append(copy)
                insert_part(db, part, copy, note)
                result['copied'] += 1
            else:
                touched.append(own['id'])
                update_part(db, part, own, action, stock, has_files, note)
                result['changed'] += 1
        # Companions may name parts that are not here.
        db.execute(
            'UPDATE part_companions SET part_id = NULL WHERE part_id IS NOT NULL '
            'AND part_id NOT IN (SELECT id FROM components)'
        )
        sync_projects_of(db, touched)
        if not keep:
            # Checked at the end of a change that is kept, but this one is undone.
            if broken_links(db) - known:
                raise sqlite3.IntegrityError('foreign key')
            db.rollback()
            return result
        db.commit()
    except (sqlite3.IntegrityError, OverflowError):
        db.rollback()
        raise ExchangeError(
            'The file does not fit together, so nothing was added. Save it again from the app.'
        ) from None
    except BaseException:
        db.rollback()
        raise
    return result


def sync_projects_of(db, component_ids):
    """Update the rails of the projects that use these parts, whose values may be new."""
    wanted = set(component_ids)
    rows = db.execute('SELECT project_id, component_id FROM project_parts WHERE component_id IS NOT NULL').fetchall()
    for project_id in sorted({row['project_id'] for row in rows if row['component_id'] in wanted}):
        sync_rails(db, project_id)


def broken_links(db):
    """The rows of the tables of a part that point to something that is not there."""
    return {
        (table, *row)
        for table in (*DETAIL_TABLES, *FILE_TABLES, *HISTORY_TABLES)
        for row in db.execute(f'PRAGMA foreign_key_check({table})').fetchall()
    }


def insert_rows(db, table, component_id, rows):
    for row in rows:
        values = {**row, 'component_id': component_id}
        db.execute(
            f'INSERT OR IGNORE INTO {table} ({", ".join(values)}) VALUES ({", ".join("?" for _ in values)})',
            list(values.values()),
        )


def insert_part(db, part, component_id, note):
    component = {**part['component'], 'id': component_id}
    db.execute(
        f'INSERT INTO components ({", ".join(component)}) VALUES ({", ".join("?" for _ in component)})',
        list(component.values()),
    )
    for table in (*DETAIL_TABLES, *FILE_TABLES):
        insert_rows(db, table, component_id, part['tables'][table])
    history = part['tables']['stock_changes']
    if history:
        # They happened in the other inventory, so they cannot be undone here.
        insert_rows(db, 'stock_changes', component_id, [{**row, 'reason': 'earlier'} for row in history])
    record_change(db, component_id, component['quantity'], component['quantity'], 'added', note)
    fields = [(row.get('name', ''), row.get('value', '')) for row in part['tables']['component_fields']]
    link_to_projects(db, component_id, fields)


# What tells where a companion came from, not what it is.
COMPANION_ORIGIN = ('id', 'component_id', 'agent', 'source', 'page', 'is_checked')


def companion_ids(db, component_id):
    """Return the ID of each companion of a part, with what it is."""
    return [
        (row['id'], {column: value for column, value in dict(row).items() if column not in COMPANION_ORIGIN})
        for row in db.execute('SELECT * FROM part_companions WHERE component_id = ? ORDER BY id', (component_id,))
    ]


def keep_decisions(db, component_id, before, after):
    """Move what projects decided about the companions of a part to the same companions with their new IDs.

    The same means everything alike, or else everything but the part it names, which a file can name while the
    inventory has let it go because that part is not there.
    """
    moved, left = {}, list(after)
    for ignored in ((), ('part_id',)):
        for old, what in before:
            if str(old) in moved:
                continue
            alike = [what | dict.fromkeys(ignored) == other | dict.fromkeys(ignored) for _new, other in left]
            if True in alike:
                new, _other = left.pop(alike.index(True))
                moved[str(old)] = str(new)
    lines = [row['id'] for row in db.execute('SELECT id FROM project_parts WHERE component_id = ?', (component_id,))]
    for table in ('skipped_companions', 'covered_companions'):
        for line in lines:
            for old, new in moved.items():
                db.execute(
                    f'UPDATE OR IGNORE {table} SET companion_key = ? WHERE line_id = ? AND companion_key = ?',
                    (new, line, old),
                )


def update_part(db, part, own, action, stock, has_files, note):
    component_id = own['id']
    theirs = part['component']
    if action == 'replace':
        columns = {
            column: value for column, value in theirs.items() if column not in ('id', 'quantity') and column in own
        }
        if columns:
            db.execute(
                f'UPDATE components SET {", ".join(f"{column} = ?" for column in columns)} WHERE id = ?',
                [*columns.values(), component_id],
            )
        present = part.get('present', DATA_TABLES)
        # What a file from before a table existed lacks stays as it is.
        tables = [
            table
            for table in (*DETAIL_TABLES, *(FILE_TABLES if has_files else ()))
            if table not in DATA_TABLES or table in present
        ]
        before = companion_ids(db, component_id)
        for table in reversed(tables):
            db.execute(f'DELETE FROM {table} WHERE component_id = ?', (component_id,))
        for table in tables:
            insert_rows(db, table, component_id, part['tables'][table])
        keep_decisions(db, component_id, before, companion_ids(db, component_id))
    elif action == 'data':
        # The datasheet values, companions, pin table and power profile of the file. The rest of the part stays.
        before = companion_ids(db, component_id)
        for table in part.get('present', DATA_TABLES):
            db.execute(f'DELETE FROM {table} WHERE component_id = ?', (component_id,))
            insert_rows(db, table, component_id, part['tables'][table])
        keep_decisions(db, component_id, before, companion_ids(db, component_id))
    else:
        # Keep what is there, and add only what the part lacks.
        mine = own_tables(component_id)
        have = {row['name'] for row in mine['part_values']}
        insert_rows(
            db, 'part_values', component_id, [row for row in part['tables']['part_values'] if row['name'] not in have]
        )
        have = {row['tag'].casefold() for row in mine['part_tags']}
        new = [row for row in part['tables']['part_tags'] if row['tag'].casefold() not in have]
        # With more, the tags of the part could no longer be changed.
        insert_rows(db, 'part_tags', component_id, new[: max(MAX_TAGS - len(have), 0)])
        for table in ('part_companions', 'part_pins', 'part_profiles', 'component_datasheet', 'part_files'):
            if not mine[table]:
                insert_rows(db, table, component_id, part['tables'][table])
        sources = {row['source'].casefold() for row in mine['cad_sources']}
        new = [row for row in part['tables']['cad_sources'] if str(row.get('source', '')).casefold() not in sources]
        names = {str(row.get('source', '')).casefold() for row in new}
        has_used = any(row['is_used'] for row in mine['cad_sources'])
        insert_rows(
            db,
            'cad_sources',
            component_id,
            [{**row, 'is_used': 0 if has_used else row.get('is_used', 0)} for row in new],
        )
        for table in ('component_cad', 'component_placement', 'symbol_pins'):
            insert_rows(
                db,
                table,
                component_id,
                [row for row in part['tables'][table] if str(row.get('source', '')).casefold() in names],
            )
    quantity = {'add': own['quantity'] + theirs['quantity'], 'keep': own['quantity'], 'replace': theirs['quantity']}[
        stock
    ]
    if quantity > MAX_STOCK:
        raise ExchangeError(f'{component_id} would have more than {MAX_STOCK:,} pieces.')
    if quantity != own['quantity']:
        db.execute('UPDATE components SET quantity = ? WHERE id = ?', (quantity, component_id))
        record_change(db, component_id, quantity - own['quantity'], quantity, 'import', note)
