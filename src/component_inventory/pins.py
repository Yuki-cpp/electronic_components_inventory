"""The pin plan of a project: what each pin of its chips does, and what is wrong with that.

The pins come from the symbol that the part uses, with what the pin table of the part adds to them, or from the pin
table alone when the part has no symbol. The plan only holds pin numbers, so it stays when the symbol changes.
"""

from .database import get_db
from .kicad import KicadError
from .kicad_preview import draw, read_pins
from .part_pins import as_symbol_pin, load_pins, with_table
from .parts import find_components
from .symbol_pins import PinError, edit_symbol, find_number, load_edits

MAX_FUNCTION = 60
MAX_FUNCTIONS = 10
MAX_PIN = 40
# Resistors and the like have nothing to plan.
CHIP_TYPE = 'Others'


def list_chips(project_id):
    """Return the parts of a project whose pins can be planned, those with the most pins first."""
    components = {component['id']: component for component in find_components({})[0]}
    lines = get_db().execute(
        'SELECT * FROM project_parts WHERE project_id = ? AND component_id IS NOT NULL ORDER BY id', (project_id,)
    )
    chips = []
    for line in lines.fetchall():
        component = components.get(line['component_id'])
        saved = load_plan(line['id'])
        if component is None or (component['component_type'] != CHIP_TYPE and not saved):
            continue
        pins, problem = symbol_pins(line['component_id'])
        plans = [check_plan(pins, saved.get(piece, {})) for piece in pieces_of(line, saved)]
        chips.append(
            {
                'line_id': line['id'],
                'part_number': component['id'],
                'description': component['description'],
                'note': line['note'],
                'pieces': line['quantity'],
                'has_symbol': 'symbol' in component['cad'],
                'has_pin_table': bool(load_pins(line['component_id'])),
                'problem': problem,
                'pins': len(pins),
                'pins_with_options': sum(1 for pin in pins if pin['can_be']),
                'planned': sum(len(plan) for piece, plan in saved.items() if piece <= line['quantity']),
                'warnings': sum(1 for found in plans for row in found if row['is_warning']),
            }
        )
    return sorted(chips, key=lambda chip: (-chip['pins'], chip['line_id']))


def pieces_of(line, saved):
    """Return the pieces with a plan. Those that the project no longer has keep theirs, but it does not count."""
    return [piece for piece in saved if piece <= line['quantity']]


def show_chip(line, piece):
    """Return the drawing of a chip with its pins, what each does, and what to check."""
    pins, problem = symbol_pins(line['component_id'])
    plan = load_plan(line['id']).get(piece, {})
    known = {pin['number'] for pin in pins}
    # A pin that the symbol does not have is still shown, so that its functions can be moved.
    others = [
        {'number': number, 'name': saved['name'], 'type': '', 'can_be': [], 'places': [], 'is_missing': True}
        for number, saved in plan.items()
        if number not in known
    ]
    content = symbol_of(line['component_id']) if pins else None
    if content is not None and not any(pin['places'] for pin in pins):
        # The pins come from the table, because the symbol cannot be used.
        content = None
    return {
        'line_id': line['id'],
        'part_number': line['component_id'] or line['part_number'],
        'piece': piece,
        'pieces': line['quantity'],
        'problem': problem,
        'views': draw('symbol', content)['views'] if content else [],
        'pins': [
            {**pin, 'functions': plan.get(pin['number'], {}).get('functions', [])}
            for pin in [*({**pin, 'is_missing': False} for pin in pins), *others]
        ],
        'checks': check_plan(pins, plan),
    }


def symbol_of(component_id):
    row = (
        get_db()
        .execute(
            """SELECT source, content FROM component_cad JOIN cad_sources USING (component_id, source)
            WHERE component_id = ? AND kind = 'symbol' AND is_used = 1""",
            (component_id,),
        )
        .fetchone()
    )
    return row and edit_symbol(row['content'], load_edits(component_id, row['source']))


def symbol_pins(component_id):
    """Return the pins of a part, from its symbol and its pin table, and why there are none."""
    content = symbol_of(component_id)
    table = load_pins(component_id)
    if content is None:
        return [as_symbol_pin(row) for row in table], ''
    try:
        # A symbol that cannot be drawn is of no use here either.
        draw('symbol', content)
        pins = read_pins(content)
    except KicadError as error:
        if table:
            return [as_symbol_pin(row) for row in table], ''
        return [], f'The symbol cannot be used: {error}'
    if not pins and table:
        return [as_symbol_pin(row) for row in table], ''
    return with_table(pins, table), '' if pins else 'The symbol has no pins with a number.'


def load_plan(line_id):
    """Return {piece: {pin number: {'name', 'functions'}}}. The name is the one that the pin had when it was planned."""
    plan = {}
    for row in get_db().execute('SELECT * FROM project_pins WHERE line_id = ? ORDER BY piece, rowid', (line_id,)):
        pin = plan.setdefault(row['piece'], {}).setdefault(row['pin'], {'name': row['pin_name'], 'functions': []})
        pin['functions'].append(row['function'])
    return plan


def save_pins(db, line, piece, rows):
    """Set the functions of some pins, given as [(number or name, functions)]. The others keep theirs."""
    if not 1 <= piece <= line['quantity']:
        raise PinError(f'The project has {line["quantity"]:,} of this part.')
    pins, problem = symbol_pins(line['component_id'])
    plan = load_plan(line['id']).get(piece, {})
    for wanted, functions in rows:
        number, name = find_pin(pins, wanted, plan, problem)
        clean = {}
        for function in functions:
            function = ' '.join(function.split())
            if len(function) > MAX_FUNCTION:
                raise PinError(f'A function can have at most {MAX_FUNCTION} characters.')
            if function:
                clean.setdefault(function.casefold(), function)
        if len(clean) > MAX_FUNCTIONS:
            raise PinError(f'A pin can have at most {MAX_FUNCTIONS} functions.')
        db.execute('DELETE FROM project_pins WHERE line_id = ? AND piece = ? AND pin = ?', (line['id'], piece, number))
        db.executemany(
            'INSERT INTO project_pins (line_id, piece, pin, pin_name, function) VALUES (?, ?, ?, ?, ?)',
            [(line['id'], piece, number, name, function) for function in clean.values()],
        )


def find_pin(pins, wanted, plan, problem):
    """Return the number and name of a pin, given by its number or, if only one pin has it, by its name."""
    names = {pin['number']: pin['name'] for pin in pins}
    if wanted not in names and wanted in plan:
        return wanted, plan[wanted]['name']
    if not pins:
        raise PinError(problem or 'This part has no symbol and no pin table yet, so its pins are not known.')
    number = find_number(pins, wanted)
    return number, names[number]


def restore_plan(db, line_id, rows):
    """Bring back the plan of a part that was removed, as Undo sends it."""
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('piece'), int) or not 1 <= row['piece'] <= 100_000:
            continue
        texts = [row.get(key) for key in ('pin', 'pin_name', 'function')]
        if all(isinstance(text, str) and len(text) <= 200 for text in texts) and texts[0] and texts[2]:
            db.execute(
                'INSERT OR IGNORE INTO project_pins (line_id, piece, pin, pin_name, function) VALUES (?, ?, ?, ?, ?)',
                (line_id, row['piece'], *texts),
            )


def saved_rows(line_id):
    """Return the plan of a part as restore_plan takes it."""
    rows = get_db().execute(
        'SELECT piece, pin, pin_name, function FROM project_pins WHERE line_id = ? ORDER BY rowid', (line_id,)
    )
    return [dict(row) for row in rows]


def call_pin(number, name):
    return f'{name} (pin {number})' if name and name != number else f'Pin {number}'


def check_plan(pins, plan):
    """Return what to check, as [{'pins', 'text', 'is_warning'}]. What is only worth knowing is not a warning."""
    found = []
    by_number = {pin['number']: pin for pin in pins}
    # Which pins can do what, for the functions that the symbol names.
    able = {}
    for pin in pins:
        for function in pin['can_be']:
            able.setdefault(function.casefold(), []).append(pin)
    users = {}

    def add(numbers, text, is_warning=True):
        found.append({'pins': numbers, 'text': text, 'is_warning': is_warning})

    for number, saved in plan.items():
        pin, functions = by_number.get(number), saved['functions']
        for function in functions:
            users.setdefault(function.casefold(), []).append((number, function))
        called = call_pin(number, pin['name'] if pin else saved['name'])
        if len(functions) > 1:
            add([number], f'{called} is used {count_times(len(functions))}: {", ".join(functions)}.')
        if not pins:
            continue
        if pin is None:
            add([number], f'{called} is not a pin of the part any more.')
            continue
        if saved['name'] != pin['name'] and saved['name']:
            add(
                [number],
                f'Pin {number} was {saved["name"]} when you planned it, and is {pin["name"] or "unnamed"} now.',
            )
        if pin['type'] == 'no_connect':
            add([number], f'{called} must not be connected.')
        for function in functions:
            others = able.get(function.casefold())
            if others and pin not in others:
                names = ', '.join(other['name'] or other['number'] for other in others[:6])
                add([number], f'{called} cannot be {function}. Only {names} can.')
    for uses in users.values():
        numbers = [number for number, _function in uses]
        is_supply = all(by_number.get(number, {}).get('type', '').startswith('power') for number in numbers)
        if len(uses) > 1 and not is_supply:
            add(numbers, f'{uses[0][1]} is on {len(uses)} pins: {", ".join(numbers)}.', is_warning=False)
    return sorted(found, key=lambda row: not row['is_warning'])


def count_times(count):
    return 'twice' if count == 2 else f'{count} times'
