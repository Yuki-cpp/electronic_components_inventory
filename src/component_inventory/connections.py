"""Which chips of a project talk to each other, and whether that can work: their voltages and I2C addresses.

A connection is a bus or a group of signals with any number of chips on it. Each piece of a part is on it by itself, as
two of the same sensor need two addresses. A chip can be behind a level shifter or a multiplexer, which is a part of the
project too. What is behind the same channel of the same part is one segment, with one voltage and its own pull-up
resistors.
"""

import re
from decimal import Decimal

from .calculators import show
from .database import get_db
from .i2c import is_reserved, multiplexer_channels, read_addresses, usual_addresses
from .parts import find_components
from .profiles import number_text
from .project_power import connection_key, evaluate_project, load_connections, output_columns

KINDS = {'i2c': 'I²C bus', 'spi': 'SPI bus', 'uart': 'UART (serial)', 'other': 'Other signals'}
# The first one is what a chip gets unless something else is chosen.
BUS_ROLES = {'device': 'Device', 'controller': 'Controller'}
SIGNAL_ROLES = {'both': 'Sends and listens', 'sends': 'Only sends', 'listens': 'Only listens'}
ROLES = {'i2c': BUS_ROLES, 'spi': BUS_ROLES, 'uart': SIGNAL_ROLES, 'other': SIGNAL_ROLES}
# How long a signal of an I2C bus may take to rise, in seconds, by its speed in kHz.
RISE_TIMES = {100: 1000e-9, 400: 300e-9, 1000: 120e-9}
USUAL_SPEED = 100
# What a chip must be able to sink on an I2C bus, and up to which voltage that counts as low.
SINK_A = 3e-3
LOW_V = 0.4
# A guess at the capacitance of a bus: what each chip adds, and the traces.
CHIP_F = 10e-12
TRACES_F = 30e-12
# What the pins of most chips stand above their supply, and which part of it they read as high.
ABOVE_SUPPLY = 0.3
HIGH_PART = 0.7
# Rounding, and what a supply is off anyway.
CLOSE_V = 0.05
MAX_CONNECTIONS = 50
MAX_CHIPS = 64
MAX_CHOICES = 5
MAX_STEPS = 20_000
CONTROLLER = re.compile(
    r'\bmcu\b|microcontroller|\bsoc\b|\besp(32|8266)|\brp20\d0|\brp235\d|\bstm32|\bat(mega|tiny|sam)|\bnrf5\d|arduino|raspberry'
)
SHIFTER = re.compile(
    r'level[ -]?(shift|translat|convert)|logic[ -]level|voltage[ -]level|\btran?slt?r\b|\btrnsltr\b|\btranslators?\b'
    r'|\b(txs|txb|tca9406|pca9306|(pca|tca)951[5-7]|lsf010|gtl20\d\d|sn74(lvc|avc)\dt|74(lvc|avc)\w*t45|bss138)'
)
# These only work with signals that a chip drives both ways, which I2C does not do.
NOT_FOR_I2C = re.compile(r'\btxb|\d?t45|\d?t245|\btxu|unidir')
MOSFET = re.compile(r'\bbss138')
# They have 10 kΩ on each side built in.
WITH_PULLUPS = re.compile(r'\btxs01')
SHIFTER_PULLUP = 10_000


def words_of(line):
    return f'{line["component_id"] or line["part_number"]} {line.get("full_description") or ""}'.casefold()


def value_of(state, name):
    return state['values'].get(name)


# Saving and loading.


def load_rows(project_id):
    """Return the connections of a project, each with its chips and pull-up resistors as they are saved."""
    db = get_db()
    found = {
        row['id']: {**dict(row), 'parts': [], 'pullups': []}
        for row in db.execute('SELECT * FROM project_connections WHERE project_id = ? ORDER BY id', (project_id,))
    }
    for table, name in (('connection_parts', 'parts'), ('connection_pullups', 'pullups')):
        for row in db.execute(
            f"""SELECT {table}.* FROM {table} JOIN project_connections ON project_connections.id = connection_id
            WHERE project_id = ? ORDER BY {table}.rowid""",
            (project_id,),
        ):
            found[row['connection_id']][name].append(dict(row))
    return list(found.values())


def put_part(db, connection_id, row):
    """Add a chip to a connection, or change it."""
    row = {'connection_id': connection_id, **row}
    changes = [name for name in row if name not in ('connection_id', 'line_id', 'piece')]
    db.execute(
        f'INSERT INTO connection_parts ({", ".join(row)}) VALUES ({", ".join("?" for _ in row)}) '
        'ON CONFLICT (connection_id, line_id, piece) DO UPDATE SET '
        f'{", ".join(f"{name} = excluded.{name}" for name in changes)}',
        list(row.values()),
    )


def save_of_line(db, line_id):
    """Return everything that is saved about a line of a project here, so that Undo can bring it back."""
    return {
        'parts': [dict(row) for row in db.execute('SELECT * FROM connection_parts WHERE line_id = ?', (line_id,))],
        'pullups': [
            dict(row)
            for row in db.execute(
                'SELECT * FROM connection_pullups WHERE line_id = ? OR through_id = ?', (line_id, line_id)
            )
        ],
        'behind': [
            {name: row[name] for name in ('connection_id', 'line_id', 'piece')}
            for row in db.execute('SELECT * FROM connection_parts WHERE through_id = ?', (line_id,))
        ],
        'line_id': line_id,
    }


def restore_line(db, project_id, line_id, saved):
    """Bring back what save_of_line returned, for the line that takes the place of the old one. What came from outside
    is only used where it fits."""
    if not isinstance(saved, dict):
        return
    old = saved.get('line_id')
    connections = {
        row['id']: row['kind']
        for row in db.execute('SELECT id, kind FROM project_connections WHERE project_id = ?', (project_id,))
    }
    lines = {row['id'] for row in db.execute('SELECT id FROM project_parts WHERE project_id = ?', (project_id,))}

    def rows(name):
        found = saved.get(name)
        found = [row for row in found if isinstance(row, dict)] if isinstance(found, list) else []
        return [row for row in found if is_whole(row.get('connection_id')) and row['connection_id'] in connections]

    def line_of(value):
        value = line_id if value == old else value
        return value if is_whole(value) and value in lines else None

    for row in rows('parts'):
        if not is_whole(row.get('piece')) or row['piece'] < 1:
            continue
        kind = connections[row['connection_id']]
        try:
            address = ', '.join(read_addresses(str(row['address']))[:1]) if row.get('address') else ''
            voltage = row.get('voltage_v') and number_text(float(row['voltage_v']))
        except (TypeError, ValueError):
            continue
        put_part(
            db,
            row['connection_id'],
            {
                'line_id': line_id,
                'piece': row['piece'],
                'role': row['role'] if row.get('role') in ROLES[kind] else next(iter(ROLES[kind])),
                'address': address,
                'voltage_v': voltage or None,
                'input_key': str(row.get('input_key') or '')[:40],
                'through_id': line_of(row.get('through_id')),
                'channel': row['channel'] if is_whole(row.get('channel')) else 0,
            },
        )
    for row in rows('pullups'):
        resistors, through = line_of(row.get('line_id')), line_of(row.get('through_id'))
        if resistors is None or (row.get('through_id') and through is None):
            continue
        db.execute(
            'INSERT INTO connection_pullups (connection_id, line_id, through_id, channel) VALUES (?, ?, ?, ?)',
            (row['connection_id'], resistors, through, row['channel'] if is_whole(row.get('channel')) else 0),
        )
    for row in rows('behind'):
        if is_whole(row.get('line_id')) and is_whole(row.get('piece')):
            db.execute(
                'UPDATE connection_parts SET through_id = ? WHERE connection_id = ? AND line_id = ? AND piece = ?',
                (line_id, row['connection_id'], line_of(row['line_id']), row['piece']),
            )


def is_whole(value):
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) < 2**53


# What is known about each chip.


def describe_chip(state, power, rails):
    """Return what a line of a project can be on a connection. rails has the rail of each of its inputs."""
    line = state['line']
    name, description = line['component_id'] or line['part_number'], line.get('full_description') or ''
    own = value_of(state, 'i2c_addresses')
    usual = [] if own else usual_addresses(name, description)
    channels = multiplexer_channels(name, description)
    words = words_of(line)
    return {
        'line_id': line['id'],
        'part_number': name,
        'component_id': line['component_id'],
        'module_id': line['module_id'],
        'description': description,
        'pieces': line['quantity'],
        'addresses': read_addresses(own) if own else usual,
        # From the list of the app and not from the datasheet values of the part.
        'is_usual': bool(usual),
        'is_controller': bool(CONTROLLER.search(words)) and not channels,
        'speaks_i2c': bool(own or usual or channels or re.search(r'\bi2c\b|\bi²c\b|smbus', words)),
        'is_shifter': bool(SHIFTER.search(words)) and not channels,
        'channels': channels,
        'is_passive': line.get('component_type') in ('Resistors', 'Capacitors', 'Inductors', 'Diodes', 'LEDs'),
        'inputs': [
            {'key': row['key'], 'label': row['label'], 'rail': rails.get(row['key'])}
            for row in state['profile']['inputs']
        ],
    }


def find_rails(state, connections, power):
    """Return the name and voltage of the rail that each input of a part is on."""
    rails = {rail['id']: rail for rail in power['rails']}
    found = {}
    for key in [row['key'] for row in state['profile']['inputs']] or ['']:
        connection = connections.get((state['line']['id'], connection_key(state['profile'], key))) or {}
        rail = rails.get(connection.get('rail_id'))
        found[key] = {'id': rail['id'], 'name': rail['name'], 'voltage_v': rail['voltage_v']} if rail else None
    return found


def signal_voltage(row, state, rails):
    """Return the voltage of the signals of a chip, or None, and where that comes from."""
    if row['voltage_v']:
        return float(row['voltage_v']), 'typed'
    if own := value_of(state, 'signal_v'):
        return own, 'its datasheet values'
    profile = state['profile']
    for index, output in enumerate(profile['outputs']):
        # A board with a regulator of its own runs its chip from that, and not from what comes in.
        if output['kind'] in ('linear', 'switching') and not row['input_key'] and state['is_own']:
            volts = output_columns(state, index)[0]['voltage_v']
            if volts:
                return float(volts), f'its output {output["label"]}'
    inputs = {entry['key']: entry for entry in profile['inputs']}
    key = row['input_key'] if row['input_key'] in inputs else usual_input(profile)
    rail = rails.get(key)
    return (float(rail['voltage_v']), rail['name']) if rail else (None, '')


def usual_input(profile):
    """Return the input that most likely sets the voltage of the signals, such as VDDIO, or the first one."""
    keys = [entry['key'] for entry in profile['inputs']]
    for entry in profile['inputs']:
        if re.search(r'io\b|i/o|\bvio|vcca|logic', f'{entry["key"]} {entry["label"]}', re.IGNORECASE):
            return entry['key']
    return keys[0] if keys else ''


# The checks.


def check(level, text, chips=(), **more):
    """level is problem for what cannot work, warning for what may not, and unknown for what is not known yet."""
    return {
        'level': level,
        'text': text,
        'parts': [{'line_id': c['line_id'], 'piece': c['piece']} for c in chips],
    } | more


def list_names(chips):
    names = list(dict.fromkeys(chip['label'] for chip in chips))
    return names[0] if len(names) == 1 else f'{", ".join(names[:-1])} and {names[-1]}' if names else ''


def volts(value):
    return f'{number_text(round(value, 3))} V'


def look_at_project(project_id):
    """Return the connections of a project with what is wrong with each, and what its parts can be on one."""
    power = evaluate_project(project_id)
    connections = load_connections(project_id)
    states = power['lines']
    rails = {line_id: find_rails(state, connections, power) for line_id, state in states.items()}
    chips = {line_id: describe_chip(state, power, rails[line_id]) for line_id, state in states.items()}
    stock = find_components({})[0]
    found = [look_at(row, states, chips, rails, stock) for row in load_rows(project_id)]
    return {'connections': found, 'parts': list(chips.values())}


def look_at(connection, states, chips, rails, stock):
    kind = connection['kind']
    parts = []
    for row in connection['parts']:
        state, chip = states[row['line_id']], chips[row['line_id']]
        if row['piece'] > chip['pieces']:
            # The project uses fewer of them now.
            continue
        voltage, source = signal_voltage(row, state, rails[row['line_id']])
        through = chips.get(row['through_id'])
        address = row['address'] or (chip['addresses'][0] if chip['addresses'] else '')
        needs_address = kind == 'i2c' and row['role'] == 'device'
        parts.append(
            {
                **{key: row[key] for key in ('line_id', 'piece', 'role', 'address', 'voltage_v', 'input_key')},
                'part_number': chip['part_number'],
                'label': f'{chip["part_number"]} #{row["piece"]}' if chip['pieces'] > 1 else chip['part_number'],
                'through_id': row['through_id'] if through else None,
                'channel': min(row['channel'], max(through['channels'] - 1, 0)) if through else 0,
                'signal_v': voltage,
                'signal_from': source,
                'uses_address': address if needs_address else '',
                'addresses': chip['addresses'],
                'is_usual': chip['is_usual'],
                'highest_v': None
                if voltage is None
                else max(value_of(state, 'signal_max_v') or 0, voltage + ABOVE_SUPPLY),
                'high_v': None if voltage is None else value_of(state, 'high_min_v') or voltage * HIGH_PART,
                'pullup_ohm': value_of(state, 'pullup_ohm') if kind == 'i2c' else None,
            }
        )
    segments = split(connection, parts, chips, states)
    checks = []
    if len(parts) < 2:
        checks.append(check('unknown', 'Add the chips that talk to each other.'))
    elif kind in ('i2c', 'spi') and not any(part['role'] == 'controller' for part in parts):
        checks.append(check('unknown', 'Say which chip is the controller, such as the microcontroller.'))
    if kind == 'i2c':
        checks += check_addresses(parts, chips, stock)
    without = [part for part in parts if part['signal_v'] is None]
    if without:
        verb = 'has' if len(without) == 1 else 'have'
        checks.append(
            check(
                'unknown',
                f'{list_names(without)} {verb} no voltage yet. Choose the rail on the power page, or enter the voltage '
                'of the signals.',
                without,
                needs='voltage',
            )
        )
    for segment in segments:
        checks += check_segment(kind, segment, segments, chips, stock)
        if kind == 'i2c' and len(parts) > 1:
            checks += check_pullups(connection, segment, chips, stock)
    order = {'problem': 0, 'warning': 1, 'unknown': 2}
    for segment in segments:
        segment['parts'] = [{'line_id': part['line_id'], 'piece': part['piece']} for part in segment['parts']]
    return {
        **{key: connection[key] for key in ('id', 'name', 'kind')},
        'speed_khz': (connection['speed_khz'] or USUAL_SPEED) if kind == 'i2c' else None,
        'parts': parts,
        'segments': segments,
        'checks': sorted(checks, key=lambda row: order[row['level']]),
    }


def split(connection, parts, chips, states):
    """Return the segments of a connection, first the one that is behind nothing."""
    keys = [(None, 0)]
    keys += [key for key in dict.fromkeys((part['through_id'], part['channel']) for part in parts) if key[0]]
    segments = []
    for through_id, channel in keys:
        through = chips.get(through_id)
        own = [part for part in parts if (part['through_id'], part['channel']) == (through_id, channel)]
        resistors = [
            {
                'id': row['id'],
                'line_id': row['line_id'],
                'part_number': chips[row['line_id']]['part_number'],
                'ohm': resistance_of(states[row['line_id']]['line']),
            }
            for row in connection['pullups']
            if (row['through_id'], row['channel']) == (through_id, channel) and row['line_id'] in chips
        ]
        # What shifters with resistors of their own add on this side.
        beside = [through] if through else [chips[key] for key in dict.fromkeys(key[0] for key in keys[1:])]
        built_in = [chip['part_number'] for chip in beside if WITH_PULLUPS.search(chip['part_number'].casefold())]
        segments.append(
            {
                'through_id': through_id,
                'channel': channel,
                'name': through['part_number'] if through else '',
                'channels': through['channels'] if through else 0,
                'parts': own,
                'resistors': resistors,
                'built_in': built_in,
                'signal_v': segment_voltage(connection['kind'], own),
            }
        )
    return segments


def resistance_of(line):
    row = (
        get_db().execute('SELECT resistance_ohm FROM components WHERE id = ?', (line['component_id'],)).fetchone()
        if line['component_id']
        else None
    )
    return float(row['resistance_ohm']) if row and row['resistance_ohm'] else None


def segment_voltage(kind, parts):
    """Return the voltage of a segment while high. An I2C bus has that of its pull-ups: the highest of the chips that
    have resistors on them, or else the lowest of all, which is where the resistors belong. Other signals have that of
    the chip that sends."""
    known = [part for part in parts if part['signal_v'] is not None]
    if not known:
        return None
    if kind == 'i2c':
        pulled = [part['signal_v'] for part in known if part['pullup_ohm']]
        return max(pulled) if pulled else min(part['signal_v'] for part in known)
    leading = next((part for part in known if part['role'] in ('controller', 'sends')), known[0])
    return leading['signal_v']


def check_segment(kind, segment, segments, chips, stock):
    """Check whether the chips of a segment can read each other, and take what the others send."""
    known = [part for part in segment['parts'] if part['signal_v'] is not None]
    pairs = []
    if kind == 'i2c':
        level = segment['signal_v']
        pairs = [(level, None, part) for part in known]
    else:
        for sender in known:
            for listener in known:
                if sender is listener or sender['role'] == 'listens' or listener['role'] == 'sends':
                    continue
                # Two devices only talk to the controller, but their data lines are one wire.
                are_devices = kind == 'spi' and sender['role'] == listener['role'] == 'device'
                if are_devices and sender['signal_v'] <= listener['highest_v'] + CLOSE_V:
                    continue
                pairs.append((sender['signal_v'], sender, listener))
    found, wrong = [], []
    for level, sender, listener in pairs:
        # Two listeners with the same trouble are one message each, whoever sends.
        what = f'{sender["label"]} sends {volts(level)}' if sender else f'The bus is pulled up to {volts(level)}'
        if level > listener['highest_v'] + CLOSE_V:
            wrong += [listener] if sender is None else [sender, listener]
            found.append(
                check(
                    'problem',
                    f'{what}, but the pins of {listener["label"]} take at most {volts(listener["highest_v"])}.',
                    [listener] if sender is None else [sender, listener],
                )
            )
        elif level < listener['high_v'] - CLOSE_V:
            wrong += [listener] if sender is None else [sender, listener]
            found.append(
                check(
                    'warning',
                    f'{what}, but {listener["label"]} only reads {volts(listener["high_v"])} and more as high.',
                    [listener] if sender is None else [sender, listener],
                )
            )
    if found:
        fix = suggest_shifter(kind, segment, known, wrong, chips, stock)
        if fix:
            found[0]['fix'] = fix
    return found


def suggest_shifter(kind, segment, known, wrong, chips, stock):
    """Return which chips to put behind a level shifter, and which one: those whose voltage is not that of the
    controller. Chips of one voltage share a shifter."""
    leading = next((part for part in known if part['role'] in ('controller', 'sends')), None)
    base = leading['signal_v'] if leading else min(part['signal_v'] for part in known)
    others = [part for part in known if abs(part['signal_v'] - base) > CLOSE_V]
    touched = {(part['line_id'], part['piece']) for part in wrong}
    # Those with the same voltage as one with trouble move along, which keeps each side at one voltage.
    voltages = {part['signal_v'] for part in others if (part['line_id'], part['piece']) in touched}
    voltages = voltages or {part['signal_v'] for part in others}
    if not voltages or segment['through_id']:
        return None
    voltage = min(voltages)
    moving = [part for part in others if part['signal_v'] == voltage]

    def suits(words, name):
        if multiplexer_channels(name, words) or not SHIFTER.search(words):
            return False
        return not (kind == 'i2c' and NOT_FOR_I2C.search(words))

    choices = []
    for part in stock:
        words = f'{part["id"]} {part["description"]}'.casefold()
        if part['component_type'] != 'Others' or not part['quantity'] or not suits(words, part['id']):
            continue
        note = ''
        quantity = 1
        if MOSFET.search(words) and 'board' not in words and 'module' not in words:
            quantity = {'i2c': 2, 'uart': 2, 'spi': 4}.get(kind, 1)
            note = 'One MOSFET for each signal, with a resistor to the supply on both sides'
        choices.append(
            (quantity > part['quantity'], bool(note), -part['quantity'], describe_choice(part, quantity, note))
        )
    listed = [
        {'line_id': chip['line_id'], 'part_number': chip['part_number']}
        for chip in chips.values()
        if suits(words_of({**chip, 'full_description': chip['description']}), chip['part_number'])
    ]
    return {
        'kind': 'shifter',
        'text': f'Put {list_names(moving)} at {volts(voltage)} behind a level shifter',
        'parts': [{'line_id': part['line_id'], 'piece': part['piece']} for part in moving],
        'choices': [row[-1] for row in sorted(choices, key=lambda row: row[:3])][:MAX_CHOICES],
        'listed': listed,
        'to_buy': {'part_number': 'PCA9306' if kind == 'i2c' else 'TXS0108E', 'description': 'Level shifter'},
    }


def describe_choice(part, quantity, note=''):
    return {
        'component_id': part['id'],
        'description': part['description'],
        'quantity': quantity,
        'stock': part['quantity'],
        'location': part['location'],
        'note': note,
    }


def domain(part, chips):
    """Return the channel of a multiplexer that a chip is behind, or None. Only those keep addresses apart."""
    through = part['through_id']
    return (through, part['channel']) if through and chips[through]['channels'] else None


def clash(one, other, chips):
    first, second = domain(one, chips), domain(other, chips)
    return one['uses_address'] == other['uses_address'] and (first is None or second is None or first == second)


def check_addresses(parts, chips, stock):
    devices = [part for part in parts if part['role'] == 'device']
    found = []
    without = [part for part in devices if not part['uses_address']]
    if without:
        verb = 'has' if len(without) == 1 else 'have'
        found.append(check('unknown', f'{list_names(without)} {verb} no I²C address yet.', without))
    for part in devices:
        if not part['uses_address']:
            continue
        if part['address'] and part['addresses'] and part['address'] not in part['addresses']:
            source = 'usually has' if part['is_usual'] else 'can only have'
            found.append(
                check(
                    'warning' if part['is_usual'] else 'problem',
                    f'{part["label"]} {source} {", ".join(shorten(part["addresses"]))}, not {part["address"]}.',
                    [part],
                )
            )
        if is_reserved(part['uses_address']):
            found.append(
                check('warning', f'{part["uses_address"]} of {part["label"]} is reserved by the I²C standard.', [part])
            )
    known = [part for part in devices if part['uses_address']]
    groups, seen = [], set()
    for index, part in enumerate(known):
        if index in seen:
            continue
        same = [
            place
            for place, other in enumerate(known)
            if place > index and place not in seen and clash(part, other, chips)
        ]
        if same:
            seen |= set(same)
            groups.append([part, *(known[place] for place in same)])
    # Other addresses solve every clash at once, so only the first one offers them.
    fix = suggest_addresses(known, chips) if groups else None
    for number, group in enumerate(groups):
        text = (
            f'{list_names(group)} {"both" if len(group) == 2 else "all"} have the address {group[0]["uses_address"]}.'
        )
        entry = check('problem', text, group)
        suggestion = (fix if number == 0 else None) if fix else suggest_multiplexer(group, chips, stock)
        if suggestion:
            entry['fix'] = suggestion
        found.append(entry)
    return found


def shorten(addresses):
    """Return a list of addresses with ranges, such as 0x20-0x27."""
    found, run = [], []
    for address in [*addresses, None]:
        if run and (address is None or int(address, 16) != int(run[-1], 16) + 1):
            found += [f'{run[0]}-{run[-1]}'] if len(run) > 2 else run
            run = []
        if address:
            run.append(address)
    return found


def suggest_addresses(known, chips):
    """Return other addresses with which nothing clashes, changing as few chips as possible, or None."""
    options = []
    for part in known:
        allowed = part['addresses'] if part['uses_address'] in part['addresses'] else [part['uses_address']]
        options.append(list(dict.fromkeys([part['uses_address'], *allowed])))
    # Those with the fewest choices first, so that the others make room for them.
    order = sorted(range(len(known)), key=lambda index: len(options[index]))
    best, steps = {'changes': len(known) + 1, 'chosen': None}, [0]
    chosen = {}

    def place(position, changes):
        steps[0] += 1
        if changes >= best['changes'] or steps[0] > MAX_STEPS:
            return
        if position == len(order):
            best.update(changes=changes, chosen=dict(chosen))
            return
        index = order[position]
        for address in options[index]:
            mine = {**known[index], 'uses_address': address}
            if any(clash(mine, {**known[other], 'uses_address': used}, chips) for other, used in chosen.items()):
                continue
            chosen[index] = address
            place(position + 1, changes + (address != known[index]['uses_address']))
            del chosen[index]

    place(0, 0)
    if best['chosen'] is None:
        return None
    changes = [
        {'line_id': known[index]['line_id'], 'piece': known[index]['piece'], 'label': known[index]['label']}
        | {'address': address}
        for index, address in sorted(best['chosen'].items())
        if address != known[index]['uses_address']
    ]
    texts = [f'{change["label"]} to {change["address"]}' for change in changes]
    return {
        'kind': 'addresses',
        'text': f'Set {", ".join(texts)}, with its address pins or solder jumper'
        if len(texts) == 1
        else f'Set {", ".join(texts)}, with their address pins or solder jumpers',
        'changes': changes,
    }


def suggest_multiplexer(group, chips, stock):
    """Return a multiplexer that gives each chip of a clash a channel of its own, or None if one is behind a part."""
    if any(part['through_id'] for part in group):
        return None
    choices = []
    for part in stock:
        channels = multiplexer_channels(part['id'], part['description']) if part['component_type'] == 'Others' else 0
        if channels >= len(group) and part['quantity']:
            choices.append((-part['quantity'], describe_choice(part, 1, f'{channels} channels')))
    return {
        'kind': 'multiplexer',
        'text': f'Give {"each" if len(group) > 2 else "both"} a channel of an I²C multiplexer, or move '
        f'{"some" if len(group) > 2 else "one"} to another bus',
        'parts': [{'line_id': part['line_id'], 'piece': part['piece']} for part in group],
        'choices': [row[-1] for row in sorted(choices, key=lambda row: row[0])][:MAX_CHOICES],
        'listed': [
            {'line_id': chip['line_id'], 'part_number': chip['part_number']}
            for chip in chips.values()
            if chip['channels'] >= len(group)
        ],
        'to_buy': {'part_number': 'TCA9548A', 'description': 'I²C multiplexer, 8 channels'},
    }


# Pull-up resistors.


def pullup_range(voltage, chips, speed):
    """Return the lowest and highest resistance that a bus may have: the chips must be able to pull it down, and it
    must rise in time. By the I2C specification, with a guess at the capacitance."""
    lowest = (voltage - LOW_V) / SINK_A if voltage > 2 else voltage * 0.8 / 2e-3
    highest = RISE_TIMES[speed] / (0.8473 * (TRACES_F + CHIP_F * chips))
    return lowest, highest


def in_parallel(values):
    return 1 / sum(1 / value for value in values) if values else None


def show_ohm(value):
    return show(value, 'Ω', 2)


def check_pullups(connection, segment, chips, stock):
    """Check the pull-up resistors of one segment, and add what is known about them to it."""
    parts = segment['parts']
    if not parts and not segment['through_id']:
        return []
    speed = connection['speed_khz'] or USUAL_SPEED
    voltage = segment['signal_v'] or 3.3
    beside = 1 if segment['through_id'] else 0
    lowest, highest = pullup_range(voltage, len(parts) + beside, speed)
    on_boards = [(part['label'], part['pullup_ohm']) for part in parts if part['pullup_ohm']]
    on_boards += [(name, SHIFTER_PULLUP) for name in segment['built_in']]
    known = [ohm for _label, ohm in on_boards] + [row['ohm'] for row in segment['resistors'] if row['ohm']]
    total = in_parallel(known)
    # A part to buy has no value yet, but it was added for this.
    is_open = any(row['ohm'] is None for row in segment['resistors'])
    segment |= {'pullup_ohm': total, 'pullup_min_ohm': lowest, 'pullup_max_ohm': highest}
    where = f' behind {segment["name"]}' if segment['through_id'] else ''
    if segment['channels']:
        where += f', channel {segment["channel"]}'
    place = {'through_id': segment['through_id'], 'channel': segment['channel']}
    allowed = f'{show_ohm(lowest)} to {show_ohm(highest)} at {speed} kHz'
    if total and total < lowest * 0.95:
        names = [label for label, _ohm in on_boards]
        return [
            check(
                'warning',
                f'The pull-up resistors{where} make {show_ohm(total)} together, and the chips must pull that low. '
                f'Use {allowed}'
                + (f', such as by taking off those on {" or ".join(names)}.' if len(names) > 1 else '.'),
                place=place,
            )
        ]
    if is_open or (total and total <= highest * 1.05):
        return []
    # What is still needed beside those that are there.
    low = 1 / (1 / lowest - (1 / total if total else 0))
    high = 1 / (1 / highest - (1 / total if total else 0)) if not total or total > highest else highest
    wanted = (low * high) ** 0.5
    choices = [
        (abs(Decimal(part['resistance_ohm']).ln() - Decimal(wanted).ln()), -part['quantity'], part)
        for part in stock
        if part['component_type'] == 'Resistors'
        and part['quantity'] >= 2
        and part['resistance_ohm']
        and low <= float(part['resistance_ohm']) <= high
    ]
    listed = [
        {'line_id': chip['line_id'], 'part_number': chip['part_number']}
        for chip in chips.values()
        if chip['component_id']
        and chip['pieces'] >= 2
        and any(part['id'] == chip['component_id'] for *_rest, part in choices)
    ]
    text = (
        f'The pull-up resistors{where} make {show_ohm(total)}, which is too weak for {speed} kHz.'
        if total
        else f'SDA and SCL{where} each need a pull-up resistor.'
    )
    usual = min((1000, 1500, 2200, 3300, 4700, 6800, 10000), key=lambda ohm: abs(ohm - wanted))
    return [
        check(
            'problem' if not total else 'warning',
            text,
            place=place,
            fix={
                'kind': 'pull-ups',
                'text': f'Add 2 resistors of {show_ohm(low)} to {show_ohm(high)}'
                + (f', to {volts(segment["signal_v"])}' if segment['signal_v'] else ''),
                **place,
                'choices': [
                    describe_choice(part, 2) for *_rest, part in sorted(choices, key=lambda row: row[:2])[:MAX_CHOICES]
                ],
                'listed': listed,
                'to_buy': {'part_number': f'{show_ohm(usual)} resistor', 'description': 'I²C pull-up'},
            },
        )
    ]
