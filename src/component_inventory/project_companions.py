"""The parts that the parts of a project need around them, worked out for that project.

A companion can depend on where its part is: it may only be needed when a condition is true, such as a larger input
capacitor above 12 V, and its value can come from a formula, such as the resistor of an LED from the rail it is on. A
script can add companions too. Each one is matched with the stock, and with what the project lists already.
"""

from decimal import Decimal

from .database import get_db
from .part_data import (
    RATINGS,
    SHOWN_CHOICES,
    USUAL_TOLERANCE,
    VALUE_COLUMNS,
    companion_text,
    load_companions,
    search_for,
)
from .parts import find_components
from .profiles import evaluate_amount, evaluate_condition, number_text
from .project_power import evaluate_project

# How many of the column's units one of the formula's units is: ohms, farads and henries.
FACTORS = {'Resistors': Decimal(1), 'Capacitors': Decimal('1e12'), 'Inductors': Decimal('1e9')}
MAX_CHOICES = 3


def load_project_companions(project_id):
    rows = get_db().execute('SELECT * FROM project_companions WHERE project_id = ? ORDER BY id', (project_id,))
    return [dict(row) for row in rows]


def add_project_companion(db, project_id, companion):
    columns = {**companion, 'project_id': project_id}
    return db.execute(
        f'INSERT INTO project_companions ({", ".join(columns)}) VALUES ({", ".join("?" for _ in columns)})',
        list(columns.values()),
    ).lastrowid


def change_project_companion(db, project_id, companion_id, companion):
    return db.execute(
        f'UPDATE project_companions SET {", ".join(f"{name} = ?" for name in companion)} '
        'WHERE id = ? AND project_id = ?',
        (*companion.values(), companion_id, project_id),
    ).rowcount


def column_text(kind, value):
    """Return a value that a formula gave in ohms, farads or henries, the way the inventory stores it."""
    return number_text(Decimal(f'{value:.9g}') * FACTORS[kind])


def work_out(row, names):
    """Return a companion as it is in one place of a project: whether it is needed there, and its value.

    The value is None for one whose formula has no answer here.
    """
    is_needed, problem = evaluate_condition(row.get('condition'), names)
    companion = dict(row)
    if problem:
        return companion, False, problem
    if row.get('formula') and is_needed:
        amount, problem = evaluate_amount(row['formula'], names)
        companion['value'] = companion['highest'] = None
        if amount is not None:
            if isinstance(amount, tuple):
                low, high = amount
            else:
                tolerance = Decimal(row.get('tolerance_percent') or USUAL_TOLERANCE) / 100
                low = float(Decimal(f'{amount:.9g}') * (1 - tolerance))
                high = float(Decimal(f'{amount:.9g}') * (1 + tolerance))
                companion['ideal'] = column_text(row['type'], amount)
            companion['value'] = column_text(row['type'], low)
            companion['highest'] = column_text(row['type'], high)
    return companion, is_needed, problem


def from_script(row):
    """Return a companion that a script added, with its values the way the inventory stores them."""
    kind = row['type']
    companion = {
        'id': None,
        'type': kind,
        'name': row['name'],
        'purpose': row['purpose'] or 'Added by the script of the part',
        'quantity': row['quantity'],
        'part_id': None,
        'condition': '',
        'formula': '',
        'value': None,
        'highest': None,
        'rating': None,
    }
    if kind in VALUE_COLUMNS and row['value']:
        companion['value'] = column_text(kind, row['value'])
        companion['highest'] = column_text(kind, row['highest']) if row['highest'] else None
    if kind in RATINGS and row['rating']:
        companion['rating'] = number_text(row['rating'])
    return companion


def suits(companion, part):
    """Tell whether a part of the inventory can be this companion, and which ratings could not be checked."""
    if companion.get('part_id'):
        return part['id'] == companion['part_id'], []
    if not companion['value'] or part['component_type'] != companion['type']:
        return False, []
    column = VALUE_COLUMNS[companion['type']][0]
    if not part[column]:
        return False, []
    lowest, highest = Decimal(companion['value']), Decimal(companion['highest'] or companion['value'])
    if not lowest <= Decimal(part[column]) <= highest:
        return False, []
    unchecked = []
    if companion['rating']:
        rating, unit = RATINGS[companion['type']]
        if not part[rating]:
            unchecked.append({'V': 'Voltage', 'A': 'Current'}[unit])
        elif Decimal(part[rating]) < Decimal(companion['rating']):
            return False, []
    return True, unchecked


def needed_companions(project_id, units=1, size='', power=None):
    """Return the companions of every part of a project, for a number of units, by part.

    Each has the parts in stock that suit it, best first, and the line of the project that already has one.
    """
    power = power or evaluate_project(project_id)
    everything = find_components({})[0]
    by_id = {part['id']: part for part in everything}
    left = {part['id']: part['quantity'] for part in everything}
    listed = [state['line'] for state in power['lines'].values() if state['line']['component_id'] in by_id]
    groups = []
    for state in power['lines'].values():
        line = state['line']
        if line['component_id']:
            rows = load_companions(line['component_id'])
        elif line['module_id']:
            rows = load_project_companions(line['module_id'])
        else:
            rows = []
        rows = [*rows, *(from_script(row) for row in state['result']['companions'])]
        if not rows:
            continue
        found = []
        for row in rows:
            companion, is_needed, problem = work_out(row, state['result']['names'])
            each = companion['quantity'] * line['quantity']
            needed = each * units
            choices, covered = [], None
            if is_needed and (companion['value'] or companion.get('part_id')):
                choices = rank_choices(companion, everything, left, needed, size)
                covered = next(
                    (
                        other
                        for other in listed
                        if other['id'] != line['id'] and suits(companion, by_id[other['component_id']])[0]
                    ),
                    None,
                )
                if choices:
                    left[choices[0]['id']] -= min(needed, left[choices[0]['id']])
            found.append(
                {
                    'id': row.get('id'),
                    'is_from_script': row.get('id') is None,
                    'type': companion['type'],
                    'text': companion_text({**companion, 'condition': ''}) if is_needed else companion_text(row),
                    'ideal': companion.get('ideal'),
                    'purpose': companion['purpose'],
                    'condition': row.get('condition') or '',
                    'formula': row.get('formula') or '',
                    'is_needed': is_needed,
                    'problem': problem,
                    'quantity': companion['quantity'],
                    'needed': needed if is_needed else 0,
                    'choices': choices,
                    'covered_by': {'line_id': covered['id'], 'part_number': covered['component_id']}
                    if covered
                    else None,
                    'search': search_for(companion) if is_needed and companion['value'] else None,
                }
            )
        groups.append(
            {
                'line_id': line['id'],
                'part_number': line['component_id'] or line['part_number'],
                'description': line['full_description'] or '',
                'pieces': line['quantity'],
                'companions': found,
            }
        )
    return groups


def rank_choices(companion, everything, left, needed, size):
    found = []
    for part in everything:
        is_suitable, unchecked = suits(companion, part)
        if is_suitable and left[part['id']] > 0:
            found.append({**part, 'unchecked': unchecked})
    wanted = size.casefold()
    column = VALUE_COLUMNS.get(companion['type'], ('',))[0]
    ideal = Decimal(companion.get('ideal') or companion['value'] or 0)

    def distance(part):
        return abs(Decimal(part[column]) - ideal) if column and part.get(column) else Decimal(0)

    found.sort(
        key=lambda part: (
            left[part['id']] < needed,
            bool(wanted) and (part['size_code'] or '').casefold() != wanted,
            len(part['unchecked']),
            distance(part),
            -left[part['id']],
        )
    )
    return found[: min(SHOWN_CHOICES, MAX_CHOICES)]
