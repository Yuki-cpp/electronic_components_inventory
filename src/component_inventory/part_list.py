"""How the parts list is grouped, filtered and laid out."""

from .categories import SEPARATOR, category_key, show_category, split_category
from .specs import describe_specs, list_specs

KICAD_FILTERS = {'': 'All', 'missing': 'Missing KiCad files', 'complete': 'KiCad complete'}


def category_path(component):
    """Return the component's place in the category tree, from the top level down."""
    path = split_category(component['category'])
    kind = component['component_type']
    if kind != 'Others' and (not path or path[0].casefold() != kind.casefold()):
        path.insert(0, kind)
    return path or ['Uncategorized']


def in_group(component, group):
    return category_key(category_path(component))[: len(group)] == category_key(group)


def build_category_tree(components, group):
    """Nest components by category level, counting the parts at and below each level."""
    selected = category_key(group)
    root = {'children': {}}
    for component in components:
        node = root
        path = category_path(component)
        for depth, label in enumerate(path, start=1):
            key = category_key(path[:depth])
            node = node['children'].setdefault(
                key,
                {
                    'label': label,
                    'group': SEPARATOR.join(path[:depth]),
                    'count': 0,
                    'is_selected': key == selected,
                    # Deeper levels start closed unless they lead to the selected group.
                    'is_open': depth == 1 or key == selected[:depth],
                    'children': {},
                },
            )
            node['count'] += 1

    def as_list(node):
        children = [node['children'][key] for key in sorted(node['children'])]
        for child in children:
            child['children'] = as_list(child)
        return children

    return as_list(root)


def build_part_table(components):
    """Return the table's column names and, for each component, its cells as (text, value to sort by).

    Parts of one type get a column for each specification. A mix of types only gets a column naming the type.
    """
    kinds = {component['component_type'] for component in components}
    if len(kinds) == 1 and 'Others' not in kinds:
        specs = [list_specs(component) for component in components]
        # A dictionary keeps the first position of each name, so the most complete part sets the order.
        most_complete_first = sorted(specs, key=len, reverse=True)
        columns = list(dict.fromkeys(label for part in most_complete_first for label, _field, _text in part))
        rows = []
        for component, part in zip(components, specs, strict=True):
            cells = {label: (text, component[field]) for label, field, text in part}
            rows.append((component, [cells.get(label, ('', '')) for label in columns]))
        return columns, rows

    def type_name(component):
        kind = component['component_type']
        return category_path(component)[-1] if kind == 'Others' else kind.removesuffix('s')

    return ['Type'], [(component, [(type_name(component),) * 2]) for component in components]


def build_export(components):
    """Return the rows of a spreadsheet with these parts. The first one has the titles."""
    specs = [dict(describe_specs(component)) for component in components]
    labels = list(dict.fromkeys(label for part in specs for label in part))
    titles = ['Part number', 'Description', 'Type', 'Category', 'Location', 'Stock', 'Minimum stock', *labels]
    rows = [[*titles, 'Datasheet link']]
    for component, part in zip(components, specs, strict=True):
        texts = (
            component['id'],
            component['description'],
            component['component_type'],
            show_category(component['category']),
            component['location'],
            component['quantity'],
            component['minimum_quantity'],
            *(part.get(label) for label in labels),
            component['datasheet_url'],
        )
        rows.append([plain_cell(text) for text in texts])
    return rows


def plain_cell(value):
    """Keep a spreadsheet from running a text as a formula. Descriptions can come from a supplier."""
    if isinstance(value, str) and value.startswith(('=', '+', '-', '@', '\t', '\r')):
        return f"'{value}"
    return '' if value is None else value


def build_active_filters(filters):
    labels = (
        ('q', 'Search'),
        ('group', 'Group'),
        ('stock', 'Stock'),
        ('favorite', 'Favorites'),
        ('review', 'Needs review'),
        ('tag', 'Tag'),
        ('component_type', 'Type'),
        ('id', 'ID'),
        ('description', 'Description'),
        ('location', 'Location'),
        ('place', 'Storage location'),
        ('category', 'Category'),
        ('resistance_ohm', 'Resistance (Ω)'),
        ('capacitance', 'Capacitance'),
        ('capacitor_type', 'Dielectric'),
        ('inductance', 'Inductance'),
        ('led_color', 'Color'),
        ('diode_type', 'Diode type'),
        ('current_a', 'Current (A)'),
        ('tolerance_percent', 'Tolerance (±%)'),
        ('power_w', 'Power (W)'),
        ('voltage_v', 'Voltage (V)'),
        ('size_code', 'Size'),
    )
    active = []
    for key, label in labels:
        value = filters.get(key, '').strip()
        if not value:
            continue
        if key == 'stock':
            value = 'running low'
        if key in ('favorite', 'review'):
            value = 'only these'
        if key in ('group', 'category'):
            value = show_category(value)
        if key == 'capacitance':
            unit = filters.get('capacitance_unit', 'uF')
            value = f'{value} {unit}'
        if key == 'inductance':
            value = f'{value} {filters.get("inductance_unit", "uH")}'
        active.append((label, value))
    return active
