"""Profiles to start from, for the usual kinds of parts. Each shows a part of what profiles can do."""

TEMPLATES = (
    {
        'key': 'led',
        'label': 'LED with its resistor',
        'text': 'Draws its usual current from the rail it is on, and needs a resistor that this works out.',
        'profile': {
            'params': [
                {
                    'key': 'current',
                    'label': 'Current',
                    'kind': 'number',
                    'unit': 'A',
                    'default': '',
                    'hint': 'Leave empty for the usual current of its datasheet values, or 10 mA.',
                }
            ],
            'inputs': [{'key': 'A', 'label': 'Anode', 'current': '=current'}],
            'outputs': [],
            'script': (
                '# The datasheet values of the part, if they are filled in.\n'
                "vf = values.forward_v if 'forward_v' in values else 2.0\n"
                "current = params.current or (values.current_a if 'current_a' in values else 0.01)\n"
                'supply = inputs.A.voltage\n'
                'if supply is not None and supply <= vf:\n'
                '    warn(f\'{fmt(supply, "V")} is not enough for this LED, which needs {fmt(vf, "V")}.\')\n'
            ),
        },
        'companions': [
            {
                'type': 'Resistors',
                'formula': "nearest((supply - vf) / current, 'E24', 'up')",
                'condition': 'supply is not None and supply > vf',
                'tolerance_percent': '0',
                'purpose': 'In series with the LED, to set its current',
                'quantity': '1',
            }
        ],
    },
    {
        'key': 'fixed-regulator',
        'label': 'Fixed regulator (LDO)',
        'text': 'Makes one voltage from a higher one, and turns the difference into heat.',
        'profile': {
            'params': [],
            'inputs': [{'key': 'VIN', 'label': 'Input', 'min_v': '4.5 V', 'max_v': '15 V', 'current': '50 uA'}],
            'outputs': [
                {'key': 'VOUT', 'label': 'Output', 'kind': 'linear', 'from': 'VIN', 'voltage': '3.3 V'}
                | {'max_current': '500 mA'}
            ],
            'script': '',
        },
        'companions': [
            {'type': 'Capacitors', 'value': '1uF', 'rating': '16V', 'purpose': 'At the input', 'quantity': '1'},
            {'type': 'Capacitors', 'value': '1uF', 'rating': '10V', 'purpose': 'At the output', 'quantity': '1'},
        ],
    },
    {
        'key': 'load-switch',
        'label': 'Load switch',
        'text': 'Passes its input on to the parts behind it, with the same voltage, and can turn them off.',
        'profile': {
            'params': [],
            'inputs': [{'key': 'VIN', 'label': 'Input', 'min_v': '1.1 V', 'max_v': '5.5 V', 'current': '1 uA'}],
            'outputs': [{'key': 'VOUT', 'label': 'Output', 'kind': 'passthrough', 'from': 'VIN', 'max_current': '2 A'}],
            'script': '',
        },
        'companions': [
            {'type': 'Capacitors', 'value': '1uF', 'rating': '10V', 'purpose': 'At the input', 'quantity': '1'},
        ],
    },
    {
        'key': 'adjustable-buck',
        'label': 'Adjustable buck converter',
        'text': 'Each project sets its output voltage. The feedback resistors and the efficiency follow from it.',
        'profile': {
            'params': [
                {'key': 'vout', 'label': 'Output voltage', 'kind': 'number', 'unit': 'V', 'default': '5 V'},
                {'key': 'r_bottom', 'label': 'Lower feedback resistor', 'kind': 'number', 'unit': 'Ω'}
                | {'default': '10k'},
            ],
            'inputs': [
                {'key': 'VIN', 'label': 'Input', 'min_v': '4.5 V', 'max_v': '28 V', 'current': '2 mA'}
                | {'sleep_current': '100 uA'}
            ],
            'outputs': [
                {'key': 'VOUT', 'label': 'Output', 'kind': 'switching', 'from': 'VIN', 'voltage': '=params.vout'}
                | {'max_current': '2 A', 'efficiency': '=efficiency'}
            ],
            'script': (
                "vref = values.reference_v if 'reference_v' in values else 0.8\n"
                '# Light loads are less efficient.\n'
                'efficiency = 90 if outputs.VOUT.current > 0.1 else 75\n'
                'if inputs.VIN.voltage is not None and inputs.VIN.voltage < params.vout + 0.5:\n'
                "    warn('The input is too close to the output for a buck converter.')\n"
            ),
        },
        'companions': [
            {
                'type': 'Resistors',
                'formula': "nearest(params.r_bottom * (params.vout / vref - 1), 'E96')",
                'tolerance_percent': '1',
                'purpose': 'Upper feedback resistor, from VOUT to FB',
                'quantity': '1',
            },
            {
                'type': 'Resistors',
                'formula': 'params.r_bottom',
                'tolerance_percent': '1',
                'purpose': 'Lower feedback resistor, from FB to ground',
                'quantity': '1',
            },
            {'type': 'Capacitors', 'value': '10uF', 'rating': '35V', 'purpose': 'At the input', 'quantity': '1'},
            {
                'type': 'Capacitors',
                'value': '47uF',
                'rating': '35V',
                'condition': 'inputs.VIN.voltage is not None and inputs.VIN.voltage > 12',
                'purpose': 'Bulk capacitor at the input, above 12 V',
                'quantity': '1',
            },
            {'type': 'Capacitors', 'value': '22uF', 'rating': '16V', 'purpose': 'At the output', 'quantity': '2'},
            {'type': 'Inductors', 'value': '10uH', 'rating': '3A', 'purpose': 'The inductor', 'quantity': '1'},
        ],
    },
    {
        'key': 'microcontroller',
        'label': 'Microcontroller with two supplies',
        'text': (
            'Its current grows with its clock. It needs a capacitor at each supply pin, and a crystal if it uses one. '
            'Its pins can supply small parts.'
        ),
        'profile': {
            'params': [
                {'key': 'clock_mhz', 'label': 'Clock in MHz', 'kind': 'number', 'unit': '', 'default': '48'},
                {'key': 'vdd_pins', 'label': 'VDD pins', 'kind': 'number', 'unit': '', 'default': '4'},
                {'key': 'crystal', 'label': 'Uses a crystal', 'kind': 'flag', 'default': 'no'},
                {'key': 'awake', 'label': 'Time awake', 'kind': 'number', 'unit': '%', 'default': '100%'},
            ],
            'inputs': [
                {'key': 'VDD', 'label': 'Digital supply', 'min_v': '1.8 V', 'max_v': '3.6 V'}
                | {'current': '=0.002 + 0.0003 * params.clock_mhz', 'sleep_current': '2 uA'}
                | {'active_percent': '=params.awake'},
                {'key': 'VDDA', 'label': 'Analog supply', 'min_v': '1.8 V', 'max_v': '3.6 V', 'current': '1 mA'},
            ],
            # Pins that supply something small, such as a sensor. Each project chooses the ones it uses.
            'outputs': [
                {'key': pin, 'label': f'Pin {pin}', 'kind': 'passthrough', 'from': 'VDD', 'max_current': '20 mA'}
                for pin in ('PA0', 'PA1')
            ],
            'script': (
                'for pin in range(int(params.vdd_pins)):\n'
                "    companion('Capacitors', 100e-9, f'Decoupling at VDD pin {pin + 1}')\n"
                'if params.crystal:\n'
                "    companion('Others', name='8 MHz crystal', purpose='Clock')\n"
                "    companion('Capacitors', 18e-12, 'Load capacitors of the crystal', quantity=2)\n"
            ),
        },
        'companions': [
            {'type': 'Capacitors', 'value': '1uF', 'purpose': 'At VDDA', 'quantity': '1'},
            {'type': 'Resistors', 'value': '10k', 'purpose': 'Pull-up on the reset pin', 'quantity': '1'},
        ],
    },
    {
        'key': 'battery',
        'label': 'Battery pack',
        'text': 'Its voltage and capacity follow from the cells that each project uses.',
        'profile': {
            'params': [
                {'key': 'cells', 'label': 'Cells in series', 'kind': 'number', 'unit': '', 'default': '1'},
                {'key': 'capacity', 'label': 'Capacity of a cell in mAh', 'kind': 'number', 'unit': ''}
                | {'default': '2000'},
            ],
            'inputs': [],
            'outputs': [
                {'key': 'OUT', 'label': 'Output', 'kind': 'source', 'voltage': '=params.cells * 3.7'}
                | {'max_current': '2 A', 'battery_mah': '=params.capacity'}
            ],
            'script': '',
        },
        'companions': [],
    },
    {
        'key': 'usb-c-sink',
        'label': 'USB-C socket',
        'text': 'Gives 5 V with the current that the project chooses, and needs its two CC resistors.',
        'profile': {
            'params': [
                {
                    'key': 'current',
                    'label': 'Current from the charger',
                    'kind': 'choice',
                    'choices': ['500 mA', '1.5 A', '3 A'],
                    'default': '500 mA',
                }
            ],
            'inputs': [],
            'outputs': [
                {'key': 'VBUS', 'label': 'VBUS', 'kind': 'source', 'voltage': '5 V'}
                | {'max_current': "={'500 mA': 0.5, '1.5 A': 1.5, '3 A': 3}[params.current]"}
            ],
            'script': '',
        },
        'companions': [
            {'type': 'Resistors', 'value': '5.1k', 'purpose': 'From CC1 and CC2 to ground', 'quantity': '2'},
        ],
    },
)


def find_template(key):
    return next((template for template in TEMPLATES if template['key'] == key), None)
