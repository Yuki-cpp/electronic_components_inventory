"""What the datasheet of a part says: values for the calculators, and the other parts that it needs around it.

Agents may fill both in. What they fill in has their name until the user has checked it, and they cannot change what the
user typed or checked.
"""

import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import NamedTuple

from .calculators import read_amount, show
from .categories import split_category
from .database import get_db
from .forms import whole_number
from .i2c import read_addresses
from .parts import find_components
from .scripting import check_formula
from .stock_history import write_time
from .units import capacitance_input, decimal_text, format_value, inductance_input
from .values import read_value, split_search

MAX_SOURCE = 200
MAX_PURPOSE = 200
# How to choose a companion, when the datasheet leaves it to the design.
MAX_NOTE = 2000
MAX_PAGE = 100_000
MAX_COMPANIONS = 100
MAX_PIECES = 1000
MAX_FORMULA = 500
# How far a part in stock may be from the value that a formula works out, unless the companion says otherwise.
USUAL_TOLERANCE = Decimal(5)
SHOWN_CHOICES = 5


class DataError(Exception):
    """Values that cannot be right, with messages meant for the user."""

    def __init__(self, *messages):
        super().__init__(' '.join(messages))
        self.messages = messages


class Field(NamedTuple):
    label: str
    # A unit that calculators.read_amount knows, or nothing for a choice.
    unit: str = ''
    lowest: float = 0
    highest: float = 0
    example: str = ''
    hint: str = ''
    choices: dict = {}


REFERENCE_PLACES = {
    'ground': 'the lower resistor, from FB to ground',
    'output': 'the upper resistor, from the output to ADJ',
}
# The unit of a list of I2C addresses, which is a text and not a number.
ADDRESS = 'address'
# What each kind of part can have. No name is in two kinds, so the names of the values tell the kind.
REGULATOR_TYPES = {'linear': 'Linear (LDO)', 'switching': 'Switching (buck or boost)'}
KINDS = {
    'source': (
        'Power source',
        {
            'source_v': Field('Voltage it gives', 'V', 0.1, 1000, '5', 'For a battery, the nominal one.'),
            'source_max_a': Field('Highest current it gives', 'A', 1e-6, 1000, '500 mA'),
            'battery_ah': Field('Battery capacity', 'Ah', 1e-4, 1e4, '1200 mAh', 'Only for a battery.'),
        },
    ),
    'led': (
        'LED',
        {
            'forward_v': Field('Forward voltage', 'V', 0.5, 200, '2.1', 'The typical one, at the current below.'),
            'current_a': Field('Usual current', 'A', 1e-6, 20, '20 mA', 'The current the datasheet tests it with.'),
            'max_current_a': Field('Highest continuous current', 'A', 1e-6, 20, '30 mA'),
        },
    ),
    'regulator': (
        'Voltage regulator',
        {
            'regulator_type': Field('Type', choices=REGULATOR_TYPES),
            'input_min_v': Field('Lowest input voltage', 'V', 0.1, 1000, '4.5'),
            'input_max_v': Field('Highest input voltage', 'V', 0.1, 1000, '28'),
            'output_max_a': Field('Highest output current', 'A', 1e-6, 1000, '1 A'),
            'output_v': Field('Fixed output voltage', 'V', 0.1, 1000, '3.3', 'Only if it cannot be adjusted.'),
            'output_min_v': Field('Lowest output voltage', 'V', 0.1, 1000, '0.8', 'If it is adjustable.'),
            'output_max_v': Field('Highest output voltage', 'V', 0.1, 1000, '24', 'If it is adjustable.'),
            'efficiency_percent': Field(
                'Efficiency', '%', 1, 100, '85 %', 'Of a switching one, near the current you use.'
            ),
            'own_current_a': Field('Current it uses itself', 'A', 1e-9, 1, '50 uA', 'Also called quiescent current.'),
            'reference_v': Field('Reference voltage', 'V', 0.05, 100, '0.8', 'Also called feedback voltage.'),
            'reference_place': Field('Reference voltage is across', choices=REFERENCE_PLACES),
            'feedback_min_ohm': Field(
                'Lowest resistance there', 'Ω', 1, 1e8, '1k', 'What the datasheet allows for that resistor.'
            ),
            'feedback_max_ohm': Field('Highest resistance there', 'Ω', 1, 1e8, '100k'),
        },
    ),
    'crystal': (
        'Crystal',
        {
            'frequency_hz': Field('Frequency', 'Hz', 1e3, 1e9, '8 MHz'),
            'load_f': Field('Load capacitance', 'F', 1e-12, 1e-10, '18 pF', 'Often called CL.'),
        },
    ),
    'chip': (
        'Chip',
        {
            'supply_min_v': Field('Lowest supply voltage', 'V', 0.1, 1000, '2.0'),
            'supply_max_v': Field('Highest supply voltage', 'V', 0.1, 1000, '3.6'),
            'i2c_addresses': Field(
                'I²C addresses', ADDRESS, example='0x68, 0x69', hint='All it can have, first the usual one.'
            ),
            'signal_v': Field(
                'Voltage of its signals', 'V', 0.5, 60, '3.3', 'Only if it is not the supply, as on many boards.'
            ),
            'signal_max_v': Field(
                'Highest voltage on its signal pins', 'V', 0.5, 60, '5.5', 'Only if it is more than its supply + 0.3 V.'
            ),
            'high_min_v': Field(
                'Lowest voltage it reads as high', 'V', 0.1, 60, '2.0', 'Without it, 70% of its supply counts.'
            ),
            'pullup_ohm': Field(
                'I²C pull-up resistors on it', 'Ω', 100, 1e6, '10k', 'Only if it has them, as most sensor boards do.'
            ),
        },
    ),
}
FIELDS = {name: field for _label, fields in KINDS.values() for name, field in fields.items()}
# About what a chip talks with, not about its power.
SIGNAL_FIELDS = ('i2c_addresses', 'signal_v', 'signal_max_v', 'high_min_v', 'pullup_ohm')
KIND_OF = {name: kind for kind, (_label, fields) in KINDS.items() for name in fields}
# The first of each two must not be above the second.
IN_ORDER = (
    ('current_a', 'max_current_a'),
    ('input_min_v', 'input_max_v'),
    ('output_min_v', 'output_max_v'),
    ('feedback_min_ohm', 'feedback_max_ohm'),
    ('supply_min_v', 'supply_max_v'),
)
# The column with the value of the companions that are chosen by one, and an example of it.
VALUE_COLUMNS = {
    'Resistors': ('resistance_ohm', '10k'),
    'Capacitors': ('capacitance_pf', '100nF'),
    'Inductors': ('inductance_nh', '10uH'),
}
COMPANION_TYPES = (*VALUE_COLUMNS, 'Others')
# The rating that must be at least as high as the datasheet asks for.
RATINGS = {'Capacitors': ('voltage_v', 'V'), 'Inductors': ('current_a', 'A')}


def guess_kind(component):
    """Return the kind of a part from its type, category and description, or nothing."""
    if component['component_type'] == 'LEDs':
        return 'led'
    if component['component_type'] != 'Others':
        return ''
    levels = [level.casefold() for level in split_category(component['category'])]
    category, last = ' '.join(levels), levels[-1] if levels else ''
    description = component['description'].casefold()
    # DigiKey's group "Crystals, Oscillators, Resonators" also has oscillators, which need no capacitors.
    is_chip = description.startswith('ic ')
    if not is_chip and is_source(f'{category} {description}'):
        return 'source'
    words = f'{last} {description}'.replace('liquid crystal', '')
    if re.search(r'\b(crystals?|xtal)\b', words) and last != 'oscillators' and not is_chip:
        return 'crystal'
    if re.search(r'regulator|\bldo\b|\bdc[ /-]?dc\b', f'{category} {description}') or re.search(
        r'\bic reg\b', description
    ):
        return 'regulator'
    if re.search(r'integrated circuit|microcontroller|\bics?\b', category) or is_chip:
        return 'chip'
    return ''


def is_source(words):
    """Tell whether these words are about a battery, or a connector that power comes in through."""
    if re.search(r'\bbatter(y|ies)\b|\blipo\b', words):
        return not re.search(r'charger|holder|clip|contact|management|monitor|protect', words)
    if re.search(r'\busb', words):
        return bool(re.search(r'\bconn(ectors?)?\b|\brcpt\b|receptacle|socket|\bport\b', words))
    return bool(re.search(r'\b(dc|barrel|power) jack\b|\bpwr jack\b', words))


def suggest_values(component):
    """Return what the description says about a power source or a regulator, as it would be typed.

    The user checks it before it is saved, because a description can also give other voltages and currents.
    """
    kind, words = guess_kind(component), component['description']
    if kind not in ('source', 'regulator'):
        return {}
    voltages = set(re.findall(r'(?<![\d.-])(\d+(?:\.\d+)?)V\b', words, re.IGNORECASE))
    currents = re.findall(r'(?<![\d.])(\d+(?:\.\d+)?) ?(M?A)\b', words, re.IGNORECASE)
    volts = f'{voltages.pop()} V' if len(voltages) == 1 else ''
    amperes = f'{currents[0][0]} {currents[0][1].upper().replace("M", "m")}' if len(currents) == 1 else ''
    if kind == 'regulator':
        found = {'regulator_type': guess_regulator(component), 'output_v': volts, 'output_max_a': amperes}
    elif re.search(r'\busb', words, re.IGNORECASE):
        # What every USB port gives without asking for more. The ratings of the connector itself say nothing about that.
        found = {'source_v': '5 V', 'source_max_a': '500 mA'}
    else:
        capacity = re.search(r'(\d+(?:\.\d+)?) ?MAH\b', words, re.IGNORECASE)
        found = {'source_v': volts, 'battery_ah': f'{capacity[1]} mAh' if capacity else ''}
    return {name: text for name, text in found.items() if text}


def guess_regulator(component):
    """Return the type of a regulator from its category and description, or nothing."""
    words = f'{component["category"] or ""} {component["description"]}'.casefold()
    if re.search(r'\bbuck\b|\bboost\b|switching|dc[ /-]?dc|step-?(up|down)', words):
        return 'switching'
    return 'linear' if re.search(r'\blinear\b|\bldo\b', words) else ''


def check_type(component):
    """The other types have their values as specifications, and nothing around them that a datasheet asks for."""
    if component['component_type'] not in ('LEDs', 'Others'):
        raise DataError('Only LEDs and parts of the type Others can have datasheet values and companion parts.')


def kind_of(component, values):
    """What is filled in tells the kind for certain."""
    return next((KIND_OF[name] for name in values), None) or guess_kind(component)


def read_field(name, text):
    """Return a value as it is stored, or raise DataError."""
    field = FIELDS[name]
    if field.choices:
        if text not in field.choices:
            raise DataError(f'{field.label}: choose one of {", ".join(field.choices)}.')
        return text
    if field.unit == ADDRESS:
        try:
            return ', '.join(read_addresses(text))
        except ValueError as error:
            raise DataError(f'{field.label}: {error}') from None
    is_plain = re.fullmatch(r'\s*[\d.,]+\s*', text)
    if is_plain and field.unit == 'F':
        # Nobody means farads here.
        text = f'{text.strip()}p'
    if is_plain and field.unit == 'Ah':
        text = f'{text.strip()}m'
    value = read_amount(text, field.unit, 1e-13)
    if value is not None and is_plain and field.unit == 'A' and value >= 1:
        # Somebody who types 20 for an LED means milliamperes.
        raise DataError(f'{field.label}: add the unit, such as {field.example}.')
    if value is None:
        raise DataError(f'{field.label}: enter a value such as {field.example}.')
    if not field.lowest * (1 - 1e-9) <= value <= field.highest * (1 + 1e-9):
        lowest, highest = show(field.lowest, field.unit), show(field.highest, field.unit)
        raise DataError(f'{field.label}: {show(value, field.unit)} cannot be right. Enter {lowest} to {highest}.')
    return decimal_text(Decimal(repr(value)))


def value_text(name, value):
    field = FIELDS[name]
    if field.unit == ADDRESS:
        return value
    return field.choices[value] if field.choices else show_value(float(value), field.unit)


def show_value(value, unit):
    # Datasheets write 0.8 V, not 800 mV.
    if unit == 'V' and 0.1 <= value < 1:
        return f'{value:.6g} V'
    if unit == 'Ah':
        # Batteries have 2000 mAh, not 2 Ah.
        return f'{decimal_text(Decimal(repr(round(value * 1000, 3))))} mAh'
    return f'{value:.6g} %' if unit == '%' else show(value, unit, 6)


def value_input(name, value):
    """Return a value the way it is typed into a calculator, such as 20m."""
    field = FIELDS[name]
    if field.choices or field.unit == ADDRESS:
        return value
    if field.unit == 'F':
        # Always in picofarads, which need no unit.
        return decimal_text(Decimal(value) * Decimal('1e12'))
    return show_value(float(value), field.unit).removesuffix(field.unit).replace(' ', '').replace('μ', 'u')


def load_values(component_id=None):
    """Return the values of one part by their names, or those of every part by its ID."""
    where, values = (' WHERE component_id = ?', (component_id,)) if component_id is not None else ('', ())
    parts = {}
    for row in get_db().execute(f'SELECT * FROM part_values{where}', values):
        if row['name'] in FIELDS:
            parts.setdefault(row['component_id'], {})[row['name']] = dict(row)
    order = list(FIELDS)
    parts = {key: dict(sorted(rows.items(), key=lambda item: order.index(item[0]))) for key, rows in parts.items()}
    return parts if component_id is None else parts.get(component_id, {})


def describe_values(values):
    return [
        {
            'name': name,
            'label': FIELDS[name].label,
            'text': value_text(name, row['value']),
            'input': value_input(name, row['value']),
            **describe_origin(row),
        }
        for name, row in values.items()
    ]


def describe_origin(row):
    return {
        'agent': row['agent'],
        'source': row['source'],
        'page': row['page'],
        'is_checked': bool(row['is_checked']),
    }


def describe_kinds():
    """Return what can be filled in for each kind of part, for the form."""
    return [
        {
            'key': kind,
            'label': label,
            'fields': [
                {
                    'name': name,
                    'label': field.label,
                    'example': field.example,
                    'hint': field.hint,
                    'choices': [{'value': key, 'label': text} for key, text in field.choices.items()],
                }
                for name, field in fields.items()
            ],
        }
        for kind, (label, fields) in KINDS.items()
    ]


def read_origin(form):
    """Return where in the datasheet something is, as (text, page)."""
    source, page = (form.get('source') or '').strip(), (form.get('page') or '').strip()
    if len(source) > MAX_SOURCE:
        raise DataError(f'The place in the datasheet can have at most {MAX_SOURCE} characters.')
    number = whole_number(page) if page else None
    if page and (number is None or not 1 <= number <= MAX_PAGE):
        raise DataError('The page must be a whole number from 1.')
    return source, number


def check_order(values):
    for low, high in IN_ORDER:
        if low in values and high in values and Decimal(values[low]) > Decimal(values[high]):
            raise DataError(f'{FIELDS[low].label} must not be above: {FIELDS[high].label.lower()}.')


def read_values(kind, form, old):
    """Return the values that the user typed for one kind of part. old has the saved ones by their names."""
    if kind not in KINDS:
        raise DataError('Choose what kind of part it is.')
    new, errors = {}, []
    for name in KINDS[kind][1]:
        text = (form.get(name) or '').strip()
        if not text:
            continue
        # Without this, rounding for the form could count as a change.
        if name in old and text in (value_text(name, old[name]), value_input(name, old[name])):
            new[name] = old[name]
            continue
        try:
            new[name] = read_field(name, text)
        except DataError as error:
            errors += error.messages
    if errors:
        raise DataError(*errors)
    check_order(new)
    return new


def save_own_values(db, component_id, kind, form):
    """Save what the user typed for one kind of part. What did not change keeps its origin, what is empty goes away."""
    old = load_values(component_id)
    new = read_values(kind, form, {name: row['value'] for name, row in old.items()})
    for name in old:
        if name not in new:
            db.execute('DELETE FROM part_values WHERE component_id = ? AND name = ?', (component_id, name))
    for name, value in new.items():
        if name not in old or value != old[name]['value']:
            put_value(db, component_id, name, value)


def put_value(db, component_id, name, value, agent='', source='', page=None):
    db.execute(
        """INSERT OR REPLACE INTO part_values (component_id, name, value, agent, source, page, is_checked, changed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (component_id, name, value, agent, source, page, not agent, write_time(datetime.now(UTC))),
    )


def save_agent_values(db, component, rows, agent):
    """Save what an agent read in a datasheet. Return the names of the values that the user had typed or checked."""
    old = load_values(component['id'])
    new, kept = {}, []
    for row in rows:
        name = row.get('name', '')
        if name not in FIELDS:
            raise DataError(f'There is no value "{name}". Use one of: {", ".join(FIELDS)}.')
        source, page = read_origin(row)
        if not source:
            raise DataError(f'{name} needs source: where in the datasheet it is, so that the user can check it.')
        value = read_field(name, row.get('value', ''))
        if name in old and old[name]['is_checked']:
            if old[name]['value'] != value:
                kept.append(name)
            continue
        new[name] = (value, source, page)
    kinds = {KIND_OF[name] for name in (*old, *new)}
    if component['component_type'] == 'LEDs':
        kinds.add('led')
    if len(kinds) > 1:
        labels = ' and '.join(sorted(KINDS[kind][0] for kind in kinds))
        raise DataError(f'These values are for different kinds of parts: {labels}.')
    check_order({name: row['value'] for name, row in old.items()} | {name: value[0] for name, value in new.items()})
    for name, (value, source, page) in new.items():
        put_value(db, component['id'], name, value, agent, source, page)
    return kept


def mark_checked(db, component_id, what):
    """Remember that the user has checked all the values or all the companions that agents filled in for a part."""
    if what not in ('values', 'companions'):
        raise DataError('Choose what you checked.')
    db.execute(f'UPDATE part_{what} SET is_checked = 1 WHERE component_id = ?', (component_id,))


# What the calculators take from a part.


def fill_calculator(kind, values):
    """Return what a calculator can take over from a part, as it would be typed."""
    names = {
        'led': {'forward': 'forward_v', 'current': 'current_a'},
        'feedback': {
            'vref': 'reference_v',
            'reference': 'reference_place',
            'min': 'feedback_min_ohm',
            'max': 'feedback_max_ohm',
        },
        'crystal': {'load': 'load_f'},
    }.get(kind, {})
    filled = {key: value_input(name, values[name]['value']) for key, name in names.items() if name in values}
    if 'vref' in filled:
        filled.setdefault('reference', 'ground')
    return filled


def warn_about(kind, values, form):
    """Tell what the part cannot take of what was entered in a calculator."""
    warnings = []

    def compare(entered, name, is_limit, text):
        value = read_amount(form.get(entered, ''), FIELDS[name].unit)
        if value is not None and name in values and is_limit(value, float(values[name]['value'])):
            warnings.append(text.format(value_text(name, values[name]['value'])))

    if kind == 'led':
        compare('current', 'max_current_a', lambda one, limit: one > limit, 'This LED may get at most {}.')
    if kind == 'feedback':
        compare('vout', 'output_min_v', lambda one, limit: one < limit, 'This regulator gives at least {}.')
        compare('vout', 'output_max_v', lambda one, limit: one > limit, 'This regulator gives at most {}.')
    return warnings


# The other parts that a part needs.


def load_companions(component_id):
    rows = get_db().execute('SELECT * FROM part_companions WHERE component_id = ? ORDER BY id', (component_id,))
    return [dict(row) for row in rows]


def read_companion(form):
    """Return the columns of a companion from a form, or raise DataError."""
    errors = []
    kind = (form.get('type') or '').strip()
    if kind not in COMPANION_TYPES:
        raise DataError(f'Choose the type of the part: {", ".join(COMPANION_TYPES)}.')
    companion = dict.fromkeys(('value', 'highest', 'rating', 'part_id'))
    companion |= {'type': kind, 'purpose': (form.get('purpose') or '').strip()}
    companion['name'] = (form.get('name') or '').strip()
    companion['note'] = (form.get('note') or '').replace('\r\n', '\n').strip()
    if len(companion['note']) > MAX_NOTE:
        errors.append(f'The note can have at most {MAX_NOTE:,} characters.')
    if not companion['purpose']:
        errors.append('Enter what the part is for, such as "Decoupling, one at each VDD pin".')
    for name in ('purpose', 'name'):
        if len(companion[name]) > MAX_PURPOSE:
            errors.append(f'A text can have at most {MAX_PURPOSE} characters.')
    companion['quantity'] = whole_number(form.get('quantity') or '1')
    if companion['quantity'] is None or not 1 <= companion['quantity'] <= MAX_PIECES:
        errors.append(f'The quantity must be a whole number from 1 to {MAX_PIECES:,}.')
    companion['condition'] = (form.get('condition') or '').strip().removeprefix('=').strip()
    companion['formula'] = (form.get('formula') or '').strip().removeprefix('=').strip()
    for name, label in (('condition', 'The condition'), ('formula', 'The formula')):
        if len(companion[name]) > MAX_FORMULA:
            errors.append(f'{label} can have at most {MAX_FORMULA} characters.')
        elif companion[name] and (mistake := check_formula(companion[name])):
            errors.append(f'{label}: {mistake}')
    companion['tolerance_percent'] = None
    if text := (form.get('tolerance_percent') or '').strip().removesuffix('%').strip():
        try:
            tolerance = Decimal(text.replace(',', '.'))
        except ArithmeticError:
            tolerance = None
        if tolerance is None or not 0 <= tolerance <= 50:
            errors.append('The tolerance must be 0 to 50 percent.')
        else:
            companion['tolerance_percent'] = decimal_text(tolerance)
    if companion['formula'] and kind not in VALUE_COLUMNS:
        errors.append('Only resistors, capacitors and inductors have a value to work out.')
    companion['part_id'] = (form.get('part_id') or '').strip() or None
    if companion['part_id']:
        row = get_db().execute('SELECT id FROM components WHERE id = ?', (companion['part_id'],)).fetchone()
        if row is None:
            errors.append(f'{companion["part_id"]} is not in the inventory.')
    if kind in VALUE_COLUMNS:
        column, example = VALUE_COLUMNS[kind]
        for name, label in (('value', 'value'), ('highest', 'highest value')):
            text = (form.get(name) or '').strip()
            if text:
                companion[name] = read_companion_value(text, column, kind == 'Resistors')
                if companion[name] is None:
                    errors.append(f'Enter the {label} with its unit, such as {example}.')
        if not (form.get('value') or '').strip() and not companion['part_id'] and not companion['formula']:
            errors.append(f'Enter the value, such as {example}, or a formula that works it out.')
        if companion['value'] and companion['highest'] and Decimal(companion['value']) > Decimal(companion['highest']):
            errors.append('The highest value must not be below the value.')
        if text := (form.get('rating') or '').strip():
            if kind not in RATINGS:
                errors.append('Resistors have no lowest rating here.')
            else:
                companion['rating'] = read_companion_value(text, RATINGS[kind][0], RATINGS[kind][0] == 'voltage_v')
                if companion['rating'] is None:
                    errors.append(
                        f'Enter the lowest rating with its unit, such as {"16 V" if kind == "Capacitors" else "2 A"}.'
                    )
    elif not companion['name'] and not companion['part_id']:
        errors.append('Enter which part it is, such as "8 MHz crystal".')
    if errors:
        raise DataError(*dict.fromkeys(errors))
    if companion['part_id'] and not (companion['value'] or companion['name']):
        # Still says which part it was after that one is deleted.
        companion['name'] = companion['part_id']
    companion['source'], companion['page'] = read_origin(form)
    return companion


def read_companion_value(text, column, may_be_plain):
    word = ''.join(split_search(text))
    found = read_value(word).get(column)
    if found is None and may_be_plain and re.fullmatch(r'\d+(?:[.,]\d+)?', word):
        found = decimal_text(Decimal(word.replace(',', '.')))
    return found if found is not None and (Decimal(found) > 0 or column == 'resistance_ohm') else None


def add_companion(db, component_id, companion, agent=''):
    if companion['part_id'] == component_id:
        raise DataError('A part cannot go with itself.')
    columns = {**companion, 'component_id': component_id, 'agent': agent, 'is_checked': not agent}
    return db.execute(
        f'INSERT INTO part_companions ({", ".join(columns)}) VALUES ({", ".join("?" for _ in columns)})',
        list(columns.values()),
    ).lastrowid


def change_companion(db, component_id, companion_id, companion):
    """Save what the user typed. It is theirs from then on. Return whether there was such a companion."""
    if companion['part_id'] == component_id:
        raise DataError('A part cannot go with itself.')
    columns = {**companion, 'agent': '', 'is_checked': 1}
    return db.execute(
        f'UPDATE part_companions SET {", ".join(f"{name} = ?" for name in columns)} WHERE id = ? AND component_id = ?',
        (*columns.values(), companion_id, component_id),
    ).rowcount


def replace_agent_companions(db, component_id, companions, agent):
    """Replace what agents listed and nobody checked. Return how many of the new ones the user already has."""
    db.execute('DELETE FROM part_companions WHERE component_id = ? AND is_checked = 0', (component_id,))
    kept = load_companions(component_id)
    if len(kept) + len(companions) > MAX_COMPANIONS:
        raise DataError(f'A part can have at most {MAX_COMPANIONS} companions.')

    def key(row):
        return row['type'], row['value'], row['name'].casefold(), row['purpose'].casefold()

    known = {key(row) for row in kept}
    new = [companion for companion in companions if key(companion) not in known]
    for companion in new:
        add_companion(db, component_id, companion, agent)
    return len(companions) - len(new)


def companion_text(companion):
    """Return what to look for, such as "10 μF to 22 μF, at least 16 V"."""
    column = VALUE_COLUMNS.get(companion['type'], ('',))[0]
    texts = []
    if companion.get('formula') and not companion['value']:
        texts.append(f'= {companion["formula"]}')
    if companion['value']:
        text = format_value(column, companion['value'])
        if companion['highest'] and companion['highest'] != companion['value']:
            text += f' to {format_value(column, companion["highest"])}'
        texts.append(text)
    if companion['name']:
        texts.append(companion['name'])
    if companion['rating']:
        texts.append(f'at least {format_value(RATINGS[companion["type"]][0], companion["rating"])}')
    text = ', '.join(texts)
    if companion.get('condition'):
        text += f', only if {companion["condition"]}'
    return text


def companion_form(companion):
    """Return a companion the way it is typed into the form."""
    column = VALUE_COLUMNS.get(companion['type'], ('',))[0]
    texts = {name: format_value(column, companion[name]) if companion[name] else '' for name in ('value', 'highest')}
    rating = format_value(RATINGS[companion['type']][0], companion['rating']) if companion['rating'] else ''
    return {
        **{
            name: companion.get(name) or ''
            for name in (
                'type',
                'name',
                'purpose',
                'note',
                'source',
                'part_id',
                'condition',
                'formula',
                'tolerance_percent',
            )
        },
        **texts,
        'rating': rating,
        'quantity': str(companion['quantity']),
        'page': str(companion['page'] or ''),
    }


def match_companions(component_id, units=1, size=''):
    """Return what a part needs around it for a number of units, each with the parts in stock that suit it, best first.

    A part of the stock that one companion takes is no longer there for the next.
    """
    companions = load_companions(component_id)
    everything = find_components({})[0] if companions else []
    left = {component['id']: component['quantity'] for component in everything}
    rows = []
    for companion in companions:
        needed = companion['quantity'] * units
        choices = find_choices(companion, everything, left, needed, size)
        best = choices[0] if choices else None
        taken = min(needed, left[best['id']]) if best else 0
        if best:
            left[best['id']] -= taken
        rows.append(
            {
                'id': companion['id'],
                'type': companion['type'],
                'text': companion_text(companion),
                'purpose': companion['purpose'],
                'note': companion['note'],
                'quantity': companion['quantity'],
                'needed': needed,
                'missing': needed - taken,
                'choices': choices,
                'search': search_for(companion),
                'form': companion_form(companion),
                **describe_origin(companion),
            }
        )
    return rows


def find_choices(companion, everything, left, needed, size):
    if companion['part_id']:
        return [{**part, 'unchecked': []} for part in everything if part['id'] == companion['part_id']]
    if not companion['value']:
        return []
    column = VALUE_COLUMNS[companion['type']][0]
    lowest, highest = Decimal(companion['value']), Decimal(companion['highest'] or companion['value'])
    rating, unit = RATINGS.get(companion['type'], ('', ''))
    found = []
    for part in everything:
        if part['component_type'] != companion['type'] or not part[column] or left[part['id']] <= 0:
            continue
        if not lowest <= Decimal(part[column]) <= highest:
            continue
        unchecked = []
        if companion['rating']:
            if not part[rating]:
                unchecked.append({'V': 'Voltage', 'A': 'Current'}[unit])
            elif Decimal(part[rating]) < Decimal(companion['rating']):
                continue
        found.append({**part, 'unchecked': unchecked})
    wanted = size.casefold()
    found.sort(
        key=lambda part: (
            left[part['id']] < needed,
            bool(wanted) and (part['size_code'] or '').casefold() != wanted,
            len(part['unchecked']),
            Decimal(part[column]) - lowest,
            -left[part['id']],
        )
    )
    return found[:SHOWN_CHOICES]


def search_for(companion):
    """Return what to look for at a supplier, like the calculators do. Others have no such search."""
    if not companion['value']:
        return None
    search = {'component_type': companion['type']}
    if companion['type'] == 'Resistors':
        return search | {'resistance_ohm': companion['value']}
    name, split = {
        'Capacitors': ('capacitance', capacitance_input),
        'Inductors': ('inductance', inductance_input),
    }[companion['type']]
    number, unit = split(companion['value'])
    return search | {name: number, f'{name}_unit': unit}
