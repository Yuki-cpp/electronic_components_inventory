"""Reading specifications from the suppliers' descriptions and attributes."""

import re
from decimal import Decimal

LED_COLOR_PATTERN = r'\b(WARM WHITE|COOL WHITE|RGB|RED|ORANGE|AMBER|YELLOW|GREEN|BLUE|WHITE|PINK|PURPLE|IR|INFRARED)\b'
CAPACITANCE_UNIT_MAP = {
    'pf': 'pF',
    'nf': 'nF',
    'uf': 'uF',
    'µf': 'uF',
    'mf': 'mF',
    'f': 'F',
}
SMD_SIZE_CODES = (
    '01005',
    '0201',
    '0402',
    '0603',
    '0805',
    '1206',
    '1210',
    '1812',
    '2010',
    '2220',
    '2225',
    '2512',
)


def infer_component_type(description):
    normalized = description.upper()
    # DigiKey starts these descriptions with the kind of part. LED drivers and TVS diodes start differently.
    if re.match(r'(FIXED IND|IND|INDUCTOR)\b', normalized):
        return 'Inductors'
    if re.match(r'LED\b(?!.*\b(DRIVER|MODULE|HOLDER|STRIP)\b)', normalized):
        return 'LEDs'
    if re.match(r'DIODE\b(?!.*\b(BRIDGE|TVS)\b)', normalized):
        return 'Diodes'
    if 'CAPACITOR' in normalized or re.search(r'\bCAP\b', normalized):
        return 'Capacitors'
    if (
        'RESISTOR' in normalized
        or re.search(r'\bRES\b', normalized)
        or re.search(r'\b\d+(?:\.\d+)?\s*[KM]?\s*OHMS?\b', normalized)
    ):
        return 'Resistors'
    return 'Others'


def parse_description(description, component_type):
    specs = {}
    normalized = description.upper()
    if component_type == 'Resistors':
        res_match = re.search(r'(\d+(?:\.\d+)?)\s*(MILLI|M|K)?\s*OHMS?\b', normalized)
        if res_match:
            number, prefix = res_match.group(1), res_match.group(2)
            if prefix == 'MILLI':
                specs['resistance_ohm'] = format((Decimal(number) / Decimal('1000')).normalize(), 'f')
            elif prefix == 'K':
                specs['resistance_ohm'] = f'{number}k'
            elif prefix == 'M':
                specs['resistance_ohm'] = f'{number}M'
            else:
                specs['resistance_ohm'] = number
        tol_match = re.search(r'(?:±|\+/-)?\s*(\d+(?:\.\d+)?)\s*%', normalized)
        if tol_match:
            specs['tolerance_percent'] = tol_match.group(1)
        power = parse_power(normalized)
        if power:
            specs['power_w'] = power
        size = parse_case_code(normalized)
        if size:
            specs['size_code'] = size
    elif component_type == 'Capacitors':
        cap_value, cap_unit = parse_capacitance(description)
        if cap_value:
            specs['capacitance'] = cap_value
            specs['capacitance_unit'] = cap_unit
        voltage = parse_voltage(description)
        if voltage:
            specs['voltage_v'] = voltage
        tol_match = re.search(r'(?:±|\+/-)?\s*(\d+(?:\.\d+)?)\s*%', description)
        if tol_match:
            specs['tolerance_percent'] = tol_match.group(1)
        dielectric = parse_capacitor_type_from_text(normalized)
        if dielectric:
            specs['capacitor_type'] = dielectric
        size = parse_case_code(normalized, exclude_tokens={cap_value} if cap_value else ())
        if size:
            specs['size_code'] = size
    elif component_type == 'Inductors':
        specs['inductance'], specs['inductance_unit'] = parse_inductance(description)
        tolerance = re.search(r'([\d.]+)\s*%', normalized)
        specs['tolerance_percent'] = tolerance.group(1) if tolerance else ''
        specs['current_a'] = parse_current(normalized)
        specs['size_code'] = parse_package(normalized)
    elif component_type == 'LEDs':
        color = re.search(LED_COLOR_PATTERN, normalized)
        if color:
            specs['led_color'] = {'RGB': 'RGB', 'IR': 'Infrared'}.get(color.group(1), color.group(1).title())
        specs['size_code'] = parse_package(normalized)
    elif component_type == 'Diodes':
        kinds = (
            ('SCHOTTKY', 'Schottky'),
            ('ZENER', 'Zener'),
            ('GEN PURP', 'Rectifier'),
            ('STANDARD', 'Rectifier'),
            ('RECT', 'Rectifier'),
        )
        specs['diode_type'] = next((kind for word, kind in kinds if word in normalized), '')
        specs['voltage_v'] = parse_voltage(normalized)
        specs['current_a'] = parse_current(normalized)
        specs['power_w'] = parse_power(normalized)
        specs['size_code'] = parse_package(normalized)
    return specs


def mapped_attribute_values(attributes, component_type):
    if component_type == 'Resistors':
        return {
            'resistance_ohm': parse_resistance_attribute(attributes.get('Resistance', '')),
            'tolerance_percent': parse_attribute_number(attributes.get('Tolerance', ''), r'([\d.]+)'),
            'power_w': parse_power(attributes.get('Power (Watts)', '')),
            'size_code': parse_case_code(attributes.get('Package / Case', '')),
        }
    if component_type == 'Capacitors':
        capacitance, unit = parse_capacitance(attributes.get('Capacitance', ''))
        cap_type = (
            attributes.get('Temperature Coefficient', '')
            or attributes.get('Dielectric', '')
            or parse_capacitor_type_from_text(attributes.get('Category', '').upper())
        )
        return {
            'capacitance': capacitance,
            'capacitance_unit': unit,
            'capacitor_type': cap_type,
            'tolerance_percent': parse_attribute_number(attributes.get('Tolerance', ''), r'([\d.]+)'),
            'voltage_v': parse_voltage(attributes.get('Voltage - Rated', '')),
            'size_code': parse_case_code(attributes.get('Package / Case', '')),
        }
    package = attributes.get('Package / Case', '')
    supplier_package = attributes.get('Supplier Device Package', '')
    if component_type == 'Inductors':
        inductance, unit = parse_inductance(attributes.get('Inductance', ''))
        return {
            'inductance': inductance,
            'inductance_unit': unit,
            'current_a': parse_current(attributes.get('Current Rating (Amps)', '').upper()),
            'tolerance_percent': parse_attribute_number(attributes.get('Tolerance', ''), r'([\d.]+)\s*%'),
            'size_code': parse_case_code(package) or parse_dimensions(attributes.get('Size / Dimension', '')),
        }
    if component_type == 'LEDs':
        size = parse_package(supplier_package.upper())
        return {
            'led_color': parse_led_color(attributes.get('Color', '')),
            'size_code': size if size.endswith('mm') else parse_case_code(package) or size,
        }
    if component_type == 'Diodes':
        zener = attributes.get('Voltage - Zener (Nom) (Vz)', '')
        technology = attributes.get('Technology', '')
        return {
            'diode_type': (
                'Zener' if zener else 'Schottky' if 'Schottky' in technology else 'Rectifier' if technology else ''
            ),
            'voltage_v': parse_voltage(zener or attributes.get('Voltage - DC Reverse (Vr) (Max)', '')),
            'current_a': parse_current(attributes.get('Current - Average Rectified (Io)', '').upper()),
            'power_w': parse_power(attributes.get('Power - Max', '')),
            'size_code': parse_package(supplier_package.upper()) or parse_package(package.upper()),
        }
    return {}


def parse_attribute_number(value, pattern):
    match = re.search(pattern, value)
    return match.group(1) if match else ''


def parse_resistance_attribute(value):
    match = re.search(r'([\d.]+)\s*(m|k|K|M)?\s*Ohms?\b', value, re.IGNORECASE)
    if not match:
        return parse_attribute_number(value, r'([\d.]+)')
    number = match.group(1)
    prefix = match.group(2)
    if prefix == 'm':
        return format((Decimal(number) / Decimal('1000')).normalize(), 'f')
    if prefix in ('k', 'K'):
        return f'{number}k'
    if prefix == 'M':
        return f'{number}M'
    return number


def parse_capacitance(value):
    match = re.search(r'([\d.]+)\s*(pF|nF|uF|µF|mF|F)\b', value, re.IGNORECASE)
    if not match:
        return '', ''
    unit = CAPACITANCE_UNIT_MAP.get(match.group(2).lower(), '')
    return match.group(1), unit


def parse_inductance(value):
    match = re.search(r'([\d.]+)\s*([NUM]?H)\b', re.sub('[µμ]', 'u', value).upper())
    if not match:
        return '', ''
    return match.group(1), {'NH': 'nH', 'UH': 'uH', 'MH': 'mH', 'H': 'H'}[match.group(2)]


def parse_voltage(value):
    match = re.search(r'([\d.]+)\s*(k)?V(?:DC|AC|OLTS?)?\b', value, re.IGNORECASE)
    if not match:
        return ''
    if match.group(2):
        return format((Decimal(match.group(1)) * Decimal('1000')).normalize(), 'f')
    return match.group(1)


def parse_current(value):
    match = re.search(r'([\d.]+)\s*(M?A)(?:MPS?)?\b', value)
    if not match:
        return ''
    return f'{match.group(1)}m' if match.group(2) == 'MA' else match.group(1)


def parse_power(value):
    fraction = re.search(r'(\d+)\s*/\s*(\d+)\s*W(?:ATTS?)?\b', value, re.IGNORECASE)
    if fraction:
        return str(Decimal(fraction.group(1)) / Decimal(fraction.group(2)))
    milliwatts = re.search(r'([\d.]+)\s*mW(?:ATTS?)?\b', value, re.IGNORECASE)
    if milliwatts:
        return format((Decimal(milliwatts.group(1)) / Decimal('1000')).normalize(), 'f')
    watts = re.search(r'([\d.]+)\s*W(?:ATTS?)?\b', value, re.IGNORECASE)
    return watts.group(1) if watts else ''


def parse_capacitor_type_from_text(normalized):
    dielectric_match = re.search(r'\b(X7R|X5R|X6S|X7S|X8R|C0G|NP0|Y5V|Z5U)\b', normalized)
    if dielectric_match:
        return dielectric_match.group(1)
    # First, because "tantalum" ends like "aluminum" starts.
    if 'TANT' in normalized:
        return 'Tantalum'
    if 'ALUM' in normalized or 'ELECTROLYTIC' in normalized:
        return 'Aluminum Electrolytic'
    if 'FILM' in normalized:
        return 'Film'
    if 'POLY' in normalized:
        return 'Polymer'
    if 'CER' in normalized:
        return 'Ceramic'
    return ''


def parse_led_color(value):
    """Read a color such as "Red" or "White, Warm"."""
    color = value.split(' (')[0]
    if color.startswith('White, '):
        return f'{color[7:]} White'
    return 'RGB' if 'Red, Green, Blue' in color else color


def parse_case_code(value, exclude_tokens=()):
    smd_match = re.search(r'\b(' + '|'.join(SMD_SIZE_CODES) + r')\b', value)
    if smd_match:
        return smd_match.group(1)
    for match in re.finditer(r'\b(\d{4})\b', value):
        if match.group(1) not in exclude_tokens:
            return match.group(1)
    package_match = re.search(r'\b(AXIAL|RADIAL)\b', value, re.IGNORECASE)
    if package_match:
        return package_match.group(1).title()
    return ''


def parse_package(value):
    """Find a diode, LED or inductor package such as SOD-123, SMA or T-1 3/4."""
    if re.search(r'\bT-?1[ -]3/4\b|\b5MM\b', value):
        return '5 mm'
    if re.search(r'\bT-?1\b|\b3MM\b', value):
        return '3 mm'
    match = re.search(r'\b(SOD|SOT|DO|TO)-?(\d+\w*)|\b(SM[ABC]F?|MINIMELF|MELF|POWERDI\w*)\b', value)
    if match:
        return match.group(3) or f'{match.group(1)}-{match.group(2)}'
    return parse_case_code(value)


def parse_dimensions(value):
    """Turn a size such as '0.236" L x 0.236" W (6.00mm x 6.00mm)' into '6 x 6 mm'."""
    match = re.search(r'([\d.]+)mm(?: L)? x ([\d.]+)mm', value)
    return f'{float(match.group(1)):g} x {float(match.group(2)):g} mm' if match else ''
