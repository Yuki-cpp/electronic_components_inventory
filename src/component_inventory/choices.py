"""The values offered in the form's dropdown lists: those of the parts, and those added in Settings."""

import re

from .categories import SEPARATOR, category_key, show_category, split_category
from .database import get_db

MAX_LENGTH = 200
# For each list: its title, what one entry is called, the table and column that hold it, and whether parts need a value.
LISTS = {
    'categories': ('Categories', 'category', 'components', 'category', False),
    'sizes': ('Sizes', 'size', 'components', 'size_code', True),
    'locations': ('Storage locations', 'storage location', 'components', 'location', False),
    'custom_field_names': ('Custom fields', 'custom field', 'component_fields', 'name', False),
    'led_colors': ('LED colors', 'LED color', 'components', 'led_color', True),
}
SIZE_GROUPS = ('Chip sizes', 'Dimensions', 'Packages')


def natural_key(text):
    """Sort "Drawer 2" before "Drawer 10"."""
    parts = re.split(r'(\d+)', text.casefold())
    return [(0, int(part), '') if part.isdecimal() else (1, 0, part) for part in parts if part], text


def saved_values(name):
    return [row['value'] for row in get_db().execute('SELECT value FROM choices WHERE list = ?', (name,))]


def used_values(name):
    """Return each value in use with the ID of the part that uses it."""
    _title, _noun, table, column, _required = LISTS[name]
    part_column = 'id' if table == 'components' else 'component_id'
    return get_db().execute(
        f"SELECT DISTINCT TRIM({column}), {part_column} FROM {table} WHERE TRIM({column}) != '' ORDER BY {part_column}"
    )


def list_choices(name):
    """Return the entries of a list, each with the parts that use it.

    Categories come from the top down, each followed by its subcategories. Their parts include those further below.
    """
    if name == 'categories':
        return list_categories()
    choices = {value.casefold(): {'value': value, 'parts': []} for value in saved_values(name)}
    for value, part_id in used_values(name):
        # Upper and lower case count as the same, as in the search.
        choice = choices.setdefault(value.casefold(), {'value': value, 'parts': []})
        if part_id not in choice['parts']:
            choice['parts'].append(part_id)
    return sorted(choices.values(), key=lambda choice: natural_key(choice['value']))


def list_categories():
    nodes = {}
    for value, part_id in [*((value, None) for value in saved_values('categories')), *used_values('categories')]:
        levels = split_category(value)
        for depth in range(1, len(levels) + 1):
            key = category_key(levels[:depth])
            above = nodes[key[:-1]]['value'] + SEPARATOR if depth > 1 else ''
            node = nodes.setdefault(
                key,
                {'key': key, 'value': above + levels[depth - 1], 'label': levels[depth - 1], 'parts': [], 'below': 0},
            )
            if part_id is not None:
                node['parts'].append(part_id)
    for key in nodes:
        for depth in range(1, len(key)):
            nodes[key[:depth]]['below'] += 1
    return sorted(nodes.values(), key=lambda node: [natural_key(level) for level in node['key']])


def nest_categories(nodes):
    """Turn the list of categories into a tree."""
    tree = []
    by_key = {(): tree}
    for node in nodes:
        by_key[node['key']] = children = []
        by_key[node['key'][:-1]].append({**node, 'children': children})
    return tree


def group_sizes(choices):
    """Sort sizes into codes such as 0603, dimensions such as 6 x 6 mm, and packages such as SOT-23."""
    groups = {title: [] for title in SIZE_GROUPS}
    for choice in choices:
        value = choice['value']
        is_length = re.match(r'[\d.]+\s*(x|×|mm|in\b|")', value, re.IGNORECASE)
        title = 'Chip sizes' if re.fullmatch(r'\d{4,5}', value) else 'Dimensions' if is_length else 'Packages'
        groups[title].append(choice)
    # As text, chip sizes go from small to large: 01005, 0201, 0402.
    groups['Chip sizes'].sort(key=lambda choice: choice['value'])
    return [(title, group) for title, group in groups.items() if group]


def list_sizes():
    """Return every known size: chip sizes first, then dimensions and packages."""
    return [choice['value'] for _title, group in group_sizes(list_choices('sizes')) for choice in group]


def get_suggestions():
    suggestions = {name: [choice['value'] for choice in list_choices(name)] for name in LISTS}
    suggestions['categories'] = [show_category(value) for value in suggestions['categories']]
    return suggestions


def find_choice(name, value):
    if name == 'categories':
        wanted = category_key(split_category(value))
        return next((node for node in list_categories() if node['key'] == wanted), None)
    wanted = value.strip().casefold()
    return next((choice for choice in list_choices(name) if choice['value'].casefold() == wanted), None)


def add_choice(name, value):
    db = get_db()
    db.execute('INSERT INTO choices (list, value) VALUES (?, ?)', (name, value))
    db.commit()


def remove_choice(name, choice):
    """Remove an entry from a list and, where parts can do without one, from the parts that use it."""
    _title, _noun, table, column, required = LISTS[name]
    if required and choice['parts']:
        raise ValueError('Parts need this value.')
    db = get_db()
    new_value = None
    if name == 'categories':
        key = choice['key']

        def matches(value):
            return category_key(split_category(value))[: len(key)] == key

        # The parts of a subcategory stay in the category above it, and so does that category itself.
        new_value = SEPARATOR.join(split_category(choice['value'])[:-1]) or None
    else:
        key = choice['value'].casefold()

        def matches(value):
            return value.strip().casefold() == key

    saved = db.execute('SELECT rowid, value FROM choices WHERE list = ?', (name,)).fetchall()
    db.executemany('DELETE FROM choices WHERE rowid = ?', [(row[0],) for row in saved if matches(row[1])])
    if new_value:
        db.execute('INSERT OR IGNORE INTO choices (list, value) VALUES (?, ?)', (name, new_value))
    if choice['parts']:
        used = db.execute(f"SELECT rowid, {column} FROM {table} WHERE TRIM({column}) != ''").fetchall()
        rows = [row[0] for row in used if matches(row[1])]
        if table == 'components':
            db.executemany(f'UPDATE {table} SET {column} = ? WHERE rowid = ?', [(new_value, row) for row in rows])
        else:
            # A custom field is a name with a value, so the whole field goes.
            db.executemany(f'DELETE FROM {table} WHERE rowid = ?', [(row,) for row in rows])
    db.commit()
