"""How large a part is, judged by the name of its package, for parts without a footprint or 3D model.

The sizes are the usual ones of each package in millimeters, legs included. Makers differ by a few tenths, so the
interface calls them typical.
"""

import re

# Length, width, height and the look for the drawing. The length runs from left to right.
CHIPS = {
    '01005': (0.4, 0.2, 0.15),
    '0201': (0.6, 0.3, 0.3),
    '0402': (1.0, 0.5, 0.4),
    '0603': (1.6, 0.8, 0.5),
    '0805': (2.0, 1.25, 0.65),
    '1008': (2.5, 2.0, 1.2),
    '1206': (3.2, 1.6, 0.8),
    '1210': (3.2, 2.5, 1.2),
    '1806': (4.5, 1.6, 1.2),
    '1812': (4.5, 3.2, 1.5),
    '2010': (5.0, 2.5, 0.6),
    '2220': (5.7, 5.0, 1.8),
    '2512': (6.3, 3.2, 0.6),
}
# Names as they are after clean(): in capitals, with a single dash or nothing between their pieces.
NAMED = (
    (r'SOT-?223(?:-?\d)?', 'SOT-223', 6.5, 7.0, 1.7, 'tab', 4),
    (r'SOT-?89(?:-?\d)?', 'SOT-89', 4.5, 4.1, 1.5, 'tab', 4),
    (r'SOT-?23-?8|8-?SOT-?23', 'SOT-23-8', 2.9, 2.8, 1.3, 'gullwing', 8),
    (r'SOT-?23-?6|6-?SOT-?23|TSOT-?23-?6|SC-?74', 'SOT-23-6', 2.9, 2.8, 1.3, 'gullwing', 6),
    (r'SOT-?23-?5|5-?SOT-?23|TSOT-?23-?5', 'SOT-23-5', 2.9, 2.8, 1.3, 'gullwing', 5),
    (r'SOT-?23(?:-?3)?|3-?SOT-?23|TO-?236(?:-?3)?', 'SOT-23', 2.9, 2.4, 1.1, 'gullwing', 3),
    (r'SOT-?363|SC-?70-?6', 'SOT-363', 2.0, 2.1, 1.0, 'gullwing', 6),
    (r'SOT-?353|SC-?70-?5', 'SOT-353', 2.0, 2.1, 1.0, 'gullwing', 5),
    (r'SOT-?323|SC-?70(?:-?3)?', 'SOT-323', 2.0, 2.1, 1.0, 'gullwing', 3),
    (r'SOD-?123(?:F|FL|W)?', 'SOD-123', 3.7, 1.6, 1.1, 'diode', 2),
    (r'SOD-?323(?:F|HE)?|SC-?76', 'SOD-323', 2.5, 1.3, 1.0, 'diode', 2),
    (r'SOD-?523|SC-?79', 'SOD-523', 1.6, 0.8, 0.6, 'diode', 2),
    (r'SOD-?80C?|MINI-?MELF|LL-?34', 'MiniMELF', 3.5, 1.5, 1.5, 'diode', 2),
    (r'DO-?214AC|SMA', 'SMA', 5.2, 2.6, 2.3, 'diode', 2),
    (r'DO-?214AA|SMB', 'SMB', 5.4, 3.6, 2.3, 'diode', 2),
    (r'DO-?214AB|SMC', 'SMC', 7.9, 5.9, 2.3, 'diode', 2),
    # Lying down, with the legs bent for a grid of 2.54 mm.
    (r'DO-?35|DO-?204AH', 'DO-35', 8.1, 2.0, 2.0, 'axial', 2),
    (r'DO-?41|DO-?204AL', 'DO-41', 10.7, 2.7, 2.7, 'axial', 2),
    (r'DO-?201(?:AD|AE)?', 'DO-201', 16.0, 5.3, 5.3, 'axial', 2),
    (r'TO-?92(?:-?3)?', 'TO-92', 4.8, 3.8, 6.5, 'to92', 3),
    (r'TO-?220(?:AB|FP|F)?(?:-?[35])?', 'TO-220', 10.2, 4.6, 19.0, 'to220', 3),
    (r'TO-?247(?:AC|AD)?(?:-?3)?', 'TO-247', 15.9, 5.0, 25.0, 'to220', 3),
    (r'TO-?252(?:AA)?(?:-?[35])?|D-?PAK', 'TO-252', 6.6, 10.0, 2.3, 'tab', 3),
    (r'TO-?263(?:AB)?(?:-?[357])?|D2-?PAK', 'TO-263', 10.2, 15.0, 4.5, 'tab', 3),
    (r'ESP32-?(?:S\d-?|C\d-?)?WROOM(?:-?\w+)*', 'ESP32-WROOM', 18.0, 25.5, 3.2, 'module', 0),
    (r'ESP-?12[EFS]?', 'ESP-12', 16.0, 24.0, 3.2, 'module', 0),
)
NAMED = tuple((re.compile(rf'(?<![A-Z0-9])(?:{pattern})(?![A-Z0-9])'), *size) for pattern, *size in NAMED)
QFP_SIZES = {32: 9, 44: 12, 48: 9, 52: 12, 64: 12, 80: 14, 100: 16, 128: 22, 144: 22, 176: 26, 208: 30}
QFN_SIZES = {8: 3, 10: 3, 12: 3, 16: 3, 20: 4, 24: 4, 28: 5, 32: 5, 36: 6, 40: 6, 48: 7, 56: 7, 64: 9, 68: 8, 76: 9}
# The number of legs is before or after the name, such as 8-SOIC, 8SOIC or SOIC-8.
FAMILY = re.compile(
    r'(?<![A-Z0-9])(?:(\d{1,3})-?)?'
    r'([LT]?QFP|[VWUX]?QFN|[VWUX]?S?DFN|[VWUX]?SON|HTSSOP|TSSOP|SSOP|QSOP|[VH]SSOP|MSOP|SOIC|SOP|SO|P?C?DIP)'
    r'(?:-?(\d{1,3}))?(W)?(?![A-Z0-9])'
)
NUMBER = r'(\d{1,3}(?:\.\d{1,3})?)'
MEASURED = re.compile(
    rf'(?<![\d.A-Z]){NUMBER}\s*(?:MM)?\s*(?:\([LWD]\))?\s*[X×*]\s*{NUMBER}\s*(?:MM)?\s*(?:\([LWD]\))?'
    rf'(?:\s*[X×*]\s*{NUMBER})?\s*MM(?![A-Z0-9])'
)
CHIP = re.compile(rf'(?<![\d.A-Z])({"|".join(CHIPS)})(?![\d.A-Z])')
# These could also be a year or a value, so they only count where the size of the part is.
UNSURE_CHIPS = {'2010', '1806', '1008', '2220', '2512'}
ROUND_LED = re.compile(r'(?<![\d.])(3|5|8|10)\s*MM|T-?1(?:-?(3/4))?(?![A-Z0-9])')
MAX_SIZE = 500


def clean(text):
    text = text.upper().replace('_', '-').replace('–', '-')
    return re.sub(r'\s*-\s*', '-', text)


def describe(name, width, depth, height, look, pins=0):
    return {'name': name, 'width': width, 'depth': depth, 'height': height, 'look': look, 'pins': pins}


def find_package(component_type, size, *texts):
    """Return the size and look of a package, or None.

    size is what the part has as its size or package. The others may name it among other things, best first.
    """
    size = clean(size or '')
    for index, text in enumerate([size, *map(clean, texts)]):
        found = read_text(component_type, text, is_size=not index) if text else None
        if found:
            return found
    return None


def read_text(component_type, text, is_size):
    if component_type == 'LEDs' and (match := ROUND_LED.search(text)):
        diameter = float(match[1]) if match[1] else 5.0 if match[2] else 3.0
        return describe(f'{diameter:g} mm LED', diameter + 0.9, diameter + 0.9, diameter * 1.7, 'round-led', 2)
    measured = read_measures(text)
    for pattern, name, width, depth, height, look, pins in NAMED:
        if pattern.search(text):
            return describe(name, width, depth, height, look, pins)
    if match := FAMILY.search(text):
        found = read_family(match, measured)
        if found:
            return found
    match = CHIP.search(text)
    if match and (is_size or match[1] not in UNSURE_CHIPS):
        width, depth, height = CHIPS[match[1]]
        if component_type == 'Capacitors':
            # They are nearly as high as they are wide.
            height = round(min(depth, 2.5) * 0.9, 2)
        elif component_type == 'Inductors':
            height = depth
        look = {'Capacitors': 'capacitor', 'LEDs': 'chip-led', 'Inductors': 'inductor'}.get(component_type, 'chip')
        return describe(match[1], width, depth, height, look, 2)
    if measured:
        width, depth, height = measured
        name = ' × '.join(f'{value:g}' for value in measured if value) + ' mm'
        return describe(name, width, depth, height or round(min(width, depth) / 2, 2), 'box')
    return None


def read_measures(text):
    """Return the length, width and height in a text such as 5.0x5.0x1.2mm. The height can be None."""
    match = MEASURED.search(text)
    if not match:
        return None
    values = [float(value) if value else None for value in match.groups()]
    return values if all(value is None or 0 < value <= MAX_SIZE for value in values) else None


def read_family(match, measured):
    """Return a package that comes with different numbers of legs. Without the number, its size is not known."""
    before, family, after, wide = match.groups()
    pins = int(after or before or 0)
    if not 4 <= pins <= 300:
        return None
    name = f'{family}-{pins}'
    if family.endswith('QFP'):
        side = QFP_SIZES.get(pins)
        return describe(name, side, side, 1.6 if family == 'LQFP' else 1.2, 'quad', pins) if side else None
    if family.endswith(('QFN', 'DFN', 'SON')):
        width, depth, height = measured or (QFN_SIZES.get(pins), QFN_SIZES.get(pins), None)
        # The two rows of a DFN are drawn like the four of a QFN.
        return describe(name, width, depth, height or 0.9, 'leadless', pins) if width else None
    rows = (pins + 1) // 2
    # Two rows of legs. The parts lie as in their datasheet: the rows are at the left and at the right.
    if family.endswith('DIP'):
        return describe(name, 7.9 if pins < 28 else 15.5, round(rows * 2.54 + 0.2, 2), 4.5, 'dip', pins)
    if family in ('TSSOP', 'HTSSOP'):
        return describe(name, 6.4, round(max(rows * 0.65 + 0.4, 3.0), 2), 1.2, 'gullwing-long', pins)
    if family in ('MSOP', 'VSSOP', 'HSSOP'):
        return describe(name, 4.9, 3.0, 1.1, 'gullwing-long', pins)
    if family == 'QSOP':
        return describe(name, 6.0, round(rows * 0.635 + 0.3, 2), 1.7, 'gullwing-long', pins)
    if family == 'SSOP':
        return describe(name, 7.8, round(rows * 0.65 + 0.6, 2), 2.0, 'gullwing-long', pins)
    is_wide = wide or pins > 16
    return describe(
        name, 10.3 if is_wide else 6.0, round(rows * 1.27 - 0.1, 2), 2.5 if is_wide else 1.7, 'gullwing-long', pins
    )
