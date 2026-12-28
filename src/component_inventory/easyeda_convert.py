"""Turn a component of EasyEDA into a KiCad symbol and footprint.

EasyEDA describes the format at https://docs.easyeda.com/en/DocumentFormat/EasyEDA-Format-Standard/. Every shape is a
text whose fields are separated by "~". One unit is 10 mil in both drawings, and Y grows downwards.
"""

import json
import math
import re

from . import kicad
from .kicad import KicadError, quote

UNIT = 0.254
# KiCad 6 and newer read files of this version.
VERSION = '20211014'
MAX_SHAPES = 20_000
TEXT = '(effects (font (size 1.27 1.27)){})'
FOOTPRINT_TEXT = '(effects (font (size 1 1) (thickness 0.15)))'

PIN_TYPES = {'1': 'input', '2': 'output', '3': 'bidirectional', '4': 'power_in'}
# EasyEDA's layers. What is left out here only describes the look in EasyEDA, such as the metal of the legs.
LAYERS = {
    '1': 'F.Cu',
    '2': 'B.Cu',
    '3': 'F.SilkS',
    '4': 'B.SilkS',
    '5': 'F.Paste',
    '6': 'B.Paste',
    '7': 'F.Mask',
    '8': 'B.Mask',
    # An open outline on Edge.Cuts would break the outline of the user's board.
    '10': 'Dwgs.User',
    '12': 'F.Fab',
    '13': 'F.Fab',
    '14': 'B.Fab',
    '15': 'Dwgs.User',
    '99': 'F.Fab',
}
BODY = '99'
FAB_LINE = 0.1
COURTYARD_GAP = 0.25
COURTYARD_LINE = 0.05
# Shrinks the paste by more than any pad: EasyEDA's way to say that a pad has none, or that it is drawn separately.
NO_PASTE = -100

PATH_RE = re.compile(r'([MLHVACQZmlhvacqz])|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)')
VALUES = {'M': 2, 'L': 2, 'H': 1, 'V': 1, 'A': 7, 'C': 6, 'Q': 4, 'Z': 0}


def number(text, default=0.0):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value) or abs(value) > 1e7:
        raise KicadError('its contents are damaged.')
    return value


def plain(value):
    return f'{round(value, 4) + 0:.10g}'


def fields_of(shape, count):
    """Return the fields of a shape. Older ones leave out the last fields."""
    fields = shape.split('~')
    return fields + [''] * (count - len(fields))


def read_points(text):
    values = [number(value) for value in re.split(r'[\s,]+', text.strip()) if value]
    return list(zip(values[::2], values[1::2], strict=False))


# --- Paths: a list of pieces, each a list of points or an arc through three points. ---


class Arc(tuple):
    """The start, a point on the way, and the end."""

    __slots__ = ()


def read_path(text):
    """Return the runs of an SVG path. Each run is a list of pieces that follow one another."""
    tokens = PATH_RE.findall(text)
    runs, pieces = [], []
    here = start = (0.0, 0.0)
    command = ''
    position = 0
    while position < len(tokens):
        if tokens[position][0]:
            command = tokens[position][0]
            position += 1
        name = command.upper()
        if name not in VALUES:
            raise KicadError('its contents are damaged.')
        count = VALUES[name]
        values = [number(token[1], None) for token in tokens[position : position + count]]
        if len(values) < count or None in values:
            raise KicadError('its contents are damaged.')
        position += count
        base = here if command.islower() else (0.0, 0.0)
        if name == 'Z':
            if here != start:
                pieces.append([here, start])
            here = start
            # Only another command may follow.
            command = ''
            continue
        if name == 'H':
            end = (base[0] + values[0], here[1])
        elif name == 'V':
            end = (here[0], base[1] + values[0])
        else:
            end = (base[0] + values[-2], base[1] + values[-1])
        if name == 'M':
            if pieces:
                runs.append(pieces)
            pieces, start = [], end
            # More points after the first are lines.
            command = 'l' if command.islower() else 'L'
        elif name == 'A':
            pieces += read_arc(here, end, *values[:5])
        elif name in 'CQ':
            controls = [(base[0] + x, base[1] + y) for x, y in zip(values[:-2:2], values[1:-2:2], strict=True)]
            pieces.append(bend([here, *controls, end]))
        else:
            pieces.append([here, end])
        here = end
    if pieces:
        runs.append(pieces)
    return runs


def bend(controls, steps=12):
    """Return points along a Bezier curve."""
    points = []
    for step in range(steps + 1):
        along = step / steps
        level = controls
        while len(level) > 1:
            level = [
                (a[0] + (b[0] - a[0]) * along, a[1] + (b[1] - a[1]) * along)
                for a, b in zip(level, level[1:], strict=False)
            ]
        points.append(level[0])
    return points


def read_arc(start, end, rx, ry, tilt, is_large, is_clockwise):
    """Return the arc of an SVG path. See https://www.w3.org/TR/SVG11/implnote.html#ArcConversionEndpointToCenter"""
    rx, ry = abs(rx), abs(ry)
    if start == end:
        return []
    if not rx or not ry:
        return [[start, end]]
    cos, sin = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    dx, dy = (start[0] - end[0]) / 2, (start[1] - end[1]) / 2
    x, y = cos * dx + sin * dy, -sin * dx + cos * dy
    grow = math.sqrt((x / rx) ** 2 + (y / ry) ** 2)
    if grow > 1:
        rx, ry = rx * grow, ry * grow
    below = (rx * y) ** 2 + (ry * x) ** 2
    factor = math.sqrt(max(0.0, (rx * ry) ** 2 - below) / below) * (-1 if bool(is_large) == bool(is_clockwise) else 1)
    cx, cy = factor * rx * y / ry, -factor * ry * x / rx
    first = math.atan2((y - cy) / ry, (x - cx) / rx)
    turn = math.atan2((-y - cy) / ry, (-x - cx) / rx) - first
    if is_clockwise and turn < 0:
        turn += 2 * math.pi
    elif not is_clockwise and turn > 0:
        turn -= 2 * math.pi
    middle = (cos * cx - sin * cy + (start[0] + end[0]) / 2, sin * cx + cos * cy + (start[1] + end[1]) / 2)

    def at(angle):
        x, y = rx * math.cos(angle), ry * math.sin(angle)
        return middle[0] + cos * x - sin * y, middle[1] + sin * x + cos * y

    if abs(rx - ry) <= 0.05 * max(rx, ry):
        return [Arc((start, at(first + turn / 2), end))]
    steps = max(4, math.ceil(abs(turn) / math.radians(10)))
    return [[start, *(at(first + turn * step / steps) for step in range(1, steps)), end]]


def flatten(pieces):
    """Return the points along the pieces of a path, for shapes that cannot hold arcs."""
    points = []
    for piece in pieces:
        if isinstance(piece, Arc):
            piece = bow(*piece)
        points += piece if not points else piece[1:]
    return points


def bow(start, middle, end):
    """Return points along the circle through three points."""
    (ax, ay), (bx, by), (cx, cy) = start, middle, end
    twice = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(twice) < 1e-9:
        return [start, end]
    a, b, c = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    x = (a * (by - cy) + b * (cy - ay) + c * (ay - by)) / twice
    y = (a * (cx - bx) + b * (ax - cx) + c * (bx - ax)) / twice
    radius = math.hypot(ax - x, ay - y)
    first, half, last = (math.atan2(py - y, px - x) for px, py in (start, middle, end))
    turn = (last - first) % (2 * math.pi)
    if (half - first) % (2 * math.pi) > turn:
        turn -= 2 * math.pi
    steps = max(2, math.ceil(abs(turn) / math.radians(10)))
    inner = [first + turn * step / steps for step in range(1, steps)]
    return [start, *((x + radius * math.cos(angle), y + radius * math.sin(angle)) for angle in inner), end]


def merge_lines(pieces):
    """Join lines that follow one another, and keep arcs."""
    joined = []
    for piece in pieces:
        if joined and not isinstance(piece, Arc) and not isinstance(joined[-1], Arc):
            joined[-1] = joined[-1] + piece[1:]
        else:
            joined.append(piece)
    return joined


def read_component(component):
    """Return the drawings of the symbol, one for each unit, and of the footprint, as EasyEDA has them."""
    try:
        parts = component.get('subparts') or [component]
        units = [part['dataStr'] for part in parts]
        package = component['packageDetail']['dataStr']
        for drawing in (*units, package):
            shapes = drawing['shape']
            if not isinstance(drawing['head'], dict) or not all(isinstance(shape, str) for shape in shapes):
                raise KicadError('its contents are damaged.')
            if len(shapes) > MAX_SHAPES:
                raise KicadError('it has too many details.')
    except (KeyError, TypeError, AttributeError):
        raise KicadError('its contents are damaged.') from None
    return units, package


def about(drawing):
    """Return what EasyEDA says about a component, such as its manufacturer."""
    details = drawing['head'].get('c_para')
    return {key: str(value) for key, value in details.items() if value} if isinstance(details, dict) else {}


# --- Symbols ---


def convert_symbol(name, units):
    """Return a symbol library with the symbol. EasyEDA draws each unit of a part on its own."""
    details = about(units[0])
    drawn = [SymbolUnit(unit) for unit in units]
    if not any(unit.pins for unit in drawn):
        raise KicadError('it has no pins.')
    hidden = ''
    pins = [pin for unit in drawn for pin in unit.pins]
    if not any(pin['shows_number'] for pin in pins):
        hidden += ' (pin_numbers hide)'
    shows_names = any(pin['shows_name'] for pin in pins)
    hidden += f' (pin_names (offset 0.508){"" if shows_names else " hide"})'
    top = max(unit.high for unit in drawn)
    low = min(unit.low for unit in drawn)
    reference = re.sub(r'[^A-Za-z]', '', details.get('pre', '')) or 'U'
    properties = [
        ('Reference', reference, top + 1.27, ''),
        ('Value', name, low - 1.27, ''),
        ('Footprint', '', low - 3.81, ' hide'),
        ('Datasheet', '~', low - 6.35, ' hide'),
    ]
    lines = [
        f'(property {quote(key)} {quote(value)} (id {index}) (at 0 {plain(y)} 0) {TEXT.format(hide)})'
        for index, (key, value, y, hide) in enumerate(properties)
    ]
    # KiCad does not allow every character in the name of a symbol.
    name = kicad.safe_name(name)
    for index, unit in enumerate(drawn, start=1):
        pins = [write_pin(pin) for pin in unit.pins]
        lines.append(f'(symbol {quote(f"{name}_{index}_1")} {" ".join(unit.shapes + pins)})')
    symbol = f'(symbol {quote(name)}{hidden} (in_bom yes) (on_board yes) {" ".join(lines)})'
    return f'(kicad_symbol_lib (version {VERSION}) (generator component_inventory) {symbol})\n'.encode()


def write_pin(pin):
    return (
        f'(pin {pin["type"]} {pin["shape"]} (at {pin["at"]} {pin["angle"]}) (length {plain(pin["length"])})'
        f' (name {quote(pin["name"])} {TEXT.format("")}) (number {quote(pin["number"])} {TEXT.format("")}))'
    )


def middle_of_pins(drawing):
    """Return the middle of a unit. The pins stay on KiCad's grid of 50 mil if they were on EasyEDA's."""
    tips = [shape.split('~')[4:6] for shape in drawing['shape'] if shape.startswith('P~')]
    ends = [(number(tip[0]), number(tip[1])) for tip in tips if len(tip) == 2]
    if not ends:
        return number(drawing['head'].get('x')), number(drawing['head'].get('y'))
    return tuple(
        values[0] + round(((min(values) + max(values)) / 2 - values[0]) / 5) * 5 for values in zip(*ends, strict=True)
    )


class SymbolUnit:
    """One unit of a symbol, in millimeters. KiCad's Y grows upwards here, unlike in footprints."""

    def __init__(self, drawing):
        self.origin = middle_of_pins(drawing)
        self.details = ' '.join(about(drawing).values()).casefold()
        self.shapes = []
        self.pins = []
        self.low = self.high = 0.0
        read = {
            'P': self.add_pin,
            'R': self.add_rectangle,
            'E': self.add_ellipse,
            'C': self.add_circle,
            'L': self.add_line,
            'PL': self.add_polyline,
            'PG': self.add_polygon,
            'PT': self.add_path,
            'A': self.add_path,
            'PI': self.add_path,
            'T': self.add_text,
        }
        for shape in drawing['shape']:
            kind = shape.partition('~')[0]
            if kind in read:
                read[kind](shape)

    def place(self, point):
        x, y = (point[0] - self.origin[0]) * UNIT, (self.origin[1] - point[1]) * UNIT
        self.low, self.high = min(self.low, y), max(self.high, y)
        return x, y

    def pair(self, point):
        return ' '.join(map(plain, self.place(point)))

    def look(self, stroke, width, fill):
        inside = 'none'
        if fill and fill != 'none':
            inside = 'outline' if fill.casefold() == stroke.casefold() else 'background'
        line = plain(number(width, 1.0) * UNIT)
        return f'(stroke (width {line}) (type default) (color 0 0 0 0)) (fill (type {inside}))'

    def add_pin(self, shape):
        # Its parts are separated by "^^": the pin itself, its end, its line, its name, its number, a dot and a clock.
        parts = [part.split('~') for part in shape.split('^^')]
        if len(parts) < 5 or len(parts[0]) < 7:
            raise KicadError('its contents are damaged.')
        _name, _show, kind, _spice, x, y, turn = parts[0][:7]
        tip = number(x), number(y)
        runs = read_path(parts[2][0])
        inner = flatten(runs[0])[-1] if runs else tip
        dx, dy = inner[0] - tip[0], tip[1] - inner[1]
        length = math.hypot(dx, dy)
        angle = round(math.degrees(math.atan2(dy, dx)) / 90) * 90 % 360 if length else (int(number(turn)) + 180) % 360

        def label(part):
            return (part[4] if len(part) > 4 else ''), part[0] == '1'

        (name, shows_name), (pin_number, shows_number) = label(parts[3]), label(parts[4])
        has_dot = len(parts) > 5 and parts[5][0] == '1'
        has_clock = len(parts) > 6 and parts[6][0] == '1'
        self.pins.append(
            {
                'type': PIN_TYPES.get(kind, 'unspecified'),
                'shape': ('inverted_' * has_dot + 'clock' * has_clock).strip('_') or 'line',
                'at': self.pair(tip),
                'angle': angle,
                'length': length * UNIT,
                'name': name.strip() or '~',
                'number': pin_number.strip(),
                'shows_name': shows_name,
                'shows_number': shows_number,
            }
        )

    def add_rectangle(self, shape):
        _kind, x, y, _rx, _ry, width, height, stroke, line, _style, fill = fields_of(shape, 11)[:11]
        x, y, width, height = map(number, (x, y, width, height))
        look = self.look(stroke, line, fill)
        if min(width, height) >= 20:
            # The body of a chip. KiCad's own symbols fill it.
            look = look.replace('(type none)', '(type background)')
        self.shapes.append(f'(rectangle (start {self.pair((x, y))}) (end {self.pair((x + width, y + height))}) {look})')

    def add_ellipse(self, shape):
        _kind, x, y, rx, ry, stroke, line, _style, fill = fields_of(shape, 9)[:9]
        x, y, rx, ry = map(number, (x, y, rx, ry))
        if abs(rx - ry) <= 0.05 * max(rx, ry):
            self.shapes.append(
                f'(circle (center {self.pair((x, y))}) (radius {plain(rx * UNIT)}) {self.look(stroke, line, fill)})'
            )
            return
        angles = [math.radians(step * 10) for step in range(37)]
        self.lines([(x + rx * math.cos(angle), y + ry * math.sin(angle)) for angle in angles], stroke, line, fill)

    def add_circle(self, shape):
        _kind, x, y, radius, *rest = fields_of(shape, 8)
        self.add_ellipse('~'.join(['E', x, y, radius, radius, *rest]))

    def add_line(self, shape):
        _kind, x1, y1, x2, y2, stroke, line, _style, fill = fields_of(shape, 9)[:9]
        self.lines([(number(x1), number(y1)), (number(x2), number(y2))], stroke, line, fill)

    def add_polyline(self, shape):
        _kind, points, stroke, line, _style, fill = fields_of(shape, 6)[:6]
        self.lines(read_points(points), stroke, line, fill)

    def add_polygon(self, shape):
        _kind, points, stroke, line, _style, fill = fields_of(shape, 6)[:6]
        points = read_points(points)
        self.lines([*points, *points[:1]], stroke, line, fill)

    def add_path(self, shape):
        kind, path, *rest = fields_of(shape, 7)
        # Only arcs have a field for the dots that shape them, which paths lack.
        stroke, line, _style, fill = rest[1:5] if kind in ('A', 'PI') else rest[:4]
        for run in read_path(path):
            if fill and fill != 'none':
                self.lines(flatten(run), stroke, line, fill)
                continue
            for piece in merge_lines(run):
                if isinstance(piece, Arc):
                    start, middle, end = map(self.pair, piece)
                    look = self.look(stroke, line, '')
                    self.shapes.append(f'(arc (start {start}) (mid {middle}) (end {end}) {look})')
                else:
                    self.lines(piece, stroke, line, '')

    def lines(self, points, stroke, width, fill):
        if len(points) > 1:
            corners = ' '.join(f'(xy {self.pair(point)})' for point in points)
            self.shapes.append(f'(polyline (pts {corners}) {self.look(stroke, width, fill)})')

    def add_text(self, shape):
        fields = fields_of(shape, 15)
        x, y, turn, size, text, is_visible, anchor = (fields[index] for index in (2, 3, 4, 7, 12, 13, 14))
        text = text.strip()
        # The part number and the manufacturer inside the body repeat what KiCad shows beside it.
        if is_visible != '1' or not text or (len(text) > 2 and text.casefold() in self.details):
            return
        height = plain(max(0.5, number(size.removesuffix('pt'), 7.0) * 0.18))
        side = {'start': ' (justify left)', 'end': ' (justify right)'}.get(anchor, '')
        angle = plain(-number(turn) % 360 * 10)
        effects = f'(effects (font (size {height} {height})){side})'
        self.shapes.append(f'(text {quote(text)} (at {self.pair((number(x), number(y)))} {angle}) {effects})')


# --- Footprints ---


def convert_footprint(package, model=None):
    """Return a footprint. model is the file name and the placement of its 3D model, if it has one."""
    name = kicad.safe_name(about(package).get('package') or 'Footprint')
    drawn = Footprint(package)
    if not drawn.pads:
        raise KicadError('it has no pads.')
    items = [*drawn.items, *drawn.finish_pads(), drawn.courtyard()]
    top, low = drawn.low[1] - 1.5, drawn.high[1] + 1.5
    kind = 'through_hole' if drawn.has_holes else 'smd'
    texts = (
        f'(fp_text reference "REF**" (at 0 {plain(top)}) (layer "F.SilkS") {FOOTPRINT_TEXT})',
        f'(fp_text value {quote(name)} (at 0 {plain(low)}) (layer "F.Fab") {FOOTPRINT_TEXT})',
    )
    if model:
        filename, placement = model
        where = ' '.join(kicad.dump(item).replace('\n', ' ') for item in kicad.write_placement(placement))
        items.append(f'(model {quote(filename)} {where})')
    body = '\n  '.join([f'(layer "F.Cu") (attr {kind})', *texts, *items])
    return f'(footprint {quote(name)} (version {VERSION}) (generator component_inventory)\n  {body}\n)\n'.encode()


class Footprint:
    """A footprint in millimeters. Y grows downwards, in KiCad as well."""

    def __init__(self, package):
        head = package['head']
        self.origin = number(head.get('x')), number(head.get('y'))
        self.items = []
        self.pads = []
        self.paste = []
        self.has_holes = False
        self.low = [math.inf, math.inf]
        self.high = [-math.inf, -math.inf]
        read = {
            'PAD': self.add_pad,
            'TRACK': self.add_track,
            'ARC': self.add_arc,
            'CIRCLE': self.add_circle,
            'RECT': self.add_rectangle,
            'SOLIDREGION': self.add_region,
            'HOLE': self.add_hole,
            'VIA': self.add_via,
            'TEXT': self.add_text,
        }
        for shape in package['shape']:
            kind = shape.partition('~')[0]
            if kind in read:
                read[kind](shape)

    def place(self, point):
        return (point[0] - self.origin[0]) * UNIT, (point[1] - self.origin[1]) * UNIT

    def pair(self, point):
        return ' '.join(map(plain, self.place(point)))

    def reach(self, points):
        """Remember how far the pads and the body reach."""
        for point in map(self.place, points):
            for axis in (0, 1):
                self.low[axis] = min(self.low[axis], point[axis])
                self.high[axis] = max(self.high[axis], point[axis])

    def add_pad(self, shape):
        fields = fields_of(shape, 19)
        _kind, look, x, y, width, height, layer, _net, name, hole, outline, turn = fields[:12]
        length, ends, plated, _locked, paste = fields[13:18]
        x, y, width, height, hole, turn, length, paste = map(number, (x, y, width, height, hole, turn, length, paste))
        if width <= 0 or height <= 0:
            return
        corners = read_points(outline)
        across, along = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        if look != 'POLYGON':
            # The far points of a turned pad. EasyEDA and KiCad both turn it counterclockwise.
            corners = [
                (x + across * dx + along * dy, y - along * dx + across * dy)
                for dx in (-width / 2, width / 2)
                for dy in (-height / 2, height / 2)
            ]
        self.reach(corners)
        parts = []
        if look == 'POLYGON' and len(corners) > 2:
            kind, turn = 'custom', 0
            anchor = inner_point(corners, (x, y))
            points = ' '.join(
                f'(xy {plain((cx - anchor[0]) * UNIT)} {plain((cy - anchor[1]) * UNIT)})' for cx, cy in corners
            )
            x, y = anchor
            size = '0.05 0.05'
            parts.append(
                '(options (clearance outline) (anchor circle))'
                f' (primitives (gr_poly (pts {points}) (width 0) (fill yes)))'
            )
        else:
            kind = {'RECT': 'rect', 'ELLIPSE': 'circle' if width == height else 'oval', 'OVAL': 'oval'}.get(
                look, 'rect'
            )
            size = f'{plain(width * UNIT)} {plain(height * UNIT)}'
        mount, layers = 'smd', ['B' if layer == '2' else 'F']
        if hole:
            self.has_holes = True
            mount = 'np_thru_hole' if plated == 'N' else 'thru_hole'
            parts.insert(0, self.write_hole(hole, length, read_points(ends), across, along, width >= height))
            shown = '"*.Cu" "*.Mask"'
        else:
            side = layers[0]
            shown = f'"{side}.Cu" "{side}.Mask"'
        self.pads.append(
            {
                'start': f'(pad {quote(name.strip())} {mount} {kind}'
                f' (at {self.pair((x, y))} {plain(turn)}) (size {size})',
                'layers': shown,
                'end': ' '.join(parts),
                'corners': corners,
                # A pad with a hole gets no paste, nor one whose paste is drawn separately.
                'paste': None if hole or paste <= NO_PASTE else side,
            }
        )

    def write_hole(self, radius, length, ends, across, along, is_wide):
        """A slot is longer than wide, in the direction of its end points."""
        width = 2 * radius
        if length <= width:
            return f'(drill {plain(width * UNIT)})'
        if len(ends) == 2:
            dx, dy = ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]
            if dx or dy:
                is_wide = abs(dx * across - dy * along) >= abs(dx * along + dy * across)
        sizes = (length, width) if is_wide else (width, length)
        return f'(drill oval {" ".join(plain(size * UNIT) for size in sizes)})'

    def finish_pads(self):
        for pad in self.pads:
            side = pad['paste']
            is_drawn = any(is_inside(middle, pad['corners']) for middle in self.paste)
            layers = pad['layers'] + (f' "{side}.Paste"' if side and not is_drawn else '')
            yield f'{pad["start"]} (layers {layers}) {pad["end"]}'.rstrip() + ')'

    def line(self, start, end, layer, width):
        self.items.append(
            f'(fp_line (start {self.pair(start)}) (end {self.pair(end)}) (layer "{layer}") (width {plain(width)}))'
        )

    def draw(self, pieces, layer, width):
        for piece in pieces:
            if isinstance(piece, Arc):
                start, middle, end = map(self.pair, piece)
                self.items.append(
                    f'(fp_arc (start {start}) (mid {middle}) (end {end}) (layer "{layer}") (width {plain(width)}))'
                )
                continue
            for start, end in zip(piece, piece[1:], strict=False):
                if start != end:
                    self.line(start, end, layer, width)

    def add_track(self, shape):
        _kind, width, layer, _net, points = fields_of(shape, 5)[:5]
        if layer in LAYERS:
            self.draw([read_points(points)], LAYERS[layer], number(width) * UNIT)

    def add_arc(self, shape):
        _kind, width, layer, _net, path = fields_of(shape, 5)[:5]
        if layer in LAYERS:
            for run in read_path(path):
                self.draw(run, LAYERS[layer], number(width) * UNIT)

    def add_circle(self, shape):
        _kind, x, y, radius, width, layer = fields_of(shape, 6)[:6]
        x, y, radius, width = map(number, (x, y, radius, width))
        if layer in LAYERS and radius > 0:
            # A line as wide as this leaves no hole in the middle.
            is_full = width >= 2 * radius
            radius, width = (radius + width / 2, 0) if is_full else (radius, width)
            self.items.append(
                f'(fp_circle (center {self.pair((x, y))}) (end {self.pair((x + radius, y))}) (layer "{LAYERS[layer]}")'
                f' (width {plain(width * UNIT)}) (fill {"solid" if is_full else "none"}))'
            )

    def add_rectangle(self, shape):
        _kind, x, y, width, height, layer, _id, _turn, line, fill = fields_of(shape, 10)[:10]
        x, y, width, height = map(number, (x, y, width, height))
        if layer in LAYERS:
            inside = 'none' if fill in ('', 'none') else 'solid'
            self.items.append(
                f'(fp_rect (start {self.pair((x, y))}) (end {self.pair((x + width, y + height))})'
                f' (layer "{LAYERS[layer]}") (width {plain(number(line) * UNIT)}) (fill {inside}))'
            )

    def add_region(self, shape):
        _kind, layer, _net, path, use = fields_of(shape, 5)[:5]
        if use == 'npth':
            # A hole in the board that is not round.
            for run in read_path(path):
                self.draw(merge_lines(run), 'Edge.Cuts', FAB_LINE)
            return
        if use != 'solid' or layer not in LAYERS:
            return
        for run in read_path(path):
            points = flatten(run)
            if layer == BODY:
                self.reach(points)
                self.draw(merge_lines(run), LAYERS[layer], FAB_LINE)
                continue
            if len(points) < 3:
                continue
            if layer in ('5', '6'):
                self.paste.append(inner_point(points[:-1], points[0]))
            corners = ' '.join(f'(xy {self.pair(point)})' for point in points)
            self.items.append(f'(fp_poly (pts {corners}) (layer "{LAYERS[layer]}") (width 0) (fill solid))')

    def add_hole(self, shape):
        _kind, x, y, radius = fields_of(shape, 4)[:4]
        self.round_hole(number(x), number(y), 2 * number(radius), 0)

    def add_via(self, shape):
        _kind, x, y, width, _net, radius = fields_of(shape, 6)[:6]
        self.round_hole(number(x), number(y), 2 * number(radius), number(width))

    def round_hole(self, x, y, hole, width):
        if hole <= 0:
            return
        mount = 'thru_hole' if width > hole else 'np_thru_hole'
        size = plain(max(width, hole) * UNIT)
        self.items.append(
            f'(pad "" {mount} circle (at {self.pair((x, y))}) (size {size} {size}) (drill {plain(hole * UNIT)})'
            ' (layers "*.Cu" "*.Mask"))'
        )

    def add_text(self, shape):
        fields = fields_of(shape, 13)
        width, layer, path, display = (fields[index] for index in (4, 7, 11, 12))
        # The letters come as lines, so they look the same without EasyEDA's font.
        if LAYERS.get(layer, '').endswith('.SilkS') and display != 'none':
            for run in read_path(path):
                self.draw(run, LAYERS[layer], number(width) * UNIT)

    def courtyard(self):
        left, top = (math.floor((value - COURTYARD_GAP) * 100) / 100 for value in self.low)
        right, bottom = (math.ceil((value + COURTYARD_GAP) * 100) / 100 for value in self.high)
        return (
            f'(fp_rect (start {plain(left)} {plain(top)}) (end {plain(right)} {plain(bottom)})'
            f' (layer "F.CrtYd") (width {COURTYARD_LINE}) (fill none))'
        )


def is_inside(point, corners):
    """Tell whether a point is inside a polygon, or for the four far points of a pad, inside the box around them."""
    if len(corners) == 4:
        return all(min(c[axis] for c in corners) <= point[axis] <= max(c[axis] for c in corners) for axis in (0, 1))
    inside = False
    for (ax, ay), (bx, by) in zip(corners, [*corners[1:], corners[0]], strict=True):
        if (ay > point[1]) != (by > point[1]) and point[0] < (bx - ax) * (point[1] - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def inner_point(corners, wanted):
    """Return the wanted point if it is inside the polygon, or another one that is."""
    middles = [
        ((a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3)
        for a, b, c in zip(corners, corners[1:], corners[2:], strict=False)
    ]
    return next((point for point in (wanted, *middles) if is_inside(point, corners)), wanted)


# --- 3D models ---


def find_model(package):
    """Return where the 3D model goes: {'id', 'center', 'bottom', 'turn'} in millimeters and degrees, or None."""
    origin = number(package['head'].get('x')), number(package['head'].get('y'))
    for shape in package['shape']:
        if not shape.startswith('SVGNODE~'):
            continue
        try:
            node = json.loads(shape.partition('~')[2])
            attributes = node['attrs']
            model_id = attributes['uuid']
            outline = [child['attrs']['points'] for child in node.get('childNodes') or [] if 'points' in child['attrs']]
        except (ValueError, KeyError, TypeError):
            continue
        if not isinstance(model_id, str) or not re.fullmatch(r'[0-9a-fA-F]{32}', model_id):
            continue
        # The outline is that of the model as seen from above, so both have the same middle.
        points = [point for text in outline for point in read_points(str(text))]
        points = points or read_points(str(attributes.get('c_origin') or ''))[:1] or [origin]
        x, y = ((min(values) + max(values)) / 2 for values in zip(*points, strict=True))
        turn = [number(value) for value in str(attributes.get('c_rotation') or '').split(',')]
        return {
            'id': model_id,
            'center': ((x - origin[0]) * UNIT, (origin[1] - y) * UNIT),
            'bottom': number(attributes.get('z')) * UNIT,
            'turn': turn if len(turn) == 3 else [0.0] * 3,
        }
    return None


def place_model(where, low, high):
    """Return the placement in KiCad of a model whose corners are low and high.

    EasyEDA gives the middle of the turned model and how high its lowest point is.
    """
    # KiCad turns models clockwise, around X first, then Y, then Z.
    rotate = [-angle % 360 + 0.0 for angle in where['turn']]
    corners = [
        turn_point((x, y, z), where['turn'])
        for x in (low[0], high[0])
        for y in (low[1], high[1])
        for z in (low[2], high[2])
    ]
    xs, ys, zs = zip(*corners, strict=True)
    offset = [
        where['center'][0] - (min(xs) + max(xs)) / 2,
        where['center'][1] - (min(ys) + max(ys)) / 2,
        where['bottom'] - min(zs),
    ]
    return {'offset': offset, 'scale': [1.0] * 3, 'rotate': rotate}


def turn_point(point, angles):
    x, y, z = point
    a, b, c = map(math.radians, angles)
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
    x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
    return x, y, z
