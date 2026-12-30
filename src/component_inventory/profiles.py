"""The power profile of a part or a project: what it needs and gives when it is in a project.

A profile has parameters, which each project can set, inputs that take power from rails, outputs that make rails, and a
script. Every field holds a value with its unit, such as 20 mA, or a formula that starts with =, such as
=params.vout * 1.05 or =inputs.VIN.voltage - 0.3. Formulas and scripts work in volts, amperes, ohms and farads.

A part without a profile of its own has one that follows from its datasheet values, so a regulator with its values
still makes its rail. The first input is the one that older versions knew as the rail of the part, and the first output
makes the rail that they knew.
"""

import json
import math
import re
from decimal import Decimal

from .scripting import (
    MAX_SOURCE,
    Builtin,
    Interpreter,
    Record,
    ScriptError,
    check_formula,
    check_script,
    is_number,
    parse_formula,
    parse_script,
    show_plain,
)
from .units import decimal_text

MAX_PARAMS = 20
MAX_INPUTS = 10
MAX_OUTPUTS = 10
MAX_LABEL = 60
MAX_KEY = 30
MAX_TEXT = 200
MAX_CHOICES = 20
MAX_WARNINGS = 20
MAX_SCRIPT_COMPANIONS = 50
# An output that gives the voltage of its input, such as a pin of a microcontroller or a load switch.
PASSTHROUGH = 'passthrough'
OUTPUT_KINDS = {
    'source': 'Power source',
    'linear': 'Linear regulator',
    'switching': 'Switching regulator',
    PASSTHROUGH: 'Passes its input on (pin, load switch)',
}
PARAM_KINDS = ('number', 'choice', 'flag')
UNITS = ('', 'V', 'A', 'Ω', 'F', 'H', 'Hz', 'W', '%', 's')
UNIT_WORDS = {'Ω': r'(?:ohms?|Ω|r)', 'Hz': 'hz', 'V': 'v', 'A': 'a', 'F': 'f', 'H': 'h', 'W': 'w', '%': '%', 's': 's'}
PREFIXES = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3, '': 1, 'k': 1e3, 'M': 1e6, 'G': 1e9}
NUMBER = r'[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:e[+-]?\d+)?'
YES = ('yes', 'true', 'on', '1')
NO = ('no', 'false', 'off', '0', '')
# The fields of inputs and outputs: their unit, and the range a typed value may have.
FIELD_UNITS = {
    'min_v': ('V', 0, 10_000),
    'max_v': ('V', 0, 10_000),
    'current': ('A', 0, 1000),
    'sleep_current': ('A', 0, 1000),
    'active_percent': ('%', 0, 100),
    'voltage': ('V', 0, 10_000),
    'max_current': ('A', 0, 1000),
    'efficiency': ('%', 1, 100),
    'own_current': ('A', 0, 1000),
    'battery_mah': ('', 0, 10_000_000),
}
INPUT_FIELDS = ('min_v', 'max_v', 'current', 'sleep_current', 'active_percent')
OUTPUT_FIELDS = ('voltage', 'max_current', 'efficiency', 'own_current', 'battery_mah')
FIELD_LABELS = {
    'min_v': 'Lowest voltage',
    'max_v': 'Highest voltage',
    'current': 'Current while active',
    'sleep_current': 'Current asleep',
    'active_percent': 'Time active',
    'voltage': 'Voltage',
    'max_current': 'Most current it gives',
    'efficiency': 'Efficiency',
    'own_current': 'Current it uses itself',
    'battery_mah': 'Battery capacity',
}
# For a switching regulator whose datasheet values have none.
USUAL_EFFICIENCY = '85'


class ProfileError(Exception):
    """A profile that cannot be saved, with messages meant for the user."""

    def __init__(self, *messages):
        super().__init__(' '.join(messages))
        self.messages = messages


def empty_profile():
    return {'params': [], 'inputs': [], 'outputs': [], 'script': ''}


def is_formula(text):
    return isinstance(text, str) and text.strip().startswith('=')


def read_quantity(text, unit):
    """Read a number such as 3.3, 3V3, 4k7, 100nF or 20 mA in a unit, or return None.

    A current without any letter is in milliamperes, as in most datasheets of small parts: 20 is 20 mA.
    """
    text = re.sub(r'\s', '', str(text)).replace('µ', 'u').replace('μ', 'u')
    if not text:
        return None
    words = UNIT_WORDS.get(unit)
    # Not e, which makes 1e5 a number with an exponent.
    if match := re.fullmatch(r'(\d+)([a-df-zA-DF-Z])(\d+)', text):
        # The letter takes the place of the decimal point, as in 4k7, 3V3 or 2R2.
        number, letter = f'{match[1]}.{match[3]}', match[2]
        if words and re.fullmatch(words, letter, re.IGNORECASE):
            letter = ''
        has_letters = True
    else:
        bare = re.sub(rf'(?:{words})$', '', text, flags=re.IGNORECASE) if words else text
        match = re.fullmatch(rf'({NUMBER})([pnumkKMG]?)', bare, re.IGNORECASE)
        if not match:
            return None
        number, letter = match[1], match[2]
        has_letters = bare != text or bool(letter)
    if letter in ('K', 'k'):
        letter = 'k'
    elif letter in ('m', 'M'):
        # Only for resistance does the size of the letter matter. Nobody means megavolts or millihertz.
        letter = 'M' if unit == 'Hz' or (unit in ('Ω', '') and letter == 'M') else 'm'
    elif letter in ('r', 'R') and unit == 'Ω':
        letter = ''
    elif letter in ('g', 'G'):
        letter = 'G'
    else:
        letter = letter.lower()
    if letter not in PREFIXES:
        return None
    try:
        value = float(number.replace(',', '.')) * PREFIXES[letter]
    except ValueError:
        return None
    if unit == 'A' and not has_letters:
        value /= 1000
    return value if math.isfinite(value) else None


def show_quantity(value, unit):
    """Return a number with a prefix that suits its size, such as 16.4 mA."""
    if value is None:
        return ''
    if not is_number(value):
        return show_plain(value)
    if unit in ('', '%') or not value:
        text = f'{value:.4g}'
        return f'{text}%' if unit == '%' else f'{text} {unit}'.strip()
    if unit == 'V' and 0.1 <= abs(value) < 1000:
        return f'{value:.4g} V'
    steps = ((1e9, 'G'), (1e6, 'M'), (1e3, 'k'), (1, ''), (1e-3, 'm'), (1e-6, 'µ'), (1e-9, 'n'), (1e-12, 'p'))
    factor, prefix = next((step for step in steps if abs(value) >= step[0] * 0.99995), steps[-1])
    return f'{value / factor:.4g} {prefix}{unit}'


def number_text(value):
    """Return a result as the decimal text that the app stores, with no more digits than make sense."""
    if value is None:
        return None
    return decimal_text(Decimal(f'{float(value):.9g}'))


# Reading a profile that the user or an agent typed.


def read_profile(raw):
    """Return a profile with every text checked, or raise ProfileError. Formulas and the script are only read."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ProfileError('The profile is not JSON.') from None
    if not isinstance(raw, dict):
        raise ProfileError('The profile must be an object with params, inputs, outputs and script.')
    unknown = set(raw) - {'params', 'inputs', 'outputs', 'script'}
    if unknown:
        raise ProfileError(f'A profile has params, inputs, outputs and script, not {", ".join(sorted(unknown))}.')
    errors = []
    params = read_rows(raw, 'params', MAX_PARAMS, read_param, errors)
    inputs = read_rows(raw, 'inputs', MAX_INPUTS, read_input, errors)
    keys = {row['key'] for row in inputs}
    outputs = read_rows(raw, 'outputs', MAX_OUTPUTS, lambda row, label: read_output(row, label, keys), errors)
    script = raw.get('script') or ''
    if not isinstance(script, str):
        errors.append('The script must be a text.')
        script = ''
    script = script.replace('\r\n', '\n').strip('\n')
    if len(script) > MAX_SOURCE:
        errors.append(f'The script can have at most {MAX_SOURCE:,} characters.')
    elif script.strip() and (mistake := check_script(script)):
        errors.append(f'Script: {mistake}')
    for name, rows in (('parameter', params), ('input', inputs), ('output', outputs)):
        seen = set()
        for row in rows:
            if row['key'] in seen:
                errors.append(f'Two {name}s are called {row["key"]}. Give each its own name.')
            seen.add(row['key'])
    if errors:
        raise ProfileError(*dict.fromkeys(errors))
    return {'params': params, 'inputs': inputs, 'outputs': outputs, 'script': script}


def read_rows(raw, name, limit, read, errors):
    rows = raw.get(name) or []
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append(f'{name} must be a list of objects.')
        return []
    if len(rows) > limit:
        errors.append(f'A profile can have at most {limit} {name}.')
        return []
    found = []
    for index, row in enumerate(rows, 1):
        label = f'{name.capitalize()[:-1]} {index}'
        try:
            found.append(read(row, label))
        except ProfileError as error:
            errors.extend(error.messages)
    return found


def text_of(row, name, limit=MAX_TEXT):
    value = row.get(name)
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    if isinstance(value, (int, float)):
        return show_plain(value)
    if not isinstance(value, str):
        raise ProfileError(f'{name} must be a text.')
    value = value.strip()
    if len(value) > limit:
        raise ProfileError(f'{name} can have at most {limit} characters.')
    return value


def read_key(row, label):
    key = text_of(row, 'key', MAX_KEY)
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) or key.startswith('__'):
        raise ProfileError(
            f'{label}: its key must be a short name of letters, digits and _, starting with a letter, such as VIN.'
        )
    return key


def read_param(row, label):
    key = read_key(row, label)
    label = text_of(row, 'label', MAX_LABEL) or key
    kind = text_of(row, 'kind') or 'number'
    if kind not in PARAM_KINDS:
        raise ProfileError(f'{label}: its kind is one of {", ".join(PARAM_KINDS)}.')
    unit = text_of(row, 'unit')
    if unit in ('ohm', 'ohms', 'R'):
        unit = 'Ω'
    if kind == 'number' and unit not in UNITS:
        raise ProfileError(f'{label}: its unit is one of {", ".join(unit or "none" for unit in UNITS)}.')
    choices = row.get('choices') or []
    if kind == 'choice':
        if not isinstance(choices, list) or not 2 <= len(choices) <= MAX_CHOICES:
            raise ProfileError(f'{label}: a choice needs 2 to {MAX_CHOICES} choices.')
        choices = [text_of({'choice': choice}, 'choice', MAX_LABEL) for choice in choices]
        if len(set(choices)) != len(choices) or '' in choices:
            raise ProfileError(f'{label}: each choice must be there once, and not empty.')
    else:
        choices = []
    param = {'key': key, 'label': label, 'kind': kind, 'unit': unit if kind == 'number' else '', 'choices': choices}
    param['default'] = text_of(row, 'default')
    param['hint'] = text_of(row, 'hint')
    try:
        param_value(param, param['default'])
    except ProfileError as error:
        raise ProfileError(f'{label}: the default is wrong. {error}') from None
    return param


def param_value(param, text):
    """Return what a formula gets for a parameter: a number in its unit, a choice, True or False, or None."""
    text = (text or '').strip()
    if param['kind'] == 'flag':
        if text.casefold() in YES:
            return True
        if text.casefold() in NO:
            return False
        raise ProfileError(f'{param["label"]} is yes or no.')
    if param['kind'] == 'choice':
        if not text:
            return param['choices'][0]
        if text not in param['choices']:
            raise ProfileError(f'{param["label"]} is one of {", ".join(param["choices"])}.')
        return text
    if not text:
        return None
    value = read_quantity(text, param['unit'])
    if value is None:
        example = {'V': '3.3 V', 'A': '20 mA', 'Ω': '4k7', 'F': '100nF', 'H': '10uH', 'Hz': '8 MHz', '%': '80%'}
        raise ProfileError(f'{param["label"]}: enter a number such as {example.get(param["unit"], "12")}.')
    return value


def read_field(row, name, label, errors):
    text = text_of(row, name)
    if not text:
        return ''
    if is_formula(text):
        if mistake := check_formula(text.strip()[1:]):
            errors.append(f'{label}, {FIELD_LABELS[name].lower()}: {mistake}')
        return text
    unit, lowest, highest = FIELD_UNITS[name]
    value = read_quantity(text, unit)
    if value is None or not lowest <= value <= highest:
        example = {'V': '3.3 V', 'A': '20 mA', '%': '85'}.get(unit, '1200')
        errors.append(f'{label}, {FIELD_LABELS[name].lower()}: enter a value such as {example}, or a formula with =.')
    return text


def read_input(row, label):
    errors = []
    key = read_key(row, label)
    found = {'key': key, 'label': text_of(row, 'label', MAX_LABEL) or key}
    for name in INPUT_FIELDS:
        found[name] = read_field(row, name, found['label'], errors)
    if errors:
        raise ProfileError(*errors)
    return found


def read_output(row, label, inputs):
    errors = []
    key = read_key(row, label)
    found = {'key': key, 'label': text_of(row, 'label', MAX_LABEL) or key}
    found['kind'] = text_of(row, 'kind')
    if found['kind'] not in (*OUTPUT_KINDS, ''):
        errors.append(f'{found["label"]}: its kind is source, linear, switching or passthrough.')
    found['from'] = text_of(row, 'from')
    if found['kind'] == 'source':
        found['from'] = ''
    elif found['from'] and found['from'] not in inputs:
        errors.append(f'{found["label"]}: there is no input {found["from"]} for it to come from.')
    for name in OUTPUT_FIELDS:
        found[name] = read_field(row, name, found['label'], errors)
    if errors:
        raise ProfileError(*errors)
    return found


def read_line_params(profile, raw):
    """Return the parameters that a project sets for one of its parts, as texts. Unknown ones are refused."""
    if raw in (None, ''):
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ProfileError('The parameters must be an object.') from None
    if not isinstance(raw, dict):
        raise ProfileError('The parameters must be an object, such as {"vout": "5 V"}.')
    params = {param['key']: param for param in profile['params']}
    found, errors = {}, []
    for key, value in raw.items():
        if key not in params:
            errors.append(f'There is no parameter {key}. There are: {", ".join(params) or "none"}.')
            continue
        text = text_of({'value': value}, 'value')
        if not text:
            continue
        try:
            param_value(params[key], text)
        except ProfileError as error:
            errors.extend(error.messages)
            continue
        found[key] = text
    if errors:
        raise ProfileError(*errors)
    return found


# The profile that follows from datasheet values.


def derive_profile(values, regulator_type=''):
    """Return the profile that the datasheet values of a part, or the values a project gives, stand for.

    values has the stored texts by their names, as part_data keeps them.
    """
    profile = empty_profile()
    if 'source_v' in values or 'source_max_a' in values or 'battery_ah' in values:
        output = blank_output('OUT', 'Output', 'source')
        output |= {
            'voltage': values.get('source_v', ''),
            'max_current': amperes(values.get('source_max_a')),
            'battery_mah': decimal_text(Decimal(values['battery_ah']) * 1000) if 'battery_ah' in values else '',
        }
        profile['outputs'] = [output]
        return profile
    regulator_names = (
        'regulator_type',
        'input_min_v',
        'input_max_v',
        'output_max_a',
        'output_v',
        'output_min_v',
        'output_max_v',
        'efficiency_percent',
        'own_current_a',
        'reference_v',
    )
    if any(name in values for name in regulator_names):
        kind = values.get('regulator_type') or regulator_type
        profile['inputs'] = [
            {
                **blank_input('VIN', 'Input'),
                'min_v': values.get('input_min_v', ''),
                'max_v': values.get('input_max_v', ''),
            }
        ]
        output = blank_output('VOUT', 'Output', kind, 'VIN')
        output |= {
            'voltage': values.get('output_v', ''),
            'max_current': amperes(values.get('output_max_a')),
            'own_current': amperes(values.get('own_current_a')),
        }
        if kind == 'switching':
            output['efficiency'] = values.get('efficiency_percent') or USUAL_EFFICIENCY
        if not output['voltage'] and ('output_min_v' in values or 'reference_v' in values):
            # It can be set: each project says what it should give.
            profile['params'] = [
                {
                    'key': 'vout',
                    'label': 'Output voltage',
                    'kind': 'number',
                    'unit': 'V',
                    'choices': [],
                    'default': '',
                    'hint': ' to '.join(
                        f'{values[name]} V' for name in ('output_min_v', 'output_max_v') if name in values
                    ),
                }
            ]
            output['voltage'] = '=params.vout'
        profile['outputs'] = [output]
        return profile
    if 'supply_min_v' in values or 'supply_max_v' in values:
        profile['inputs'] = [
            {
                **blank_input('VDD', 'Supply'),
                'min_v': values.get('supply_min_v', ''),
                'max_v': values.get('supply_max_v', ''),
            }
        ]
    return profile


def amperes(value):
    return f'{value} A' if value else ''


def blank_input(key, label):
    return {'key': key, 'label': label, **dict.fromkeys(INPUT_FIELDS, '')}


def blank_output(key, label, kind, source=''):
    return {'key': key, 'label': label, 'kind': kind, 'from': source, **dict.fromkeys(OUTPUT_FIELDS, '')}


# Working out what a profile needs and gives in one place of a project.


class Effects:
    """What a script says with draw, provide, companion and warn."""

    def __init__(self, profile):
        self.inputs = {row['key'] for row in profile['inputs']}
        self.outputs = {row['key'] for row in profile['outputs']}
        self.draws, self.provides, self.companions, self.warnings = {}, {}, [], []

    def builtins(self):
        return {
            'draw': Builtin('draw', self.draw),
            'provide': Builtin('provide', self.provide),
            'companion': Builtin('companion', self.companion),
            'warn': Builtin('warn', self.warn),
        }

    def draw(self, input_key, current=None, sleep=None, active=None):
        if input_key not in self.inputs:
            raise ScriptError(f'draw: there is no input {input_key}. There are: {", ".join(self.inputs) or "none"}.')
        found = self.draws.setdefault(input_key, {})
        for name, value in (('current', current), ('sleep_current', sleep), ('active_percent', active)):
            if value is not None:
                found[name] = checked(value, name, f'draw {input_key}')

    def provide(self, output_key, voltage=None, max_current=None, efficiency=None):
        if output_key not in self.outputs:
            known = ', '.join(self.outputs) or 'none'
            raise ScriptError(f'provide: there is no output {output_key}. There are: {known}.')
        found = self.provides.setdefault(output_key, {})
        for name, value in (('voltage', voltage), ('max_current', max_current), ('efficiency', efficiency)):
            if value is not None:
                found[name] = checked(value, name, f'provide {output_key}')

    def companion(self, type, value=None, purpose='', quantity=1, highest=None, rating=None, name=''):
        if len(self.companions) >= MAX_SCRIPT_COMPANIONS:
            raise ScriptError(f'A script can add at most {MAX_SCRIPT_COMPANIONS} companions.')
        if type not in ('Resistors', 'Capacitors', 'Inductors', 'Others'):
            raise ScriptError('companion: the type is Resistors, Capacitors, Inductors or Others.')
        for amount in (value, highest, rating):
            if amount is not None and (not is_number(amount) or amount < 0):
                raise ScriptError('companion: the value, highest and rating are numbers, such as 10e3 for 10 kΩ.')
        if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 1000:
            raise ScriptError('companion: the quantity is a whole number from 1 to 1000.')
        if type != 'Others' and value is None:
            raise ScriptError('companion: a resistor, capacitor or inductor needs its value.')
        self.companions.append(
            {
                'type': type,
                'value': value,
                'highest': highest,
                'rating': rating,
                'name': show_plain(name)[:MAX_TEXT],
                'purpose': show_plain(purpose)[:MAX_TEXT],
                'quantity': quantity,
            }
        )

    def warn(self, text):
        if len(self.warnings) < MAX_WARNINGS:
            self.warnings.append(show_plain(text)[:MAX_TEXT])


def checked(value, name, label):
    if value is None:
        return None
    if not is_number(value):
        raise ScriptError(f'{label}: {FIELD_LABELS[name].lower()} must be a number, not {show_plain(value)}.')
    unit, lowest, highest = FIELD_UNITS[name]
    if not lowest <= value <= highest:
        raise ScriptError(f'{label}: {FIELD_LABELS[name].lower()} {show_quantity(value, unit)} cannot be right.')
    return float(value)


def make_names(profile, place):
    """Return what formulas and the script can read, from what a project knows about one of its parts.

    place has params (texts by key), inputs ({key: {voltage, rail}}), outputs ({key: {current, average, voltage,
    rail}}), values (datasheet values as numbers), pieces and part ({id, description}).
    """
    params = {}
    problems = []
    typed = place.get('params') or {}
    for param in profile['params']:
        try:
            params[param['key']] = param_value(param, typed.get(param['key'], param['default']))
        except ProfileError as error:
            problems.extend(error.messages)
            params[param['key']] = None
    inputs = {
        row['key']: Record(
            f'inputs.{row["key"]}',
            {
                'voltage': place.get('inputs', {}).get(row['key'], {}).get('voltage'),
                'rail': place.get('inputs', {}).get(row['key'], {}).get('rail'),
                'connected': place.get('inputs', {}).get(row['key'], {}).get('voltage') is not None,
            },
        )
        for row in profile['inputs']
    }
    outputs = {
        row['key']: Record(
            f'outputs.{row["key"]}',
            {
                'current': place.get('outputs', {}).get(row['key'], {}).get('current', 0.0),
                'average': place.get('outputs', {}).get(row['key'], {}).get('average', 0.0),
                'voltage': place.get('outputs', {}).get(row['key'], {}).get('voltage'),
                'rail': place.get('outputs', {}).get(row['key'], {}).get('rail'),
            },
        )
        for row in profile['outputs']
    }
    part = place.get('part') or {}
    names = {
        'params': Record('params', params),
        'inputs': Record('inputs', inputs),
        'outputs': Record('outputs', outputs),
        'values': Record('values', place.get('values') or {}),
        'pieces': place.get('pieces', 1),
        'part': Record('part', {'id': part.get('id', ''), 'description': part.get('description', '')}),
    }
    return names, problems


def evaluate(profile, place):
    """Work out what a profile needs and gives in one place of a project. Mistakes become problems, never errors.

    Return inputs and outputs with numbers in volts, amperes and percent, or None where nothing is known, what the
    script adds as companions, its warnings, the problems with their field, and the names that companion formulas can
    use.
    """
    names, problems = make_names(profile, place)
    effects = Effects(profile)
    builtins = {**effects.builtins(), **unit_builtins()}
    variables = {}
    if profile['script'].strip():
        try:
            interpreter = Interpreter(names, builtins)
            variables = interpreter.run(parse_script(profile['script']))
        except ScriptError as error:
            problems.append(f'Script: {error}')
            # A script that stopped halfway adds nothing, so that the profile is the same as without it.
            effects.draws.clear()
            effects.provides.clear()
            effects.companions.clear()
            variables = {}
    env = {**names, **{key: value for key, value in variables.items() if key not in names}}

    def field(row, name, label):
        text = row.get(name, '')
        if not text:
            return None
        if is_formula(text):
            try:
                value = Interpreter(env, unit_builtins()).evaluate(parse_formula(text.strip()[1:]))
            except ScriptError as error:
                problems.append(f'{label}, {FIELD_LABELS[name].lower()}: {error}')
                return None
            if value is None:
                return None
            if isinstance(value, bool) or not is_number(value):
                problems.append(f'{label}, {FIELD_LABELS[name].lower()}: the formula gives {show_plain(value)}.')
                return None
            unit, lowest, highest = FIELD_UNITS[name]
            if not lowest <= value <= highest:
                problems.append(f'{label}, {FIELD_LABELS[name].lower()}: {show_quantity(value, unit)} cannot be right.')
                return None
            return float(value)
        unit = FIELD_UNITS[name][0]
        return read_quantity(text, unit)

    inputs = {}
    for row in profile['inputs']:
        found = {name: field(row, name, row['label']) for name in INPUT_FIELDS}
        found.update(effects.draws.get(row['key'], {}))
        inputs[row['key']] = found
    outputs = {}
    for row in profile['outputs']:
        found = {name: field(row, name, row['label']) for name in OUTPUT_FIELDS}
        found.update(effects.provides.get(row['key'], {}))
        if row['kind'] == PASSTHROUGH and found['voltage'] is None and profile['inputs']:
            source = row['from'] or profile['inputs'][0]['key']
            found['voltage'] = place.get('inputs', {}).get(source, {}).get('voltage')
        found |= {'kind': row['kind'], 'from': row['from'], 'label': row['label']}
        outputs[row['key']] = found
    return {
        'inputs': inputs,
        'outputs': outputs,
        'companions': effects.companions,
        'warnings': effects.warnings,
        'problems': problems,
        'names': env,
    }


def unit_builtins():
    return {
        'parse': Builtin('parse', script_parse),
        'fmt': Builtin('fmt', lambda value, unit='': show_quantity(value, unit)),
    }


def script_parse(text, unit=''):
    if not isinstance(text, str):
        raise ScriptError('parse needs a text, such as parse("4k7", "Ω").')
    if unit not in UNITS:
        raise ScriptError(f'parse knows the units {", ".join(unit or "none" for unit in UNITS)}.')
    value = read_quantity(text, unit)
    if value is None:
        raise ScriptError(f'parse cannot read {text!r} as {unit or "a number"}.')
    return value


def evaluate_condition(text, names):
    """Tell whether a companion is needed here. An empty condition always is. Return (is_needed, problem)."""
    text = (text or '').strip().removeprefix('=')
    if not text:
        return True, None
    try:
        value = Interpreter(names, unit_builtins()).evaluate(parse_formula(text))
    except ScriptError as error:
        return False, f'Condition: {error}'
    return bool(value), None


def evaluate_amount(text, names):
    """Return what a formula of a companion gives: a number, or a list of the lowest and the highest one."""
    try:
        value = Interpreter(names, unit_builtins()).evaluate(parse_formula(text.strip().removeprefix('=')))
    except ScriptError as error:
        return None, str(error)
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(is_number(item) for item in value):
        low, high = sorted(float(item) for item in value)
        if low <= 0:
            return None, 'The formula must give values above zero.'
        return (low, high), None
    if is_number(value) and value > 0:
        return float(value), None
    if value is None:
        return None, None
    return None, f'The formula gives {show_plain(value)}, not a value above zero.'


def describe_profile(profile):
    """Return a short text of what a profile has, such as "2 inputs, 1 output, a script"."""
    parts = []
    for name, rows in (('input', profile['inputs']), ('output', profile['outputs']), ('parameter', profile['params'])):
        if rows:
            parts.append(f'{len(rows)} {name}{"" if len(rows) == 1 else "s"}')
    if profile['script'].strip():
        parts.append('a script')
    return ', '.join(parts) or 'nothing'
