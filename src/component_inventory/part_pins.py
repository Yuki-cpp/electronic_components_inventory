"""The pin table of a part: its pins as the datasheet lists them, without a KiCad symbol.

Each pin number has one row: its name, its electrical type, what else it can be, its I/O structure, such as FT for a 5 V
tolerant pin, and a note. The pin planner uses the table when a part has no symbol, and adds the functions of the table
to those of the symbol when it has one. The table can also be put into the symbol, as changes of its pins.

Agents may fill it in. What they fill in has their name until the user has checked it, and they cannot change what the
user typed or checked.
"""

import json
import re
from datetime import UTC, datetime

from .database import get_db
from .kicad_preview import pin_functions
from .part_data import DataError, read_origin
from .stock_history import write_time
from .symbol_pins import MAX_FUNCTIONS as MAX_SYMBOL_FUNCTIONS
from .symbol_pins import PIN_TYPES, save_symbol_pins

MAX_PINS = 1000
MAX_PIN = 40
MAX_NAME = 60
MAX_FUNCTION = 60
MAX_FUNCTIONS = 60
MAX_STRUCTURE = 40
MAX_NOTE = 500
CONTROL = re.compile(r'[\x00-\x1f\x7f]')
# What the symbol says when it does not know, and which the pin table may then say instead.
VAGUE_TYPES = ('', 'unspecified', 'passive')
# What tells two rows for the same pin apart.
COMPARED = ('name', 'type', 'functions', 'structure', 'note')


def load_pins(component_id):
    """Return the rows of the table in their order, each with its functions as a list."""
    rows = get_db().execute('SELECT * FROM part_pins WHERE component_id = ? ORDER BY position', (component_id,))
    return [{**dict(row), 'functions': read_list(row['functions'])} for row in rows]


def read_list(text):
    if not isinstance(text, (str, bytes)):
        return []
    try:
        found = json.loads(text or '[]')
    except ValueError:
        return []
    return [item for item in found if isinstance(item, str)] if isinstance(found, list) else []


def describe_pins(component_id):
    """Return the table as the pages and agents show it."""
    rows = load_pins(component_id)
    return {
        'pins': [
            {
                **{key: row[key] for key in ('pin', 'name', 'type', 'functions', 'structure', 'note')},
                'agent': row['agent'],
                'source': row['source'],
                'page': row['page'],
                'is_checked': bool(row['is_checked']),
            }
            for row in rows
        ],
        'unchecked_by': sorted({row['agent'] for row in rows if not row['is_checked'] and row['agent']}),
    }


def clean(text, label, limit):
    text = ' '.join(str(text or '').split())
    if CONTROL.search(text):
        raise DataError(f'The {label} of a pin cannot have control characters.')
    if len(text) > limit:
        raise DataError(f'The {label} of a pin can have at most {limit} characters.')
    return text


def read_pin(row):
    """Return the columns of one pin from what was typed or sent, or raise DataError."""
    if not isinstance(row, dict):
        raise DataError('Each pin must be an object.')
    pin = clean(row.get('pin'), 'number', MAX_PIN)
    if not pin:
        raise DataError('Each pin needs its number, as the datasheet has it for this package.')
    kind = str(row.get('type') or '').strip()
    if kind and kind not in PIN_TYPES:
        raise DataError(f'Pin {pin}: the type must be one of {", ".join(PIN_TYPES)}.')
    functions = row.get('functions') or []
    if isinstance(functions, str):
        functions = re.split(r'[,;\n]', functions)
    if not isinstance(functions, list):
        raise DataError(f'Pin {pin}: the functions must be a list.')
    found = {}
    for function in functions:
        if function := clean(function, 'function', MAX_FUNCTION):
            if re.search(r'[,;]', function):
                raise DataError(f'Pin {pin}: a function cannot have a comma or a semicolon. Give each one on its own.')
            found.setdefault(function.casefold(), function)
    if len(found) > MAX_FUNCTIONS:
        raise DataError(f'Pin {pin} can have at most {MAX_FUNCTIONS} functions.')
    note = str(row.get('note') or '').replace('\r\n', '\n').strip()
    if CONTROL.search(note.replace('\n', ' ')):
        raise DataError(f'The note of pin {pin} cannot have control characters.')
    if len(note) > MAX_NOTE:
        raise DataError(f'The note of pin {pin} can have at most {MAX_NOTE} characters.')
    return {
        'pin': pin,
        'name': clean(row.get('name'), 'name', MAX_NAME),
        'type': kind,
        'functions': list(found.values()),
        'structure': clean(row.get('structure'), 'I/O structure', MAX_STRUCTURE),
        'note': note,
    }


def read_pins(rows):
    if not isinstance(rows, list):
        raise DataError('The pins must be a list.')
    if len(rows) > MAX_PINS:
        raise DataError(f'A part can have at most {MAX_PINS:,} pins.')
    found, seen = [], set()
    for row in rows:
        pin = read_pin(row)
        if pin['pin'].casefold() in seen:
            raise DataError(f'Pin {pin["pin"]} is in the list twice. Put everything about it in one row.')
        seen.add(pin['pin'].casefold())
        found.append(pin)
    return found


def insert(db, component_id, position, pin, agent='', source='', page=None):
    """Add a row. One that an agent filled in is unchecked."""
    db.execute(
        """INSERT INTO part_pins
        (component_id, pin, position, name, type, functions, structure, note, agent, source, page, is_checked,
        changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            *(component_id, pin['pin'], position, pin['name'], pin['type']),
            json.dumps(pin['functions'], ensure_ascii=False),
            *(pin['structure'], pin['note'], agent, source, page, 0 if agent else 1, write_time(datetime.now(UTC))),
        ),
    )


def save_user_pins(db, component_id, rows):
    """Replace the table with what the user typed.

    A pin becomes theirs once they change it. One that an agent filled in and they left as it was keeps the name of the
    agent and its place in the datasheet, so that they can still check it.
    """
    pins = read_pins(rows)
    old = {row['pin'].casefold(): row for row in load_pins(component_id)}
    db.execute('DELETE FROM part_pins WHERE component_id = ?', (component_id,))
    for position, pin in enumerate(pins):
        mine = old.get(pin['pin'].casefold())
        is_same = mine is not None and all(mine[key] == pin[key] for key in (*COMPARED, 'pin'))
        if is_same and not mine['is_checked'] and mine['agent']:
            insert(db, component_id, position, pin, mine['agent'], mine['source'], mine['page'])
        else:
            insert(db, component_id, position, pin)


def save_agent_pins(db, component_id, rows, agent, origin):
    """Save what an agent read in a datasheet, as a table of all pins.

    It replaces what agents filled in and nobody checked. Pins that the user typed or checked stay. Return their numbers
    where the agent sent something else.
    """
    pins = read_pins(rows)
    source, page = read_origin(origin)
    if not source:
        raise DataError('Say where in the datasheet the pins are, such as "Table 12, SO8N column", in source.')
    old = {row['pin'].casefold(): row for row in load_pins(component_id)}
    kept = []
    db.execute('DELETE FROM part_pins WHERE component_id = ? AND is_checked = 0', (component_id,))
    # New pins come after all the old ones.
    position = max((row['position'] for row in old.values()), default=-1)
    for pin in pins:
        mine = old.get(pin['pin'].casefold())
        if mine and mine['is_checked']:
            if any(mine[key] != pin[key] for key in COMPARED):
                kept.append(mine['pin'])
            continue
        if mine:
            insert(db, component_id, mine['position'], pin, agent, source, page)
        else:
            position += 1
            insert(db, component_id, position, pin, agent, source, page)
    renumber(db, component_id)
    return kept


def renumber(db, component_id):
    """Keep the positions of the rows one after the other, so that new ones come last."""
    rows = db.execute('SELECT pin FROM part_pins WHERE component_id = ? ORDER BY position, rowid', (component_id,))
    for position, row in enumerate(rows.fetchall()):
        db.execute(
            'UPDATE part_pins SET position = ? WHERE component_id = ? AND pin = ?', (position, component_id, row['pin'])
        )


def mark_checked(db, component_id):
    db.execute('UPDATE part_pins SET is_checked = 1 WHERE component_id = ?', (component_id,))


def as_symbol_pin(row):
    """Return a pin of the table as the pin planner takes the pins of a symbol."""
    return {
        'number': row['pin'],
        'name': row['name'],
        'type': row['type'],
        'can_be': pin_functions(row['name'], row['functions']),
        'alternates': row['functions'],
        'places': [],
    }


def better_type(symbol_type, table_type):
    """Return the type of the table if it says more than a vague one of the symbol, or else that of the symbol."""
    says_more = symbol_type in VAGUE_TYPES and table_type not in ('', 'unspecified')
    return table_type if says_more else symbol_type


def with_table(pins, table):
    """Add to the pins of a symbol what the table of the part says about the same pin numbers."""
    by_number = {row['pin'].casefold(): row for row in table}
    merged = []
    for pin in pins:
        row = by_number.get(pin['number'].casefold())
        if row is None:
            merged.append(pin)
            continue
        can_be = [*pin['can_be'], *pin_functions(row['name'], row['functions'])]
        kind = better_type(pin['type'], row['type'])
        merged.append({**pin, 'type': kind, 'can_be': [text for text in dict.fromkeys(can_be) if text != pin['name']]})
    return merged


def put_into_symbol(db, component_id, source, symbol_pins, edits, agent=''):
    """Give the pins of a symbol the functions of the table, and its type where the symbol's is vague.

    It goes by pin number. The drawing stays as it is, a name is only taken where the symbol has none, and the functions
    of the symbol stay, with those of the table added, up to the most that a pin can have. What the user changed in the
    symbol stays too. edits are the changes that still apply to the symbol. Return what happened, with what stayed as
    [{'pin', 'field'}] and the pins whose functions were cut.
    """
    table = {row['pin'].casefold(): row for row in load_pins(component_id)}
    if not table:
        raise DataError('This part has no pin table yet.')
    numbers = {pin['number'].casefold() for pin in symbol_pins}
    rows, kept, cut = [], [], []
    for pin in symbol_pins:
        row = table.get(pin['number'].casefold())
        if row is None:
            continue
        change = {}
        have = {name.casefold() for name in pin['alternates']}
        added = [name for name in row['functions'] if name.casefold() not in have and name != pin['name']]
        if added:
            functions = [*pin['alternates'], *added]
            if len(functions) > MAX_SYMBOL_FUNCTIONS:
                cut.append(pin['number'])
            change['functions'] = functions[:MAX_SYMBOL_FUNCTIONS]
        if (kind := better_type(pin['type'], row['type'])) != pin['type']:
            change['type'] = kind
        if row['name'] and not pin['name']:
            change['name'] = row['name']
        edit = edits.get(pin['number'])
        for field in list(change):
            # A change that the user made themselves stays.
            if edit and edit.get(field) is not None and field not in edit.get('agent_fields', []):
                kept.append({'pin': pin['number'], 'field': field})
                del change[field]
        if change:
            rows.append({'pin': pin['number'], **change})
    if rows:
        kept += save_symbol_pins(db, component_id, source, rows, agent)
    return {
        'changed': len(rows),
        'not_on_symbol': [row['pin'] for key, row in table.items() if key not in numbers],
        'not_in_table': [pin['number'] for pin in symbol_pins if pin['number'].casefold() not in table],
        'kept': kept,
        'cut': cut,
    }
