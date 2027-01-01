"""Projects: what they need, whether the stock is enough for them, and building them."""

import csv
import json
import re
from collections import Counter
from datetime import UTC, datetime

from .database import get_db
from .forms import MAX_STOCK
from .parts import NUMBER_FIELDS, find_by_part_number, find_components
from .refill import add_missing
from .stock_history import MAX_NOTE, change_stock, record_change, write_time
from .substitutes import find_replacements
from .values import read_value, split_search

STATUSES = {'idea': 'Idea', 'building': 'Building', 'done': 'Done'}
MAX_UNITS = 10_000
MAX_QUANTITY = 100_000
# Deleted projects that can be brought back.
MAX_DELETED = 10
MAX_SUBSTITUTES = 3
MAX_LINES = 500
MAX_MATCHES = 10
# How deep projects can be inside each other. They cannot be so in a circle, so this only stops damaged data.
MAX_DEPTH = 10
# What the columns of a parts list are called, in lower case and without punctuation.
COLUMNS = {
    'part_number': (
        *NUMBER_FIELDS,
        'manufacturer part',
        'manufacturer part no',
        'manufacturer pn',
        'mfr part number',
        'mfr part',
        'mfg part number',
        'mfg part',
        'part number',
        'part no',
        'partnumber',
        'part',
        'pn',
    ),
    'value': ('value', 'comment', 'val'),
    'quantity': ('quantity', 'qty', 'qnty', 'count', 'amount', 'pcs', 'pieces', 'quantity per pcb', 'qty per unit'),
    'note': ('reference', 'references', 'reference designator', 'reference designators', 'designator', 'designators')
    + ('ref', 'refs', 'refdes', 'note'),
    'description': ('description', 'desc'),
}
# A number at the end of a line that is one of these, or starts with 0, is a size and not a quantity.
SIZES = ('1206', '1210', '1806', '1812', '2010', '2220', '2512')
QUANTITY = re.compile(r'[1-9]\d*')
QUANTITY_FIRST = re.compile(r'([1-9]\d*)\s*(?:pcs\b\.?|[x×*](?=\s)|(?=\s))\s*(.+)', re.IGNORECASE)
QUANTITY_LAST = re.compile(r'(.+?)\s+[x×*]\s*([1-9]\d*)|(\S+)\s+([1-9]\d*)', re.IGNORECASE)


class StockError(Exception):
    """A build that the stock does not allow, with a message meant for the user."""


def get_project(project_id):
    row = get_db().execute('SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL', (project_id,)).fetchone()
    return {**dict(row), 'links': json.loads(row['links'])} if row else None


def touch(db, project_id):
    """Remember that a project was changed just now. The latest one comes first in the list."""
    db.execute('UPDATE projects SET changed_at = ? WHERE id = ?', (write_time(datetime.now(UTC)), project_id))


def list_projects():
    """Return the projects, last changed first, with what their cards show."""
    db = get_db()
    stock = {row['id']: row['quantity'] for row in db.execute('SELECT id, quantity FROM components')}
    lines = load_lines()
    covers = dict(
        db.execute(
            "SELECT project_id, MIN(id) FROM project_files WHERE photo_type != '' GROUP BY project_id"
        ).fetchall()
    )
    built = dict(
        db.execute(
            'SELECT project_id, SUM(units) FROM project_builds WHERE is_undone = 0 GROUP BY project_id'
        ).fetchall()
    )
    return [
        {
            **{key: row[key] for key in ('id', 'name', 'description', 'status', 'changed_at')},
            'parts': len(lines.get(row['id'], ())),
            'buildable': count_buildable(lines.get(row['id'], ()), stock, lines),
            'built': built.get(row['id'], 0),
            'cover': covers.get(row['id']),
        }
        for row in db.execute('SELECT * FROM projects WHERE deleted_at IS NULL ORDER BY changed_at DESC, id DESC')
    ]


def count_buildable(lines, stock, everything):
    """Return for how many units the stock is enough, or None for a project without parts.

    everything has the lines of all projects, because one can use another.
    """
    needed = Counter()

    def add(lines, units, depth=0):
        for line in lines:
            if line['module_id'] and depth < MAX_DEPTH:
                add(everything.get(line['module_id'], ()), units * line['quantity'], depth + 1)
            else:
                needed[line['component_id']] += units * line['quantity']

    add(lines, 1)
    # Parts that are not in the inventory are all under None, and there is no stock of them.
    return min((min(stock.get(part, 0) // count, MAX_UNITS) for part, count in needed.items()), default=None)


def load_lines():
    """Return the lines of all projects by the project's ID."""
    lines = {}
    for row in get_db().execute(
        """SELECT project_parts.*, projects.name AS module_name, projects.description AS module_description
        FROM project_parts LEFT JOIN projects ON projects.id = module_id ORDER BY project_parts.id"""
    ):
        lines.setdefault(row['project_id'], []).append(row)
    return lines


def list_lines(project_id, units):
    """Return the parts of a project, with how many are needed for the units and how many of them are missing.

    A part that is on several lines is used up from the first to the last. A project that is used as a part has its own
    parts under parts, and missing is how many of those are short.
    """
    everything = find_components({})[0]
    components = {component['id']: component for component in everything}
    all_lines = load_lines()
    in_use = Counter()
    left = {key: component['quantity'] for key, component in components.items()}

    def count_uses(project_id, units, depth=0):
        for row in all_lines.get(project_id, ()):
            if row['module_id'] and depth < MAX_DEPTH:
                count_uses(row['module_id'], units * row['quantity'], depth + 1)
            else:
                in_use[row['component_id']] += units * row['quantity']

    def describe(row, units, depth):
        needed = row['quantity'] * units
        line = {
            'id': row['id'],
            'component': None,
            'module': None,
            'part_number': row['part_number'],
            'description': row['description'],
            'note': row['note'],
            'quantity': row['quantity'],
            'needed': needed,
            'missing': needed,
            'substitutes': [],
            'parts': [],
        }
        if row['module_id'] and depth < MAX_DEPTH:
            parts = [describe(other, needed, depth + 1) for other in all_lines.get(row['module_id'], ())]
            parts = all_parts(parts)
            return line | {
                'module': {'id': row['module_id'], 'name': row['module_name']},
                'part_number': row['module_name'],
                'description': row['module_description'],
                'missing': sum(1 for part in parts if part['missing']),
                'parts': parts,
            }
        component = components.get(row['component_id'])
        if not component:
            return line
        found = min(needed, left[component['id']])
        left[component['id']] -= found
        if found < needed:
            # Only those that solve it, after what the project needs of them anyway.
            line['substitutes'] = [
                other
                for other in find_replacements(component, everything)
                if other['quantity'] - in_use[other['id']] >= needed
            ][:MAX_SUBSTITUTES]
        return line | {
            'component': component,
            'part_number': component['id'],
            'description': component['description'],
            'missing': needed - found,
        }

    count_uses(project_id, units)
    return [describe(row, units, 0) for row in all_lines.get(project_id, ())]


def all_parts(lines):
    """Return the lines with the parts of the projects among them in the place of those projects."""
    return [part for line in lines for part in (line['parts'] if line['module'] else [line])]


def uses_project(project_id, wanted):
    """Tell whether a project is the wanted one, or uses it directly or through others."""
    all_lines, seen, waiting = load_lines(), set(), [project_id]
    while waiting:
        current = waiting.pop()
        if current == wanted:
            return True
        if current not in seen:
            seen.add(current)
            waiting += [row['module_id'] for row in all_lines.get(current, ()) if row['module_id']]
    return False


def list_users_of(project_id):
    """Return the names of the projects that use this one as a part."""
    rows = get_db().execute(
        """SELECT DISTINCT name FROM project_parts JOIN projects ON projects.id = project_id
        WHERE module_id = ? AND deleted_at IS NULL ORDER BY name""",
        (project_id,),
    )
    return [row['name'] for row in rows]


def refill_missing(lines):
    """Put on the refill list what the lines lack and is not on order yet. Return how many parts those are."""
    missing = Counter()
    parts = {}
    for line in all_parts(lines):
        key = (line['component'] is not None, line['part_number'].casefold())
        missing[key] += line['missing']
        parts.setdefault(key, line)
    count = 0
    for key, line in parts.items():
        component = line['component']
        mark = component and component['on_order']
        quantity = missing[key] - (mark['quantity'] if mark else 0)
        if quantity <= 0:
            continue
        if component:
            add_missing(quantity, component_id=component['id'])
        else:
            add_missing(quantity, part_number=line['part_number'], description=line['description'])
        count += 1
    return count


def find_line(db, project_id, component_id, part_number, module_id, has_free=False):
    """Return the line that has this part, or this other project, already. Of several, it is the first, or with has_free
    the first with pieces that are in no block."""
    order = (
        'quantity > (SELECT COALESCE(SUM(quantity), 0) FROM block_parts WHERE line_id = project_parts.id) DESC, '
        if has_free
        else ''
    )
    return db.execute(
        f"""SELECT id, note, quantity FROM project_parts WHERE project_id = ? AND module_id IS ?
        AND (component_id = ? OR module_id IS NOT NULL
            OR (component_id IS NULL AND ? IS NULL AND part_number = ? COLLATE NOCASE))
        ORDER BY {order}id LIMIT 1""",
        (project_id, module_id, component_id, component_id, part_number),
    ).fetchone()


def add_line(db, project_id, component, part_number, description, note, quantity, module=None):
    """Add a part, or another project, to a project. If the project lists it already, its quantity goes up."""
    module_id = module['id'] if module else None
    if module:
        part_number, description = module['name'], module['description']
    component_id = component['id'] if component else None
    known = find_line(db, project_id, component_id, part_number, module_id)
    if known:
        notes = dict.fromkeys(text for text in (known['note'], note) if text)
        db.execute(
            'UPDATE project_parts SET quantity = ?, note = ? WHERE id = ?',
            (min(known['quantity'] + quantity, MAX_QUANTITY), ', '.join(notes)[:MAX_NOTE], known['id']),
        )
        return known['id']
    return insert_line(db, project_id, component, part_number, description, note, quantity, module)


def insert_line(db, project_id, component, part_number, description, note='', quantity=1, module=None):
    """Add a line to a project, also when it lists the same part already. Each regulator needs a line of its own."""
    if module:
        part_number, description = module['name'], module['description']
    elif component:
        part_number, description = component['id'], component['description']
    return db.execute(
        """INSERT INTO project_parts (project_id, component_id, module_id, part_number, description, note, quantity)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            project_id,
            component['id'] if component else None,
            module['id'] if module else None,
            part_number,
            description,
            note,
            quantity,
        ),
    ).lastrowid


def list_builds(project_id):
    """Return the builds of a project with what they took, newest first."""
    db = get_db()
    parts = {}
    for row in db.execute(
        """SELECT build_parts.* FROM build_parts JOIN project_builds ON project_builds.id = build_id
        WHERE project_id = ? ORDER BY build_parts.id""",
        (project_id,),
    ):
        parts.setdefault(row['build_id'], []).append(
            {'part_number': row['component_id'] or row['part_number'], 'quantity': row['quantity']}
        )
    return [
        {
            **{key: row[key] for key in ('id', 'built_at', 'units', 'note')},
            'is_undone': bool(row['is_undone']),
            'parts': parts.get(row['id'], []),
        }
        for row in db.execute('SELECT * FROM project_builds WHERE project_id = ? ORDER BY id DESC', (project_id,))
    ]


def build(db, project, units, note, taken):
    """Take the parts, given as {component ID: quantity}, from the stock. Return the ID of the build.

    Runs in a transaction of the caller, who undoes everything after a StockError.
    """
    build_id = db.execute(
        'INSERT INTO project_builds (project_id, built_at, units, note) VALUES (?, ?, ?, ?)',
        (project['id'], write_time(datetime.now(UTC)), units, note),
    ).lastrowid
    reason = f'{project["name"]}, {units:,} unit{"" if units == 1 else "s"}'
    for component_id, quantity in taken.items():
        stock = change_stock(db, component_id, -quantity)
        if stock is None:
            raise StockError(f'There are no longer {quantity:,} of {component_id} in stock. Nothing was taken.')
        change_id = record_change(db, component_id, -quantity, stock, 'build', reason)
        db.execute(
            'INSERT INTO build_parts (build_id, component_id, part_number, quantity, change_id) VALUES (?, ?, ?, ?, ?)',
            (build_id, component_id, component_id, quantity, change_id),
        )
    return build_id


def undo_build(db, build_id):
    """Put back what a build took. Return the numbers of the parts that are no longer in the inventory."""
    gone = []
    for row in db.execute('SELECT * FROM build_parts WHERE build_id = ? ORDER BY id', (build_id,)).fetchall():
        if row['component_id'] is None:
            gone.append(row['part_number'])
            continue
        stock = change_stock(db, row['component_id'], row['quantity'])
        if stock is None:
            raise StockError(f'The stock of {row["component_id"]} cannot be more than {MAX_STOCK:,}.')
        change = db.execute('SELECT note FROM stock_changes WHERE id = ?', (row['change_id'],)).fetchone()
        db.execute('UPDATE stock_changes SET is_undone = 1 WHERE id = ?', (row['change_id'],))
        record_change(db, row['component_id'], row['quantity'], stock, 'undo', change['note'] if change else '')
    db.execute('UPDATE project_builds SET is_undone = 1 WHERE id = ?', (build_id,))
    return gone


def read_list(text):
    """Return the parts in a pasted list as dictionaries: from a spreadsheet, a CSV file or typed by hand."""
    rows = [line.strip(' ') for line in text.splitlines() if line.strip()]
    if not rows:
        return []
    separator = next((mark for mark in '\t;,' if sum(mark in row for row in rows) * 2 > len(rows)), None)
    if separator is None:
        return [read_typed(row) for row in rows]
    cells = [[cell.strip() for cell in row] for row in csv.reader(rows, delimiter=separator, skipinitialspace=True)]
    columns = read_header(cells[0])
    found = [read_columns(row, columns) for row in cells[1:]] if columns else [read_cells(row) for row in cells]
    return [row for row in found if row['part_number']]


def read_header(cells):
    """Return the position of each column that the first row names, or {} if it is not a header."""
    names = [' '.join(re.sub(r'[^a-z0-9 ]+', ' ', cell.casefold()).split()) for cell in cells]
    columns = {}
    for column, known in COLUMNS.items():
        # The names are in order of how sure they are.
        position = next((names.index(name) for name in known if name in names), None)
        if position is not None:
            columns[column] = position
    return columns if 'part_number' in columns or 'value' in columns else {}


def read_columns(cells, columns):
    def cell(column):
        position = columns.get(column)
        return cells[position] if position is not None and position < len(cells) else ''

    quantity = re.sub(r'\.0+$|[\s,]', '', cell('quantity'))
    return {
        'part_number': cell('part_number') or cell('value'),
        'description': cell('description') or (cell('value') if cell('part_number') else ''),
        'note': cell('note'),
        'quantity': int(quantity) if QUANTITY.fullmatch(quantity) else 1,
    }


def read_cells(cells):
    """Read a row without a header. A whole number is the quantity, and the first other text is the part."""
    filled = [cell for cell in cells if cell]
    if not filled:
        return {'part_number': '', 'description': '', 'note': '', 'quantity': 1}
    # Some part numbers are whole numbers too, but larger ones.
    numbers = [cell for cell in filled if QUANTITY.fullmatch(cell)]
    if not numbers or len(filled) == 1:
        return {**read_typed(filled[0]), 'description': ' '.join(filled[1:])}
    quantity = min(numbers, key=int)
    filled.remove(quantity)
    return {'part_number': filled[0], 'description': ' '.join(filled[1:]), 'note': '', 'quantity': int(quantity)}


def read_typed(line):
    """Read a line such as "4x SS14", "SS14 x4" or "2 100nF 0402"."""
    part_number, quantity = line, 1
    words = split_search(line)
    # "100 nF" is a value, not 100 pieces of something.
    is_value = bool(words) and bool(read_value(words[0])) and not line.startswith(words[0])
    if (match := QUANTITY_FIRST.fullmatch(line)) and not is_value:
        quantity, part_number = int(match[1]), match[2]
    elif match := QUANTITY_LAST.fullmatch(line):
        number = match[2] or match[4]
        if match[2] or number not in SIZES:
            quantity, part_number = int(number), match[1] or match[3]
    return {'part_number': part_number.strip(), 'description': '', 'note': '', 'quantity': quantity}


def match_parts(rows):
    """Add to each row the parts of the inventory it can mean, best first, and whether its number is exactly that."""
    components = find_components({})[0]
    matched = []
    for row in rows:
        found = find_by_part_number(components, row['part_number'])
        is_exact = bool(found)
        if not found:
            # "10k 0603" says what is wanted, if not which part.
            found = sorted(find_components({'q': row['part_number']})[0], key=lambda part: -part['quantity'])
        matches = [{key: part[key] for key in ('id', 'description', 'quantity')} for part in found[:MAX_MATCHES]]
        matched.append({**row, 'matches': matches, 'is_exact': is_exact})
    return matched


def list_projects_with(component_id):
    """Return the projects that use a part, with how many of it one unit needs."""
    return [
        dict(row)
        for row in get_db().execute(
            """SELECT projects.id, name, status, SUM(quantity) AS quantity
            FROM project_parts JOIN projects ON projects.id = project_id
            WHERE component_id = ? AND deleted_at IS NULL GROUP BY projects.id ORDER BY changed_at DESC""",
            (component_id,),
        )
    ]
