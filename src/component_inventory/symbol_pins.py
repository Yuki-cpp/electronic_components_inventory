"""What the user or an agent changed about the pins of a symbol: their names, their types and what else they can be.

The file of the symbol stays as it was. The changes are put in whenever it is read, so that they survive when the file
is fetched again, and can be taken back. Nothing that is drawn can be changed, except for the names.
"""

import json

from .cad_sources import read_files
from .database import get_db
from .kicad import KicadError, children, dump, parse, quote, unquote
from .kicad_preview import draw, plain_text, read_pins

PIN_TYPES = {
    'input': 'Input',
    'output': 'Output',
    'bidirectional': 'Input and output',
    'tri_state': 'Tri-state',
    'passive': 'Passive',
    'power_in': 'Power input',
    'power_out': 'Power output',
    'open_collector': 'Open collector',
    'open_emitter': 'Open emitter',
    'free': 'Free',
    'unspecified': 'Unspecified',
    'no_connect': 'Not connected',
}
# The pin planner takes functions of the same length.
MAX_LENGTH = 60
MAX_FUNCTIONS = 60
# What can be changed about a pin.
FIELDS = ('name', 'type', 'functions')


class PinError(Exception):
    """A change that cannot be saved, with a message meant for the user."""


def load_edits(component_id, source):
    """Return {pin number: {'old_name', 'name', 'type', 'functions', 'agent', 'agent_fields'}}.

    A name, type or list of functions that is None is as in the file.
    """
    rows = get_db().execute('SELECT * FROM symbol_pins WHERE component_id = ? AND source = ?', (component_id, source))
    return {
        row['pin']: {
            **{key: row[key] for key in ('old_name', 'name', 'type', 'agent')},
            'functions': None if row['functions'] is None else json.loads(row['functions']),
            'agent_fields': row['agent_fields'].split(),
        }
        for row in rows
    }


def read_edited_files(component_id, source=None):
    """Return the files as cad_sources does, with the changes of the pins in the symbol."""
    files = read_files(component_id, source)
    if 'symbol' in files:
        filename, content = files['symbol']
        files['symbol'] = (filename, edit_symbol(content, load_edits(component_id, source or used_name(component_id))))
    return files


def used_name(component_id):
    row = get_db().execute('SELECT source FROM cad_sources WHERE component_id = ? AND is_used = 1', (component_id,))
    found = row.fetchone()
    return found and found['source']


def edit_symbol(content, edits):
    """Return a symbol library with these changes. Pins that have another name by now are left alone."""
    if not edits:
        return content
    try:
        root = parse(content)
        for symbol in children(root, 'symbol'):
            for part in (symbol, *children(symbol, 'symbol')):
                for index, item in enumerate(part):
                    if isinstance(item, list) and item[:1] == ['pin']:
                        number, name = key_of(item)
                        edit = edits.get(number)
                        if edit and edit['old_name'] == name:
                            part[index] = edit_pin(item, edit)
    except (KicadError, IndexError, TypeError, AttributeError):
        # Whoever reads it next says what is wrong with it.
        return content
    return dump(root).encode() + b'\n'


def key_of(pin):
    number, name = (children(pin, tag) for tag in ('number', 'name'))
    name = plain_text(unquote(name[0][1])) if name else ''
    return unquote(number[0][1]) if number else '', '' if name == '~' else name


def edit_pin(pin, edit):
    pin = list(pin)
    if edit['type'] is not None:
        pin[1] = edit['type']
    if edit['name'] is not None:
        # KiCad writes a pin without a name as ~.
        name = quote(edit['name'] or '~')
        index = next((at for at, item in enumerate(pin) if isinstance(item, list) and item[:1] == ['name']), None)
        if index is None:
            number = next(at for at, item in enumerate(pin) if isinstance(item, list) and item[:1] == ['number'])
            pin.insert(number, ['name', name, ['effects', ['font', ['size', '1.27', '1.27']]]])
        else:
            pin[index] = ['name', name, *pin[index][2:]]
    if edit['functions'] is not None:
        known = {plain_text(unquote(item[1])): item for item in children(pin, 'alternate')}
        pin = [item for item in pin if not (isinstance(item, list) and item[:1] == ['alternate'])]
        # Those of the file keep their own type and look. The others get the type of the pin.
        pin += [
            known.get(plain_text(function)) or ['alternate', quote(function), pin[1], 'line']
            for function in edit['functions']
        ]
    return pin


def show_symbol(component_id, source):
    """Return the drawing of a symbol and its pins, each with what it was in the file if that was changed."""
    _filename, content = read_files(component_id, source)['symbol']
    edits = load_edits(component_id, source)
    edited = edit_symbol(content, edits)
    before = {pin['number']: pin for pin in read_pins(content)}
    pins = []
    for pin in read_pins(edited):
        old, edit = before[pin['number']], edits.get(pin['number'])
        is_edited = bool(edit) and edit['old_name'] == old['name']
        pins.append(
            {
                **{key: pin[key] for key in ('number', 'name', 'type', 'can_be', 'alternates', 'places')},
                'original': {key: old[key] for key in ('name', 'type', 'alternates')} if is_edited else None,
                'agent': edit['agent'] if is_edited else '',
            }
        )
    return {'source': source, 'views': draw('symbol', edited)['views'], 'pins': pins}


def save_symbol_pins(db, component_id, source, rows, agent=''):
    """Change pins, given as [{'pin', and any of 'name', 'type' and 'functions'}]. The rest stays as it is.

    An agent does not replace what the user typed or checked. Return that, as [{'pin', 'field'}].
    """
    content = read_files(component_id, source)['symbol'][1]
    edits = load_edits(component_id, source)
    original = {pin['number']: pin for pin in read_pins(content)}
    current = {pin['number']: pin for pin in read_pins(edit_symbol(content, edits))}
    kept, seen = [], set()
    for row in rows:
        number = find_number(current.values(), row['pin'])
        if number in seen:
            raise PinError(f'Pin {number} is in the list twice.')
        seen.add(number)
        pin, old, edit = current[number], original[number], edits.get(number)
        if edit is None or edit['old_name'] != old['name']:
            edit = dict.fromkeys(FIELDS) | {'agent': '', 'agent_fields': []}
        by_agent = set(edit['agent_fields'])
        for field in FIELDS:
            if field not in row:
                continue
            value = READERS[field](row[field], pin, old, edit)
            if value == edit[field]:
                # The user has seen what the agent filled in, and saves it.
                if not agent:
                    by_agent.discard(field)
                continue
            if agent and edit[field] is not None and field not in by_agent:
                kept.append({'pin': number, 'field': field})
                continue
            edit[field] = value
            by_agent = by_agent | {field} if agent and value is not None else by_agent - {field}
        db.execute(
            'DELETE FROM symbol_pins WHERE component_id = ? AND source = ? AND pin = ?', (component_id, source, number)
        )
        if any(edit[field] is not None for field in FIELDS):
            db.execute(
                """INSERT INTO symbol_pins
                (component_id, source, pin, old_name, name, type, functions, agent, agent_fields)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    *(component_id, source, number, old['name'], edit['name'], edit['type']),
                    None if edit['functions'] is None else json.dumps(edit['functions'], ensure_ascii=False),
                    (agent or edit['agent']) if by_agent else '',
                    ' '.join(sorted(by_agent)),
                ),
            )
    rename_in_plans(db, component_id, source, current.values())
    return kept


# Each returns what to save for a field, or None for what the file has. What was typed with a bar over it, such as
# ~{RESET}, is shown without the bar and comes back that way, and then keeps it.


def read_name(text, pin, old, edit):
    name = clean(text, 'name')
    if name == pin['name']:
        return edit['name']
    return None if name == old['name'] else name


def read_type(kind, _pin, old, _edit):
    if kind == old['type']:
        return None
    if kind not in PIN_TYPES:
        raise PinError(f'The type of a pin must be one of {", ".join(PIN_TYPES)}.')
    return kind


def read_functions(texts, _pin, old, edit):
    known = {plain_text(function): function for function in edit['functions'] or ()}
    functions = {}
    for text in texts:
        if function := clean(text, 'function'):
            functions.setdefault(plain_text(function).casefold(), known.get(function, function))
    if len(functions) > MAX_FUNCTIONS:
        raise PinError(f'A pin can have at most {MAX_FUNCTIONS} functions.')
    functions = list(functions.values())
    return None if functions == old['alternates'] else functions


READERS = {'name': read_name, 'type': read_type, 'functions': read_functions}


def mark_checked(db, component_id, source):
    """The user has compared what agents filled in with the datasheet."""
    db.execute(
        "UPDATE symbol_pins SET agent = '', agent_fields = '' WHERE component_id = ? AND source = ?",
        (component_id, source),
    )


def reset_symbol_pins(db, component_id, source, numbers=None):
    """Bring back what the file has, for some pins or for all."""
    content = read_files(component_id, source)['symbol'][1]
    before = read_pins(edit_symbol(content, load_edits(component_id, source)))
    if numbers is None:
        db.execute('DELETE FROM symbol_pins WHERE component_id = ? AND source = ?', (component_id, source))
    else:
        db.executemany(
            'DELETE FROM symbol_pins WHERE component_id = ? AND source = ? AND pin = ?',
            [(component_id, source, find_number(before, number)) for number in numbers],
        )
    rename_in_plans(db, component_id, source, before)


def rename_in_plans(db, component_id, source, before):
    """A plan warns when a pin has another name than before. That is for another symbol, and not for a new name here."""
    if used_name(component_id) != source:
        return
    content = read_files(component_id, source)['symbol'][1]
    names = {pin['number']: pin['name'] for pin in read_pins(edit_symbol(content, load_edits(component_id, source)))}
    db.executemany(
        """UPDATE project_pins SET pin_name = ? WHERE pin = ? AND pin_name = ?
        AND line_id IN (SELECT id FROM project_parts WHERE component_id = ?)""",
        [
            (names[pin['number']], pin['number'], pin['name'], component_id)
            for pin in before
            if names[pin['number']] != pin['name']
        ],
    )


def find_number(pins, wanted):
    """Return the number of a pin, given by its number or, if only one pin has it, by its name."""
    if any(pin['number'] == wanted for pin in pins):
        return wanted
    named = [pin['number'] for pin in pins if wanted and pin['name'].casefold() == wanted.casefold()]
    if len(named) > 1:
        raise PinError(f'{len(named)} pins are called {wanted}. Give the number of one: {", ".join(named)}.')
    if not named:
        raise PinError(f'The symbol has no pin {wanted}.')
    return named[0]


def clean(text, what):
    text = ' '.join(text.split())
    if len(text) > MAX_LENGTH:
        raise PinError(f'A {what} can have at most {MAX_LENGTH} characters.')
    return text


def is_edit(row):
    """Whether a row from a file of parts is one that could have been saved here."""
    texts = [row.get(key) for key in ('pin', 'old_name')]
    if not all(isinstance(text, str) for text in texts) or not texts[0]:
        return False
    if row.get('type') is not None and row['type'] not in PIN_TYPES:
        return False
    name, functions = row.get('name'), row.get('functions')
    if name is not None and not is_short(name):
        return False
    if functions is None:
        return True
    if not isinstance(functions, str):
        return False
    try:
        functions = json.loads(functions)
    except (ValueError, RecursionError):
        return False
    return isinstance(functions, list) and len(functions) <= MAX_FUNCTIONS and all(map(is_short, functions))


def is_short(text):
    return isinstance(text, str) and len(text) <= MAX_LENGTH and text == ' '.join(text.split())
