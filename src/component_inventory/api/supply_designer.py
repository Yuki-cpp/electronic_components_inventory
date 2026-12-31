"""The supply designer: what to start from, the designs, what their parts cost, and using one in a project."""

import re
from decimal import Decimal

from flask import Blueprint, request

from ..database import get_db
from ..forms import whole_number
from ..parts import find_components, part_numbers
from ..power import list_rails
from ..profiles import number_text, read_quantity
from ..project_copy import copy_with_ids
from ..projects import get_project, list_projects, uses_project
from ..refill import MAX_QUANTITY, choose_suppliers, format_money, format_unit_price
from ..suppliers import SHOPS
from ..supply_change import ChangeError, apply_design, describe_project, own_sources, replaced_by
from ..supply_designer import GOALS, MAX_NEEDS, Need, Source, design_supply
from .common import ApiError, body, is_yes, read_form, text_field
from .projects import copy_name, require_project
from .refill import look_up_prices

bp = Blueprint('supply_designer', __name__, url_prefix='/api/supply-designer')

MAX_VOLTAGE = 1000
MAX_CURRENT = 1000
MAX_BATTERY = 10_000_000
MAX_NAME = 40
MAX_USES = 500
MAX_PRICED = 40
OTHER_RANGE = Decimal('0.05')
# The usual sources. Their voltages change while they are used, which a regulator has to put up with.
PRESETS = [
    {'key': 'usb', 'name': 'USB', 'voltage': '5', 'lowest': '4.75', 'highest': '5.25', 'max_current': '500 mA'},
    {'key': 'usb-c', 'name': 'USB-C', 'voltage': '5', 'lowest': '4.75', 'highest': '5.25', 'max_current': '3 A'},
    {'key': 'li-ion', 'name': 'Li-ion or LiPo cell', 'voltage': '3.7', 'lowest': '3', 'highest': '4.2'}
    | {'battery': '2000'},
    {'key': '2s', 'name': '2 Li-ion cells in series', 'voltage': '7.4', 'lowest': '6', 'highest': '8.4'}
    | {'battery': '2000'},
    {'key': '2aa', 'name': '2 AA batteries', 'voltage': '3', 'lowest': '1.8', 'highest': '3.2', 'battery': '2000'},
    {'key': '4aa', 'name': '4 AA batteries', 'voltage': '6', 'lowest': '3.6', 'highest': '6.4', 'battery': '2000'},
    {'key': '9v', 'name': '9 V battery', 'voltage': '9', 'lowest': '6', 'highest': '9.6', 'battery': '500'},
    {'key': 'car', 'name': '12 V car socket', 'voltage': '12', 'lowest': '9', 'highest': '15', 'max_current': '5 A'},
    {'key': '12v', 'name': '12 V power supply', 'voltage': '12', 'lowest': '11.4', 'highest': '12.6'}
    | {'max_current': '2 A'},
    {'key': '24v', 'name': '24 V power supply', 'voltage': '24', 'lowest': '22.8', 'highest': '25.2'}
    | {'max_current': '2 A'},
]


@bp.get('')
def show_start():
    """Return the usual sources, the user's own, and with a project, what it needs."""
    text = request.args.get('project', '')
    project_id = whole_number(text) if text else None
    if text and project_id is None:
        raise ApiError('Project not found.', status=404)
    return start(project_id)


def start(project_id):
    found = {'presets': PRESETS, 'own_sources': own_sources(), 'max_needs': MAX_NEEDS, 'project': None}
    if project_id is None:
        return found
    project = require_project(project_id)
    return found | {'project': {'id': project_id, 'name': project['name'], **describe_project(project_id)}}


@bp.post('')
def show_designs():
    return find_designs(body())


def find_designs(form):
    source, needs = read_problem(form)
    found = design_supply(source['is'], [need['is'] for need in needs], list_modules(read_project(form)))
    return {
        **found,
        'goals': {key: {'label': label, 'text': text} for key, (label, text) in GOALS.items()},
        # With the usual range of its voltage, where none was entered.
        'source': {'voltage_v': source['is'].voltage, 'min_v': source['is'].min_v, 'max_v': source['is'].max_v},
    }


def read_project(form):
    """Return the ID of the project the design is for, or None."""
    text = text_field(form, 'project')
    if not text:
        return None
    project_id = whole_number(text)
    if project_id is None:
        raise ApiError('Project not found.', status=404)
    return require_project(project_id)['id']


def list_modules(project_id):
    """Return the projects that can be a part of this one, such as a buck converter module."""
    return [
        project
        for project in list_projects()
        if project_id is None or (project['id'] != project_id and not uses_project(project['id'], project_id))
    ]


def read_value(form, name, label, unit, limit, errors, required=False):
    text = text_field(form, name)
    if not text:
        if required:
            errors.append(f'{label}: enter a value.')
        return None
    if unit == 'Ah':
        match = re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*(m?ah)?', text, re.IGNORECASE)
        value = (
            float(match[1].replace(',', '.')) * (1000 if (match[2] or '').casefold() == 'ah' else 1) if match else None
        )
    else:
        value = read_quantity(text, unit)
    example = {'V': '3.3 V', 'A': '200 mA', 'Ah': '2000 mAh', '%': '80'}[unit]
    if value is None or not 0 <= value <= limit:
        errors.append(f'{label}: enter a value such as {example}.')
        return None
    return value


def read_problem(form):
    """Return the source and the needed voltages, each with what the designer takes under is, or raise ApiError."""
    errors = []
    raw = read_form(form.get('source'))
    voltage = read_value(raw, 'voltage', 'Voltage of the source', 'V', MAX_VOLTAGE, errors, required=True)
    lowest = read_value(raw, 'lowest', 'Lowest voltage of the source', 'V', MAX_VOLTAGE, errors)
    highest = read_value(raw, 'highest', 'Highest voltage of the source', 'V', MAX_VOLTAGE, errors)
    most = read_value(raw, 'max_current', 'Most current of the source', 'A', MAX_CURRENT, errors)
    battery = read_value(raw, 'battery', 'Battery capacity', 'Ah', MAX_BATTERY, errors)
    usable = read_value(raw, 'usable', 'Usable capacity', '%', 100, errors)
    if voltage is not None:
        if voltage < 0.1:
            errors.append('Voltage of the source: enter a value such as 5 V.')
        usual_low, usual_high = usual_range(voltage, bool(battery))
        lowest = min(usual_low, highest or usual_low) if lowest is None else lowest
        highest = max(usual_high, lowest) if highest is None else highest
        if not lowest <= voltage <= highest:
            errors.append('The voltage of the source must be between its lowest and its highest one.')
    rows = form.get('needs')
    rows = [read_form(row) for row in rows] if isinstance(rows, list) else []
    rows = [row for row in rows if any(text_field(row, name) for name in ('voltage', 'current', 'average', 'name'))]
    if not rows:
        errors.append('Enter at least one voltage that the project needs.')
    if len(rows) > MAX_NEEDS:
        errors.append(f'The designer can work with at most {MAX_NEEDS} voltages.')
        rows = rows[:MAX_NEEDS]
    needs = [read_need(row, index, len(rows), errors) for index, row in enumerate(rows, 1)]
    name = text_field(raw, 'name')[:MAX_NAME]
    if errors:
        raise ApiError(*dict.fromkeys(errors))
    source = {
        'is': Source(voltage, lowest, highest, most or None, battery or None, usable or 100),
        'name': name or f'{number_text(voltage)} V',
        'component_id': text_field(raw, 'component_id') or None,
        'rail_id': whole_number(text_field(raw, 'rail_id') or '-'),
        'voltage_v': number_text(voltage),
        'max_current_a': number_text(most or None),
        'battery_mah': number_text(battery or None),
        'usable_percent': number_text(usable or None),
    }
    return source, needs


def usual_range(voltage, is_battery):
    """Return the lowest and highest voltage that a source usually has: one of the usual batteries, or 5% around it."""
    for preset in PRESETS:
        if is_battery and 'battery' in preset and abs(float(preset['voltage']) / voltage - 1) < 0.03:
            return min(float(preset['lowest']), voltage), max(float(preset['highest']), voltage)
    around = float(OTHER_RANGE) * voltage
    return round(voltage - around, 6), round(voltage + around, 6)


def read_need(row, number, count, errors):
    label = text_field(row, 'name') or (f'Voltage {number}' if count > 1 else 'The voltage you need')
    voltage = read_value(row, 'voltage', label, 'V', MAX_VOLTAGE, errors, required=True)
    current = read_value(row, 'current', f'{label}, current', 'A', MAX_CURRENT, errors, required=True)
    average = read_value(row, 'average', f'{label}, current on average', 'A', MAX_CURRENT, errors)
    if voltage is not None and voltage < 0.1:
        errors.append(f'{label}: enter a voltage such as 3.3 V.')
    if average is not None and current is not None and average > current * (1 + 1e-9):
        errors.append(f'{label}: the current on average cannot be higher than the most it draws.')
    uses = row.get('uses')
    uses = [read_use(use) for use in uses[:MAX_USES] if isinstance(use, dict)] if isinstance(uses, list) else []
    is_complete = voltage is not None and current is not None
    # The search tells needs apart by their number, and calls the voltages in between by a name of its own.
    need = Need(voltage, current, current if average is None else average, str(number)) if is_complete else None
    return {'is': need, 'uses': uses}


def read_use(use):
    use = read_form(use)
    found = {name: whole_number(text_field(use, name) or '-') for name in ('line_id', 'rail_id')}
    return {**{name: value for name, value in found.items() if value is not None}, 'input': text_field(use, 'input')}


@bp.post('/prices')
def show_prices():
    """What the regulators to buy cost for each design, as {design key: its parts to buy}."""
    asked = body().get('designs')
    wanted = {}
    for key, parts in (asked if isinstance(asked, dict) else {}).items():
        rows = [read_form(part) for part in parts] if isinstance(parts, list) else []
        wanted[key] = [(text_field(row, 'part_number'), whole_number(text_field(row, 'quantity'))) for row in rows]
    pairs = list(dict.fromkeys(pair for rows in wanted.values() for pair in rows))
    if len(pairs) > MAX_PRICED or not all(name and count and 0 < count <= MAX_QUANTITY for name, count in pairs):
        raise ApiError('Choose the parts to look up again.')
    if not pairs:
        return {'designs': {}, 'parts': {}, 'cheapest': [], 'problem': ''}
    components = {component['id']: component for component in find_components({})[0]}
    items = []
    for index, (name, count) in enumerate(pairs):
        component = components.get(name)
        numbers = {key: part_numbers(component, key) if component else (None, name) for key in SHOPS}
        items.append(
            {'id': index, 'component': component, 'part_number': name, 'description': '', 'quantity': count}
            | {'supplier': '', 'numbers': numbers}
        )
    prices, problems = look_up_prices(items)
    chosen, can_compare = choose_suppliers(items, prices)
    found, parts = {}, {}
    for index, pair in enumerate(pairs):
        price = prices.get(chosen[index])
        if price is None:
            continue
        offer, product = price['rows'][index]['offer'], price['rows'][index]['product']
        found[pair] = offer['total'], price['currency']
        parts[pair[0]] = {
            'unit': format_unit_price(offer['unit'], price['currency']),
            'supplier': price['supplier'].name,
            'url': product['url'],
        }
    designs, totals = {}, {}
    for key, rows in wanted.items():
        missing = [name for name, count in rows if (name, count) not in found]
        currencies = {found[row][1] for row in rows if row in found}
        total = sum((found[row][0] for row in rows if row in found), Decimal(0))
        is_whole = not missing and len(currencies) < 2
        if is_whole:
            totals[key] = total
        text = format_money(total, currencies.pop()) if len(currencies) == 1 else ''
        designs[key] = {'total': text, 'missing': missing}
    cheapest = [key for key, total in totals.items() if total == min(totals.values())]
    return {
        'designs': designs,
        'parts': parts,
        'cheapest': cheapest if can_compare and len(set(totals.values())) > 1 else [],
        'problem': ' '.join(problems),
    }


@bp.post('/use')
def use():
    return use_design(body())


def use_design(form):
    """Make a design the supply of its project, or of a copy of it."""
    project_id = read_project(form)
    if project_id is None:
        raise ApiError('Choose the project that gets this supply.')
    source, needs = read_problem(form)
    found = design_supply(source['is'], [need['is'] for need in needs], list_modules(project_id))
    design = next((row for row in found['designs'] if row['key'] == text_field(form, 'design')), None)
    if design is None:
        raise ApiError('Your parts changed in the meantime, and so did the designs. Choose one again.', status=409)
    old_source = whole_number(text_field(form, 'replaces') or '-')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        name = get_project(project_id)['name']
        known = {rail['id'] for rail in list_rails(project_id) if rail['kind'] == 'source'}
        if source['rail_id'] is not None and source['rail_id'] not in known:
            raise ApiError('The power source is no longer in the project. Load the page again.', status=409)
        if is_yes(form.get('as_copy')):
            name = copy_name(name)
            project_id, lines, rails = copy_with_ids(db, project_id, name)
            source['rail_id'], old_source = rails.get(source['rail_id']), rails.get(old_source)
            for row in (use for need in needs for use in need['uses']):
                for key, ids in (('line_id', lines), ('rail_id', rails)):
                    if key in row:
                        row[key] = ids.get(row[key])
        apply_design(db, project_id, design, source, needs, old_source)
        db.commit()
    except (ChangeError, ApiError) as error:
        db.rollback()
        raise error if isinstance(error, ApiError) else ApiError(str(error)) from None
    return {'id': project_id, 'message': f'{name} has its new supply.'}


@bp.get('/replaced')
def show_replaced():
    """Return the parts of a project that go when it gets another supply, to ask before that."""
    project_id = whole_number(request.args.get('project', '-'))
    require_project(project_id)
    source = whole_number(request.args.get('source', '-'))
    _rails, lines = replaced_by(project_id, source, request.args.get('keeps_source') == 'yes')
    return {'parts': [line['component_id'] or line['part_number'] for line in lines]}
