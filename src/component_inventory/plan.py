"""Planning several projects at once: what they need together, what the stock lacks, and what buying it costs.

Each project alone is checked on its own page, so two projects can count the same pieces. Here they share the stock, as
they would when both are built.
"""

import re
from collections import Counter

from .parts import find_components, part_numbers
from .projects import MAX_DEPTH, MAX_UNITS, get_project, list_projects, load_lines
from .refill import add_missing
from .suppliers import SHOPS

MAX_PLANNED = 20


def read_whole(value):
    """Return a whole number of at most 9 digits, or None. 2.5 units are not taken for 2."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = '' if isinstance(value, bool) else str(value).strip()
    return int(text) if re.fullmatch(r'\d{1,9}', text, re.ASCII) else None


class PlanError(Exception):
    """A plan that cannot be made, with a message for the user."""


def read_plan(rows):
    """Return the projects and units of a plan, or raise PlanError."""
    if not isinstance(rows, list) or not rows:
        raise PlanError('Choose at least one project.')
    if len(rows) > MAX_PLANNED:
        raise PlanError(f'Plan at most {MAX_PLANNED} projects at once.')
    plan = {}
    for row in rows:
        if not isinstance(row, dict):
            raise PlanError('Choose at least one project.')
        project_id, units = read_whole(row.get('id')), read_whole(row.get('units', 1))
        if project_id is None or units is None:
            raise PlanError('Each project needs its number and a whole number of units.')
        if not 1 <= units <= MAX_UNITS:
            raise PlanError(f'Plan from 1 to {MAX_UNITS:,} units of a project.')
        project = get_project(project_id)
        if project is None:
            raise PlanError('One of the projects is no longer there.')
        plan[project_id] = {
            'id': project_id,
            'name': project['name'],
            'units': plan.get(project_id, {}).get('units', 0) + units,
        }
    return list(plan.values())


def plan_projects(rows):
    """Return every part that the projects need together, with the stock, what is missing, and which projects share it.

    A part is shared when the stock is enough for each project alone, but not for all of them together.
    """
    plan = read_plan(rows)
    components = {component['id']: component for component in find_components({})[0]}
    all_lines = load_lines()
    needs = {}

    def add(project, lines, units, depth=0):
        for line in lines:
            if line['module_id'] and depth < MAX_DEPTH:
                add(project, all_lines.get(line['module_id'], ()), units * line['quantity'], depth + 1)
                continue
            component = components.get(line['component_id'])
            key = component['id'] if component else f'#{line["part_number"].casefold()}'
            need = needs.setdefault(
                key,
                {
                    'component': component,
                    'part_number': component['id'] if component else line['part_number'],
                    'description': component['description'] if component else line['description'],
                    'by_project': Counter(),
                },
            )
            need['by_project'][project['id']] += units * line['quantity']

    for project in plan:
        add(project, all_lines.get(project['id'], ()), project['units'])
    names = {project['id']: project['name'] for project in plan}
    parts = []
    for need in needs.values():
        component = need['component']
        stock = component['quantity'] if component else 0
        needed = sum(need['by_project'].values())
        order = component['on_order'] if component else None
        missing = max(needed - stock, 0)
        parts.append(
            {
                'component_id': component['id'] if component else None,
                'part_number': need['part_number'],
                'description': need['description'],
                'location': component['location'] if component else None,
                'needed': needed,
                'stock': stock,
                'missing': missing,
                'on_order': order['quantity'] if order else 0,
                'is_shared': bool(missing) and all(count <= stock for count in need['by_project'].values()),
                'projects': [
                    {'id': project_id, 'name': names[project_id], 'needed': count}
                    for project_id, count in need['by_project'].items()
                ],
            }
        )
    parts.sort(key=lambda part: (not part['missing'], not part['is_shared'], part['part_number'].casefold()))
    buildable = {row['id']: row['buildable'] for row in list_projects()}
    return {
        'projects': [{**project, 'buildable_alone': buildable.get(project['id'])} for project in plan],
        'parts': parts,
        'missing': sum(1 for part in parts if part['missing']),
        'shared': sum(1 for part in parts if part['is_shared']),
        'can_build': all(not part['missing'] for part in parts),
    }


def refill_plan(rows):
    """Put what the plan lacks, and is not on order yet, on the refill list. Return how many parts that are."""
    count = 0
    for part in plan_projects(rows)['parts']:
        quantity = part['missing'] - part['on_order']
        if quantity <= 0:
            continue
        if part['component_id']:
            add_missing(quantity, component_id=part['component_id'])
        else:
            add_missing(quantity, part_number=part['part_number'], description=part['description'])
        count += 1
    return count


def items_to_price(rows, everything=False):
    """Return the parts of a plan as the refill list has them, to look up their prices: what is missing and
    not on order yet, or with everything all parts, as if nothing were in stock."""
    components = {component['id']: component for component in find_components({})[0]}
    items = []
    for index, part in enumerate(plan_projects(rows)['parts']):
        quantity = part['needed'] if everything else part['missing'] - part['on_order']
        if quantity <= 0:
            continue
        component = components.get(part['component_id'])
        items.append(
            {
                'id': index,
                'component': component,
                'part_number': part['part_number'],
                'description': part['description'],
                'quantity': quantity,
                'supplier': '',
                'numbers': {
                    key: part_numbers(component, key) if component else (None, part['part_number']) for key in SHOPS
                },
            }
        )
    return items
