"""How each planning feature works, what it needs, and what of that is still missing in a project or for a part.

The pages, the form for datasheet values and the tools for agents all take their explanations from here, so that they
say the same.
"""

from typing import NamedTuple

from .blocks import list_blocks
from .connections import look_at_project
from .database import get_db
from .i2c import usual_addresses
from .part_data import KINDS, describe_kinds, guess_regulator, kind_of, load_values
from .part_pins import load_pins
from .part_profiles import part_profile
from .parts import find_components
from .pins import list_chips
from .power import load_currents
from .project_power import evaluate_project, input_keys, input_state, load_connections, output_columns, outputs_from
from .project_tray import find_part_package, list_tray_parts, load_layout
from .suppliers import ready_suppliers
from .supply_change import name_of
from .supply_designer import own_regulators


class Need(NamedTuple):
    key: str
    label: str
    # Why the feature needs it, and how to give it that.
    text: str
    # Without what is only helpful, the feature works with less detail or a usual value.
    is_required: bool = True


class Feature(NamedTuple):
    title: str
    purpose: str
    steps: tuple
    needs: tuple
    tools: tuple


FEATURES = {
    'power': Feature(
        'Power budget',
        'Adds up what every part draws from each supply rail, and shows whether the supplies can give that, how warm '
        'the regulators get and how long a battery lasts.',
        (
            'Add what powers the project, such as a battery or a USB port, and its regulators to the parts list. With '
            'its datasheet values, a source makes its own rail. You can also add a rail by hand.',
            'Choose for each part the rail that it is on. A regulator makes its own rail after that.',
            'Press Split on a part with several pieces to put some of them on another rail.',
            'Enter what one piece draws, unless its power profile says so already.',
            'Look at the bar of each rail and at the list of checks. They change as you type.',
        ),
        (
            Need(
                'source',
                'A power source',
                'Everything draws from it in the end. A battery, a USB port or a power jack.',
            ),
            Need(
                'supplies',
                'The values of each source and regulator',
                'A source needs its voltage. A regulator needs its type and its output voltage. Without them they make '
                'no rail.',
            ),
            Need('rails', 'A rail for each part', 'What a part draws only counts once it is on a rail.'),
            Need(
                'currents',
                'What each part draws',
                'The datasheet of a part calls it supply current. Type it on the Power tab, or put it in the power '
                'profile of the part, so that every project knows it.',
            ),
            Need(
                'limits',
                'The voltage that each part allows',
                'With the lowest and highest supply or input voltage, the app warns about an unsuitable rail.',
                False,
            ),
        ),
        ('get_power_budget', 'set_supply_rail', 'connect_power', 'set_part_power', 'split_part_pieces')
        + ('join_part_pieces', 'set_datasheet_values'),
    ),
    'widths': Feature(
        'Trace and wire width',
        'Works out how wide a copper trace and how thick a cable must be, so that they neither get hot nor lose too '
        'much voltage.',
        (
            'In a project, every supply rail with a current is listed on the Power tab. In the calculator, enter a '
            'current yourself.',
            'Choose the thickness of the copper, inner or outer layer, and how much warmer it may get.',
            'Enter the length of the trace or the cable to also see the voltage that is lost on the way.',
        ),
        (
            Need(
                'current',
                'A current',
                'In a project it is what the parts on the rail draw together, so the power budget must be filled in '
                'first.',
            ),
            Need(
                'length',
                'The length of the trace or cable',
                'Only the voltage loss depends on it. Without it, only the heating counts.',
                False,
            ),
        ),
        ('calculate_trace_width', 'calculate_trace_current', 'get_trace_widths'),
    ),
    'supply': Feature(
        'Supply designer',
        'Draws several ways to make the voltages you need from one source, and compares their heat, battery life and '
        'cost.',
        (
            'Say what powers it: its voltage, and for a battery its capacity.',
            'List the voltages you need, each with its highest current. In a project, both are taken from it.',
            'Compare the designs. Your own regulators come first, then common ones to buy.',
            'Use a design in a project: its regulators and rails are added there.',
        ),
        (
            Need('source', 'The voltage of the source', 'Every design starts from it. You can type it on the page.'),
            Need(
                'voltages',
                'The voltages you need',
                'In a project they come from its rails, and from the lowest and highest supply voltage of each part '
                'that is on no rail yet. You can also type them on the page.',
            ),
            Need(
                'currents',
                'The current for each voltage',
                'It decides which regulators fit and how warm they get. In a project it is what the parts draw.',
            ),
            Need(
                'regulators',
                'The values of your own regulators',
                'A regulator in your stock is only suggested if its type and output voltage are known. Its input '
                'range, highest current and own current make the comparison right.',
                False,
            ),
        ),
        ('get_supply_designs', 'use_supply_design', 'set_datasheet_values'),
    ),
    'connections': Feature(
        'Connection check',
        'Checks whether the chips that talk to each other can: their I²C addresses, signal voltages and pull-up '
        'resistors.',
        (
            'Add a connection, such as an I²C bus, and choose the chips on it.',
            'For I²C and SPI, say which chip is the controller. That is usually the microcontroller.',
            'Read the checks below the drawing. Red cannot work, yellow may not, and grey is not known yet.',
            'Where your stock has something that helps, such as a level shifter, one click adds it to the project.',
        ),
        (
            Need(
                'chips',
                'At least two chips on each connection',
                'They come from the parts of the project. For I²C and SPI, one of them must be the controller.',
            ),
            Need(
                'voltages',
                'The voltage of the signals of each chip',
                'It is the voltage of the rail that the chip is on in the Power tab. You can also type it in the '
                'connection, or fill in "Voltage of its signals" for a board that makes its own.',
            ),
            Need(
                'addresses',
                'The I²C address of each device',
                'Two devices with the same address cannot share a bus. The app knows the usual ones of many common '
                'sensors, and the datasheet has the others.',
            ),
            Need(
                'limits',
                'What the signal pins of each chip take',
                'Without the datasheet values, the usual limits count: at most its supply + 0.3 V, and 70% of its '
                'supply to read a signal as high.',
                False,
            ),
        ),
        ('get_project_connections', 'set_project_connection', 'set_connection_part', 'fix_project_connection'),
    ),
    'pins': Feature(
        'Pin planner',
        'Keeps what every pin of a chip is used for, and marks a pin that is used twice before you draw the circuit.',
        (
            'Choose a chip of the project.',
            'Tap a pin in the drawing or in the list, and say what it does, such as LED or I2C1_SCL.',
            'Look at the warnings, such as a pin with two uses or a function that the pin does not have.',
        ),
        (
            Need(
                'chips',
                'A chip from your inventory in the project',
                'Its type in the inventory must be Others. Resistors and the like have nothing to plan.',
            ),
            Need(
                'symbols',
                'A KiCad symbol or a pin table for each chip',
                'The pins and their names come from its symbol. Add one on the part, under Files and history: the app '
                'can find it, or you add a file. Without a symbol, the pin table of the part, under Specifications, '
                'lists its pins too.',
            ),
            Need(
                'functions',
                'Pins that say what each can do',
                'Only some symbols list functions such as I2C1_SCL. Without them you can still type any function, but '
                'the app cannot suggest or check it. Add them to the pin table of the part, or with Edit pins under '
                'Files and history, or ask an AI agent to read them from the datasheet.',
                False,
            ),
        ),
        (
            'get_pin_plan',
            'set_pin_functions',
            'get_pin_table',
            'set_pin_table',
            'get_symbol_pins',
            'set_symbol_pins',
            'set_symbol_pins_from_table',
        ),
    ),
    'diagram': Feature(
        'Block diagram',
        'Draws the project as linked blocks, such as power, microcontroller and sensors, and shows which blocks you '
        'have every part for.',
        (
            'Add a block for each function of the project.',
            'Drag parts onto a block, or choose it and press the plus of a part. They go in the parts list too.',
            'Link two blocks to show that they belong together, even before you know their chips.',
            'A block turns green when your stock has everything in it.',
        ),
        (
            Need('blocks', 'At least one block', 'Start with any block. Nothing else is needed for the drawing.'),
            Need('parts', 'Parts in the blocks', 'Only then can a block turn green.', False),
            Need(
                'links',
                'Connections and rails',
                'Lines such as I²C come from the Connections tab, and lines for power from the Power tab. They appear '
                'by themselves between blocks that have those parts. A supply that no part makes, such as a USB port '
                'you entered by hand, is a dashed block of its own.',
                False,
            ),
        ),
        (
            'get_block_diagram',
            'add_diagram_blocks',
            'put_part_in_block',
            'link_blocks',
            'change_diagram_block',
            'change_diagram_line',
            'take_part_out_of_block',
            'remove_diagram_block',
        ),
    ),
    'tray': Feature(
        '3D parts tray',
        'Shows the parts of one unit at their true size, to see early whether they fit on a board.',
        (
            'Enter the size of the board.',
            'Drag parts from the tray onto it, or choose one and press "Put on the board". "Turn" turns it by 90°.',
            'Parts that overlap or stick out are marked. This is only a try, not a layout for production.',
        ),
        (
            Need('parts', 'Parts in the project', 'The tray shows what one unit needs.'),
            Need(
                'sizes',
                'The size of each part',
                'It comes from the KiCad footprint or 3D model of the part, or from its package name, such as 0603 or '
                'SOIC-8. Without either it is a see-through block with a question mark. Choose it to type its size.',
                False,
            ),
        ),
        ('get_part_tray', 'set_part_tray'),
    ),
    'compare': Feature(
        'Project comparison',
        'Puts two projects or two versions of one side by side: their parts, cost, heat and battery life.',
        (
            'Copy a project on its page and change the copy, or take any two projects.',
            'Choose both here. Turn off "Only differences" to also see what is the same.',
            'Write designators such as R1 or U2 in the notes of the parts, and the app sees which part replaced which.',
        ),
        (
            Need('projects', 'Two projects', 'A copy of a project counts too.'),
            Need(
                'prices',
                'DigiKey or Mouser',
                'Only the cost needs one of them. Connect it under Settings.',
                False,
            ),
            Need(
                'power',
                'A filled-in power budget in both projects',
                'Only heat and battery life need it: a source, regulators and what the parts draw. For battery life, '
                'the source also needs its capacity.',
                False,
            ),
        ),
        ('compare_projects',),
    ),
    'filter': Feature(
        'RC filter',
        'Finds a resistor and a capacitor in your stock for a filter, and draws which frequencies pass.',
        (
            'Choose low-pass or high-pass, and enter the cutoff frequency.',
            'The best pairs from your stock are listed, with how far each is off.',
            'Look at the curve: at the cutoff, a signal still has 71% of its size (-3 dB).',
        ),
        (
            Need('resistors', 'Resistors in stock', 'With their resistance filled in.'),
            Need('capacitors', 'Capacitors in stock', 'With their capacitance filled in.'),
        ),
        ('calculate', 'calculate_circuit_value'),
    ),
    'calculators': Feature(
        'Calculators for parts',
        'Choose the resistors or capacitors that an LED, an adjustable regulator or a crystal needs, from your stock.',
        (
            'Choose your part, and its datasheet values are filled in. You can also type them.',
            'Enter what you want, such as the supply voltage and the current.',
            'The best parts from your stock are listed, with how far each is off.',
            'Or choose what to work out, such as the current from the resistor, and type the rest.',
        ),
        (
            Need('stock', 'Resistors or capacitors in stock', 'With their value filled in. Crystals need capacitors.'),
            Need(
                'values',
                'The datasheet values of the part',
                'Forward voltage and usual current of an LED, reference voltage of a regulator, load capacitance of a '
                'crystal. You can also type them in the calculator.',
                False,
            ),
        ),
        ('calculate', 'calculate_circuit_value', 'set_datasheet_values'),
    ),
}
ALWAYS, HELPS = True, False


class Meaning(NamedTuple):
    # What it is, for someone who sees the word for the first time, and where the datasheet has it.
    text: str
    # {feature: (whether it needs the value, what it does with it)}
    uses: dict


VOLTAGE_RANGE = 'finds the voltages that suit the chip while it is on no rail'
WARNS = 'warns when the rail does not suit it'
MEANINGS = {
    'source_v': Meaning(
        'The voltage between its two contacts, printed on most batteries and supplies.',
        {'power': (ALWAYS, 'makes the rail'), 'supply': (ALWAYS, 'every design starts from it')},
    ),
    'source_max_a': Meaning(
        'What it can give without damage or a drop in voltage. Batteries call it the continuous discharge current.',
        {'power': (HELPS, 'warns when the parts draw more'), 'supply': (HELPS, 'warns when a design takes more')},
    ),
    'battery_ah': Meaning(
        'How much charge it holds, printed on the battery in mAh.',
        {
            'power': (HELPS, 'works out how long it lasts'),
            'supply': (HELPS, 'compares the battery life'),
            'compare': (HELPS, 'compares the battery life'),
        },
    ),
    'forward_v': Meaning(
        'The voltage that is left across the LED while it is lit, called VF in the datasheet. It depends on the color.',
        {'calculators': (ALWAYS, 'works out its resistor')},
    ),
    'current_a': Meaning(
        'The current for its normal brightness, called IF in the datasheet.',
        {'calculators': (ALWAYS, 'works out its resistor')},
    ),
    'max_current_a': Meaning(
        'More than this destroys it over time. The datasheet has it under absolute maximum ratings.',
        {'calculators': (HELPS, 'warns when you ask for more')},
    ),
    'regulator_type': Meaning(
        'A linear one turns the voltage it takes off into heat. A switching one has an inductor and wastes far less.',
        {'power': (ALWAYS, 'works out its heat'), 'supply': (ALWAYS, 'works out its heat')},
    ),
    'input_min_v': Meaning(
        'Below this it does not work. It is in the table with the recommended operating conditions.',
        {'power': (HELPS, WARNS), 'supply': (HELPS, 'leaves it out where the voltage is too low')},
    ),
    'input_max_v': Meaning(
        'Above this it can be destroyed. Use the recommended one, not the absolute maximum.',
        {'power': (HELPS, WARNS), 'supply': (HELPS, 'leaves it out where the voltage is too high')},
    ),
    'output_max_a': Meaning(
        'The most that it can give to all parts behind it together.',
        {
            'power': (HELPS, 'warns when the parts draw more'),
            'supply': (HELPS, 'leaves it out where it gives too little'),
        },
    ),
    'output_v': Meaning(
        'The voltage it makes. Often a part of its name, such as 3.3 in AMS1117-3.3. An adjustable one has a reference '
        'voltage instead.',
        {'power': (ALWAYS, 'makes the rail'), 'supply': (ALWAYS, 'finds what it can make')},
    ),
    'output_min_v': Meaning(
        'The lowest voltage it can be set to.',
        {
            'power': (HELPS, 'lets each project set the voltage'),
            'supply': (HELPS, 'finds what it can make'),
            'calculators': (HELPS, 'warns when you ask for less'),
        },
    ),
    'output_max_v': Meaning(
        'The highest voltage it can be set to.',
        {
            'power': (HELPS, 'shows what each project can set'),
            'supply': (HELPS, 'finds what it can make'),
            'calculators': (HELPS, 'warns when you ask for more'),
        },
    ),
    'efficiency_percent': Meaning(
        'How much of the power that goes in comes out again. The datasheet has it as a curve. Without it, a usual one '
        'counts.',
        {'power': (HELPS, 'works out its heat'), 'supply': (HELPS, 'compares heat and battery life')},
    ),
    'own_current_a': Meaning(
        'What it takes even if nothing is connected, called IQ in the datasheet. It empties a battery during sleep.',
        {'power': (HELPS, 'works out the battery life'), 'supply': (HELPS, 'compares the battery life')},
    ),
    'reference_v': Meaning(
        'What an adjustable regulator keeps at its feedback pin, called VREF or VFB. One with a fixed output has none '
        'that matters.',
        {
            'calculators': (ALWAYS, 'works out its two resistors'),
            'power': (HELPS, 'shows that its output can be set'),
            'supply': (HELPS, 'shows that its output can be set'),
        },
    ),
    'reference_place': Meaning(
        'The circuit in the datasheet shows it. Most have it at FB, against ground.',
        {'calculators': (HELPS, 'works out its two resistors')},
    ),
    'feedback_min_ohm': Meaning(
        'With less, the resistors waste current.', {'calculators': (HELPS, 'leaves out resistors below it')}
    ),
    'feedback_max_ohm': Meaning(
        'With more, the output gets inaccurate.', {'calculators': (HELPS, 'leaves out resistors above it')}
    ),
    'frequency_hz': Meaning(
        'Printed on the crystal. No page works with it, but formulas of companion parts can use it.',
        {},
    ),
    'load_f': Meaning(
        'The capacitance it must see to run at exactly its frequency. The two capacitors beside it make it.',
        {'calculators': (ALWAYS, 'works out its two capacitors')},
    ),
    'supply_min_v': Meaning(
        'Below this it does not work. It is called VDD or VCC in the recommended operating conditions.',
        {'supply': (ALWAYS, VOLTAGE_RANGE), 'power': (HELPS, WARNS)},
    ),
    'supply_max_v': Meaning(
        'Use the recommended one, not the absolute maximum.',
        {'supply': (ALWAYS, VOLTAGE_RANGE), 'power': (HELPS, WARNS)},
    ),
    'i2c_addresses': Meaning(
        'The number that it answers to on an I²C bus. The datasheet has it under slave or device address. If a pin '
        'chooses between several, enter all.',
        {'connections': (ALWAYS, 'finds two devices with the same address')},
    ),
    'signal_v': Meaning(
        'A board with a regulator of its own can run on 5 V and still talk with 3.3 V.',
        {'connections': (HELPS, 'compares it with the other chips')},
    ),
    'signal_max_v': Meaning(
        'Some pins take more than the supply. The datasheet calls them 5 V tolerant.',
        {'connections': (HELPS, 'says whether it needs a level shifter')},
    ),
    'high_min_v': Meaning(
        'Called VIH in the datasheet. A chip with a lower voltage must reach it with its signals.',
        {'connections': (HELPS, 'says whether it understands the other chips')},
    ),
    'pullup_ohm': Meaning(
        'An I²C bus needs two resistors to its supply. Many sensor boards have them already.',
        {'connections': (HELPS, 'says whether the bus needs more or has too many')},
    ),
}
# What is not among the values of a kind, though one may look for it there.
KIND_NOTES = {
    'source': 'Only the voltage is needed. The rest adds warnings and the battery life.',
    'led': 'Its power in a project is not worked out from these: enter there what it draws.',
    'regulator': 'Fill in the fixed output voltage, or for an adjustable one the lowest and highest output voltage and '
    'the reference voltage.',
    'crystal': 'Only the load capacitance is needed.',
    'chip': 'What it draws is not asked here, since that depends on what it does: enter it on the Power tab of a '
    'project, or in its power profile. The pin planner needs its KiCad symbol or its pin table instead.',
}


def describe_uses(name):
    return [
        {'feature': feature, 'title': FEATURES[feature].title, 'is_required': is_required, 'text': text}
        for feature, (is_required, text) in MEANINGS[name].uses.items()
    ]


def explain_kinds():
    """Return what can be filled in for each kind of part, with what it means and which features use it for what."""
    return [
        {
            **kind,
            'note': KIND_NOTES[kind['key']],
            'fields': [
                {**row, 'meaning': MEANINGS[row['name']].text, 'uses': describe_uses(row['name'])}
                for row in kind['fields']
            ],
        }
        for kind in describe_kinds()
    ]


def values_used_by(feature):
    """Return the datasheet values that a feature uses, by the kind of part."""
    return [
        {
            'kind': kind,
            'label': label,
            'values': [
                {'name': name, 'label': field.label, 'is_required': use[0], 'text': use[1]}
                for name, field in fields.items()
                if (use := MEANINGS[name].uses.get(feature))
            ],
        }
        for kind, (label, fields) in KINDS.items()
        if any(feature in MEANINGS[name].uses for name in fields)
    ]


def describe_feature(key):
    feature = FEATURES[key]
    return {
        'key': key,
        'title': feature.title,
        'purpose': feature.purpose,
        'steps': list(feature.steps),
        'needs': [need._asdict() for need in feature.needs],
        'values': values_used_by(key),
    }


# What one part is ready for.


def missing_values(kind, values, component):
    """Return the values that each feature still needs from a part, as {feature: names}."""
    needed = {}
    for name in KINDS[kind][1] if kind else ():
        for feature, (is_required, _text) in MEANINGS[name].uses.items():
            if is_required:
                needed.setdefault(feature, []).append(name)
    missing = {feature: [name for name in names if name not in values] for feature, names in needed.items()}
    if kind == 'regulator':
        profile = part_profile(component, values)['profile']
        output = profile['outputs'][0] if profile['outputs'] else {'kind': guess_regulator(component), 'voltage': ''}
        # The description can tell the type, and an adjustable one has a range instead of one voltage.
        found = [name for name, key in (('regulator_type', 'kind'), ('output_v', 'voltage')) if not output[key]]
        missing |= {'power': found, 'supply': found}
        if 'output_v' in values and 'reference_v' not in values:
            del missing['calculators']
    if kind == 'chip':
        if 'supply_min_v' in values or 'supply_max_v' in values:
            missing['supply'] = []
        if usual_addresses(component['id'], component['description']):
            missing['connections'] = []
    return missing


def part_readiness(component, values):
    """Return for each feature that a part matters to whether it has what the feature needs from it, and what lacks.

    values has the rows of part_values by their names. go tells where that is filled in: values, profile or files.
    """
    kind = kind_of(component, values)
    if component['component_type'] not in ('LEDs', 'Others'):
        return []
    found = []

    def add(feature, is_ready, text, go):
        found.append(
            {'feature': feature, 'title': FEATURES[feature].title, 'is_ready': is_ready, 'text': text, 'go': go}
        )

    profile = part_profile(component, values)
    missing = missing_values(kind, values, component)
    if profile['is_own']:
        # It says all about the power of the part, whatever the values are.
        missing |= dict.fromkeys(missing.keys() & {'power', 'supply'}, [])
    if kind == 'chip':
        has_current = profile['is_own'] and any(row['current'] for row in profile['profile']['inputs'])
        missing.pop('power', None)
        add(
            'power',
            has_current,
            'Its power profile says what it draws.'
            if has_current
            else 'Enter what it draws in each project, or once for all in its power profile.',
            'profile',
        )
    for feature, names in missing.items():
        labels = [KINDS[kind][1][name].label.lower().replace('i²c', 'I²C') for name in names]
        if feature == 'connections' and names:
            text = 'Only if it is on an I²C bus: its I²C addresses.'
        elif feature == 'supply' and kind == 'chip' and names:
            text = 'Missing: its lowest or highest supply voltage.'
        else:
            text = f'Missing: {" and ".join(labels)}.' if labels else 'Everything it needs is filled in.'
        add(feature, not names, text, 'values')
    if component['component_type'] == 'Others':
        cad = component['cad']
        if kind in ('chip', '') or 'symbol' in cad:
            has_symbol = 'symbol' in cad
            has_table = bool(load_pins(component['id']))
            if has_symbol:
                text = 'It has a KiCad symbol.'
            elif has_table:
                text = 'It has a pin table, but no KiCad symbol.'
            else:
                text = 'Missing: a KiCad symbol or a pin table, which list its pins.'
            add('pins', has_symbol or has_table, text, 'files')
        has_size = bool({'footprint', 'model'} & set(cad)) or bool(find_part_package(as_tray_part(component)))
        text = 'Its size is known.' if has_size else 'Missing: a KiCad footprint or 3D model, or a package name.'
        add('tray', has_size, text, 'files')
    return found


def as_tray_part(component):
    return {'component': component, 'description': component['description'], 'part_number': component['id']}


# What a project is ready for.


def state(status, text='', parts=(), go=None):
    """status is ready, missing, not_needed or unknown.

    go is the page of the project where it is put right, '' for its parts.
    """
    return {'status': status, 'text': text, 'parts': list(parts), 'go': go}


def part(line, go, text=''):
    """go tells where the part lacks something: its values, profile, files or pins, or nothing for the project."""
    component_id = line['component_id']
    return {'name': name_of(line), 'component_id': component_id, 'go': go if component_id else '', 'text': text}


def named(count, one, many):
    return f'{count} {one if count == 1 else many}'


def look_at_power(project_id):
    power = evaluate_project(project_id)
    return power, load_connections(project_id)


def supply_states(power, connections):
    """Return the states of the needs of the power budget."""
    has_source = any(rail['kind'] == 'source' for rail in power['rails'])
    lacking, loose, silent, open_limits, on_rails = [], [], [], [], 0
    for entry in power['lines'].values():
        line, profile = entry['line'], entry['profile']
        if entry['guess'] in ('source', 'regulator'):
            text = 'its voltage' if entry['guess'] == 'source' else 'its type and output voltage'
            lacking.append(part(line, 'values', text))
            continue
        gaps = [gap for index in range(len(profile['outputs'])) for gap in output_columns(entry, index)[1]]
        if gaps:
            go = 'profile' if entry['is_own'] else 'values'
            lacking.append(part(line, go if entry['values'] or go == 'profile' else 'values', ', '.join(gaps).lower()))
        for key in input_keys(profile):
            # Resistors and the like, and what only gives, draw nothing by themselves.
            if not profile['inputs'] and (profile['outputs'] or line['component_type'] not in ('Others', 'LEDs')):
                continue
            found = input_state(entry, key, connections)
            feeds = outputs_from(profile, key)
            if found['rail_id'] is None:
                loose.append(part(line, '', 'its input' if profile['outputs'] else ''))
            else:
                on_rails += 1
                if found['effective']['current_a'] is None and not feeds:
                    silent.append(part(line, 'profile'))
            if found['min_v'] is None and found['max_v'] is None and line['component_type'] == 'Others':
                open_limits.append(part(line, 'values'))
    everything = bool(power['lines'])
    return {
        'source': state('ready')
        if has_source
        else state('missing', 'The project has no power source yet. Add a battery, a USB port or a rail.', go='/power'),
        'supplies': state('missing', 'These make no rail yet:', lacking) if lacking else state('ready'),
        'rails': state('missing', 'The project has no parts yet.', go='')
        if not everything
        else state('missing', 'Choose a rail for:', unique(loose), '/power')
        if loose
        else state('ready'),
        'currents': state('missing', 'What they draw is not known yet:', unique(silent), '/power')
        if silent
        else state('ready')
        if on_rails
        else state('unknown', 'No part is on a rail yet.', go='/power'),
        'limits': state('missing', 'Not filled in for:', unique(open_limits)) if open_limits else state('ready'),
    }


def unique(parts):
    return list({(row['name'], row['text']): row for row in parts}.values())


def check_power(project_id):
    return supply_states(*look_at_power(project_id))


def check_widths(project_id):
    power, _connections = look_at_power(project_id)
    figures = power['figures']
    rails = power['rails']
    without = [rail['name'] for rail in rails if not figures.get(rail['id'], {}).get('current_a')]
    if not rails:
        current = state('missing', 'The project has no supply rails yet.', go='/power')
    elif without:
        status = 'missing' if len(without) == len(rails) else 'unknown'
        current = state(status, f'Nothing draws a current from {", ".join(without)} yet.', go='/power')
    else:
        current = state('ready')
    open_rails = [rail['name'] for rail in rails if not (rail.get('trace_mm') or rail.get('cable_mm'))]
    length = state('missing', f'No length for {", ".join(open_rails)}.', go='/power') if open_rails else state('ready')
    return {'current': current, 'length': length}


def check_supply(project_id):
    states = {'regulators': check_regulators()}
    if project_id is None:
        return states
    power, connections = look_at_power(project_id)
    unknown = [
        part(entry['line'], 'values')
        for entry in power['lines'].values()
        if entry['line']['component_type'] == 'Others'
        and entry['guess'] not in ('source', 'regulator')
        and any(needs_voltage(entry, key, connections) for key in input_keys(entry['profile']))
    ]
    budget = supply_states(power, connections)
    draws = [
        part(entry['line'], 'profile')
        for entry in power['lines'].values()
        if entry['guess'] not in ('source', 'regulator')
        and entry['line']['component_type'] == 'Others'
        and not entry['profile']['outputs']
        and not any(
            load_currents({**input_state(entry, key, connections)['effective'], 'pieces': entry['line']['quantity']})[0]
            for key in input_keys(entry['profile'])
        )
    ]
    return states | {
        'source': budget['source']
        if budget['source']['status'] == 'ready'
        else state('unknown', 'The project has none yet. Type its voltage on this page.'),
        'voltages': state('missing', 'Their supply voltage is not known:', unknown)
        if unknown
        else state('ready')
        if power['lines']
        else state('missing', 'The project has no parts yet.', go=''),
        'currents': state('missing', 'What they draw is not known yet:', unique(draws), '/power')
        if draws
        else state('ready'),
    }


def needs_voltage(entry, key, connections):
    """Tell whether an input is on no rail, and nothing says which voltage it needs."""
    found = input_state(entry, key, connections)
    is_open = found['rail_id'] is None and found['min_v'] is None and found['max_v'] is None
    return is_open and not entry['profile']['outputs']


def check_regulators():
    _usable, incomplete, _components = own_regulators()
    if not incomplete:
        return state('ready')
    parts = [{'name': name, 'component_id': name, 'go': 'values', 'text': ''} for name in incomplete]
    return state('missing', 'Left out, since their type or output voltage is not known:', parts)


def check_connections(project_id):
    found = look_at_project(project_id)
    lines = {row['line_id']: row for row in found['parts']}
    connections = found['connections']
    if not connections:
        chips = sum(1 for row in lines.values() if not row['is_passive'])
        if chips < 2:
            return {'chips': state('missing', 'Add at least two chips to the parts of the project first.', go='')}
        return {'chips': state('missing', 'Add a connection and choose its chips.', go='/connections')}

    def chips_where(is_open, go):
        rows = [row for connection in connections for row in connection['parts'] if is_open(connection, row)]
        return unique([part({**lines[row['line_id']], 'module_id': None}, go) for row in rows])

    short = [
        connection['name'] or 'A connection'
        for connection in connections
        if len(connection['parts']) < 2
        or (connection['kind'] in ('i2c', 'spi') and all(row['role'] != 'controller' for row in connection['parts']))
    ]
    voltages = chips_where(lambda _connection, row: row['signal_v'] is None, '')
    addresses = chips_where(
        lambda connection, row: connection['kind'] == 'i2c' and row['role'] == 'device' and not row['uses_address'],
        'values',
    )
    values = load_values()
    limits = chips_where(
        lambda _connection, row: (
            not ({'signal_max_v', 'high_min_v'} & set(values.get(lines[row['line_id']]['component_id'], {})))
        ),
        'values',
    )
    return {
        'chips': state('missing', f'Lacks a second chip or its controller: {", ".join(short)}.', go='/connections')
        if short
        else state('ready'),
        'voltages': state('missing', 'Choose a rail for:', voltages, '/power') if voltages else state('ready'),
        'addresses': state('not_needed', 'Not needed here, since the project has no I²C bus.')
        if all(connection['kind'] != 'i2c' for connection in connections)
        else state('missing', 'No address yet:', addresses, '/connections')
        if addresses
        else state('ready'),
        'limits': state('missing', 'The usual limits count for:', limits) if limits else state('ready'),
    }


def check_pins(project_id):
    chips = list_chips(project_id)
    if not chips:
        return {
            'chips': state('missing', 'The project has no chip from your inventory yet.', go=''),
            'symbols': state('unknown'),
        }
    without = [
        {'name': row['part_number'], 'component_id': row['part_number'], 'go': 'files', 'text': row['problem']}
        for row in chips
        if not row['pins']
    ]
    # Boards and connectors are among these parts too, so one with pins is enough to work with.
    status = 'missing' if len(without) == len(chips) else 'unknown'
    text = 'No pins to plan, since the symbol and the pin table are missing for:'
    symbols = state(status, text, without) if without else state('ready')
    bare = [
        {'name': row['part_number'], 'component_id': row['part_number'], 'go': 'pins', 'text': ''}
        for row in chips
        if row['pins'] and not row['pins_with_options']
    ]
    if bare:
        functions = state('missing', 'Neither the symbol nor the pin table names functions for the pins of:', bare)
    else:
        functions = state('unknown' if len(without) == len(chips) else 'ready')
    return {'chips': state('ready'), 'symbols': symbols, 'functions': functions}


def check_diagram(project_id):
    blocks = list_blocks(project_id)
    has_parts = any(block['parts'] for block in blocks)
    return {
        'blocks': state('ready') if blocks else state('missing', 'Add the first block.', go='/diagram'),
        'parts': state('ready') if has_parts else state('missing', 'No block has parts yet.', go='/diagram'),
    }


def check_tray(project_id):
    parts = list_tray_parts(project_id)
    if not parts:
        return {'parts': state('missing', 'The project has no parts yet.', go=''), 'sizes': state('unknown')}
    typed = load_layout(project_id)['sizes']
    without = [
        {'name': row['part_number'], 'component_id': row['component'] and row['component']['id'], 'go': '', 'text': ''}
        | ({'go': 'files'} if row['component'] else {})
        for row in parts
        if not (row['footprint'] or row['package'] or row['key'] in typed)
        and 'model' not in (row['component'] or {}).get('cad', ())
    ]
    return {
        'parts': state('ready'),
        'sizes': state('missing', 'No size known for:', unique(without), '/tray') if without else state('ready'),
    }


def check_compare(_project_id):
    count = get_db().execute('SELECT COUNT(*) FROM projects').fetchone()[0]
    return {
        'projects': state('ready') if count > 1 else state('missing', 'Copy a project, or make a second one.'),
        'prices': state('ready') if ready_suppliers() else state('missing', 'Neither is connected yet.'),
    }


def count_stock(component_type, column):
    rows = find_components({'component_type': component_type})[0]
    return sum(1 for row in rows if row['quantity'] and row[column])


def check_filter(_project_id):
    states = {}
    for key, kind, column in (
        ('resistors', 'Resistors', 'resistance_ohm'),
        ('capacitors', 'Capacitors', 'capacitance_pf'),
    ):
        count = count_stock(kind, column)
        states[key] = (
            state('ready', f'You have {count} to choose from.')
            if count
            else state('missing', f'You have no {kind.lower()} with a value in stock.')
        )
    return states


def check_calculators(project_id):
    count = count_stock('Resistors', 'resistance_ohm') + count_stock('Capacitors', 'capacitance_pf')
    states = {
        'stock': state('ready')
        if count
        else state('missing', 'You have no resistors or capacitors with a value in stock.')
    }
    if project_id is not None:
        everything, values = {row['id']: row for row in find_components({})[0]}, load_values()
        used = get_db().execute('SELECT DISTINCT component_id FROM project_parts WHERE project_id = ?', (project_id,))
        without = []
        for (component_id,) in used:
            component = everything.get(component_id)
            if component is None:
                continue
            own = values.get(component_id, {})
            kind = kind_of(component, own)
            if names := missing_values(kind, own, component).get('calculators'):
                text = ', '.join(KINDS[kind][1][name].label.lower() for name in names)
                without.append({'name': component_id, 'component_id': component_id, 'go': 'values', 'text': text})
        states['values'] = state('missing', 'Not filled in for:', without) if without else state('ready')
    return states


CHECKS = {
    'power': check_power,
    'widths': check_widths,
    'supply': check_supply,
    'connections': check_connections,
    'pins': check_pins,
    'diagram': check_diagram,
    'tray': check_tray,
    'compare': check_compare,
    'filter': check_filter,
    'calculators': check_calculators,
}
# These also say something without a project, about the inventory.
WITHOUT_PROJECT = ('supply', 'compare', 'filter', 'calculators')


def guide(key, project_id=None):
    """Return how a feature works, and for each thing it needs whether the project or the inventory has it.

    state is None where the app cannot tell. missing counts what is needed and not there.
    """
    found = describe_feature(key)
    states = CHECKS[key](project_id) if project_id is not None or key in WITHOUT_PROJECT else {}
    for need in found['needs']:
        need['state'] = states.get(need['key'])
    found['missing'] = sum(
        1 for need in found['needs'] if need['is_required'] and need['state'] and need['state']['status'] == 'missing'
    )
    return found
