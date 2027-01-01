"""Turn KiCad symbols and footprints into simple drawings for the interface.

The files come from suppliers, so none of their text ends up in the page as code: a drawing only holds paths made here
from checked numbers, and texts, which the interface shows as text.
"""

import math
import re

from .kicad import KicadError, children, name_of, parse, unquote

# More than any real part has. It keeps a page from freezing.
MAX_SHAPES = 20_000
MAX_SIZE = 5 * 1024 * 1024
MAX_COORDINATE = 100_000
# KiCad draws symbol lines without a width of their own this wide, in millimeters.
SYMBOL_LINE = 0.1524
FOOTPRINT_LINE = 0.12
# Embedded files, such as 3D models, are not part of the drawing.
EMBEDDED_RE = re.compile(rb'\|[A-Za-z0-9+/=\s]*\|')

LAYER_STYLES = {
    'F.SilkS': 'silk',
    'F.Fab': 'fab',
    'F.CrtYd': 'courtyard',
    'F.Cu': 'pad',
    'Edge.Cuts': 'edge',
    'B.SilkS': 'back',
    'B.Fab': 'back',
    'B.CrtYd': 'back',
    'B.Cu': 'back',
}
HIDDEN_LAYERS = {'F.Mask', 'B.Mask', 'F.Paste', 'B.Paste', 'F.Adhes', 'B.Adhes'}
# What is drawn first is covered by what follows.
ORDER = ('back', 'pad', 'through', 'hole', 'other', 'courtyard', 'fab', 'edge', 'silk')
ESCAPES = {
    'slash': '/',
    'backslash': '\\',
    'space': ' ',
    'lt': '<',
    'gt': '>',
    'colon': ':',
    'dblquote': '"',
    'brace': '{',
    'bar': '|',
    'return': '\n',
    'tab': ' ',
}


def draw(kind, data):
    """Return {'views': [{'name', 'box', 'shapes', 'texts'}]}. A symbol has a view for each of its units."""
    data = EMBEDDED_RE.sub(b'', data)
    if len(data) > MAX_SIZE:
        raise KicadError('it is too large for a preview.')
    root = parse(data)
    try:
        views = draw_symbol(root) if kind == 'symbol' else [draw_footprint(root)]
    except (ValueError, IndexError, TypeError, AttributeError, OverflowError) as error:
        if isinstance(error, KicadError):
            raise
        raise KicadError('its contents are damaged.') from None
    return {'views': views}


# --- Reading values ---


def number(token):
    value = float(token)
    if not math.isfinite(value) or abs(value) > MAX_COORDINATE:
        raise KicadError('its contents are damaged.')
    return value


def numbers(node, tag):
    """Return the numbers in the child with this tag, or None if there is no such child."""
    found = children(node, tag)
    if not found:
        return None
    values = []
    for token in found[0][1:]:
        try:
            values.append(number(token))
        except KicadError:
            raise
        except (ValueError, TypeError):
            continue
    return values


def point(node, tag):
    values = numbers(node, tag)
    return (values[0], values[1]) if values and len(values) > 1 else None


def points(node):
    return [(number(item[1]), number(item[2])) for pts in children(node, 'pts') for item in children(pts, 'xy')]


def is_on(node, tag):
    """Tell whether a node has a flag, written as the word itself or as (word yes)."""
    if tag in node:
        return True
    return any(len(item) < 2 or item[1] in ('yes', 'true') for item in children(node, tag))


def is_hidden(node):
    return is_on(node, 'hide') or any(is_on(effects, 'hide') for effects in children(node, 'effects'))


def line_width(node, default):
    strokes = children(node, 'stroke')
    values = numbers(strokes[0] if strokes else node, 'width')
    return values[0] if values and values[0] else default


def fill_of(node):
    """Return 'none', 'outline' for the color of the outline, 'background' for another, or None if it does not say."""
    found = children(node, 'fill')
    if not found or len(found[0]) < 2:
        return None
    value = found[0][1]
    if isinstance(value, list):
        value = value[1] if value[0] == 'type' else 'color'
    return {'none': 'none', 'no': 'none', 'yes': 'outline', 'solid': 'outline', 'outline': 'outline'}.get(
        value, 'background'
    )


def read_markup(text):
    """Return [[text, has a bar over it]]. KiCad writes a bar as ~{RESET}."""
    text = re.sub(r'\{(\w+)\}', lambda match: ESCAPES.get(match[1], match[0]), text)
    text = re.sub(r'[\^_]\{([^{}]*)\}', r'\1', text)
    runs = []
    for index, run in enumerate(re.split(r'~\{([^{}]*)\}', text)):
        if run:
            runs.append([run, index % 2 == 1])
    return runs


# --- Drawing ---


def plain(value):
    return f'{round(value, 4) + 0:.10g}'


def pair(position):
    return f'{plain(position[0])} {plain(position[1])}'


class Drawing:
    """Collects shapes and texts. Y grows downwards, like on a screen."""

    def __init__(self):
        self.shapes = []
        self.texts = []
        self.low = [math.inf, math.inf]
        self.high = [-math.inf, -math.inf]

    def reach(self, positions, margin=0.0):
        for position in positions:
            for axis in (0, 1):
                self.low[axis] = min(self.low[axis], position[axis] - margin)
                self.high[axis] = max(self.high[axis], position[axis] + margin)

    def check_size(self):
        if len(self.shapes) + len(self.texts) >= MAX_SHAPES:
            raise KicadError('it has too many details for a preview.')

    def path(self, style, d, reached, width=0.0, fill='none'):
        """Add a path. Without a width it has no outline."""
        self.check_size()
        width = max(width, 0)
        if not width and fill in ('none', None):
            return
        self.reach(reached, width / 2)
        self.shapes.append({'style': style, 'd': d, 'width': round(width, 4), 'fill': fill or 'none'})

    def polygon(self, style, corners, width=0.0, fill='none', closed=True):
        if len(corners) > 1:
            d = 'M' + 'L'.join(pair(corner) for corner in corners) + ('Z' if closed else '')
            self.path(style, d, corners, width, fill)

    def circle(self, style, center, radius, width=0.0, fill='none'):
        (x, y), r = center, abs(radius)
        if r:
            ends = (x - r, y), (x + r, y)
            half = f'A{plain(r)} {plain(r)} 0 0 1 '
            d = f'M{pair(ends[0])}{half}{pair(ends[1])}{half}{pair(ends[0])}Z'
            self.path(style, d, [(x - r, y - r), (x + r, y + r)], width, fill)

    def arc(self, style, start, middle, end, width=0.0, fill='none'):
        """Draw an arc through three points."""
        turn = (middle[0] - start[0]) * (end[1] - start[1]) - (middle[1] - start[1]) * (end[0] - start[0])
        if abs(turn) < 1e-9:
            if start == end:
                center = ((start[0] + middle[0]) / 2, (start[1] + middle[1]) / 2)
                self.circle(style, center, math.dist(start, middle) / 2, width, fill)
            else:
                self.polygon(style, [start, middle, end], width, fill, closed=False)
            return
        center = circle_center(start, middle, end)
        radius = math.dist(center, start)
        first, last = (math.atan2(at[1] - center[1], at[0] - center[0]) for at in (start, end))
        sweep = (last - first) % math.tau if turn > 0 else -((first - last) % math.tau)
        steps = [first + sweep * step / 16 for step in range(17)]
        reached = [(center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle)) for angle in steps]
        size = plain(radius)
        flags = f'{int(abs(sweep) > math.pi)} {int(sweep > 0)}'
        self.path(style, f'M{pair(start)}A{size} {size} 0 {flags} {pair(end)}', reached, width, fill)

    def curve(self, style, corners, width=0.0, fill='none'):
        if len(corners) == 4:
            start, *others = corners
            self.path(style, f'M{pair(start)}C{" ".join(map(pair, others))}', corners, width, fill)

    def text(self, style, text, position, size, angle=0.0, anchor='middle', baseline='middle'):
        """Add a text. The angle turns it counterclockwise."""
        runs = read_markup(text)
        if not runs or not size:
            return
        self.check_size()
        # About as wide as the letters will be, so that they stay inside the picture.
        length = 0.9 * size * max(map(len, ''.join(run for run, _bar in runs).split('\n')))
        left = {'start': 0.0, 'middle': -length / 2, 'end': -length}[anchor]
        top = {'top': 0.0, 'middle': -size / 2, 'bottom': -size}[baseline] - size * 0.15
        corners = [(left, top), (left + length, top + size * 1.3)]
        self.reach(turn_around(corner, position, angle) for corner in corners)
        self.texts.append(
            {
                'style': style,
                'runs': runs,
                'x': round(position[0], 4),
                'y': round(position[1], 4),
                'size': round(size, 4),
                'angle': round(-angle, 2),
                'anchor': anchor,
                'baseline': baseline,
            }
        )

    def view(self, name=''):
        if not self.shapes and not self.texts:
            raise KicadError('it holds nothing that could be drawn.')
        width, height = (max(high - low, 0.1) for low, high in zip(self.low, self.high, strict=True))
        margin = 0.04 * max(width, height)
        box = [self.low[0] - margin, self.low[1] - margin, width + 2 * margin, height + 2 * margin]
        return {'name': name, 'box': [round(value, 4) for value in box], 'shapes': self.shapes, 'texts': self.texts}


def circle_center(a, b, c):
    ax, ay, bx, by = a[0] - c[0], a[1] - c[1], b[0] - c[0], b[1] - c[1]
    d = 2 * (ax * by - ay * bx)
    x = (by * (ax * ax + ay * ay) - ay * (bx * bx + by * by)) / d
    y = (ax * (bx * bx + by * by) - bx * (ax * ax + ay * ay)) / d
    return x + c[0], y + c[1]


def turn_around(position, origin, angle):
    """Turn a point counterclockwise as seen on the screen, then move it to the origin."""
    sine, cosine = math.sin(math.radians(angle)), math.cos(math.radians(angle))
    x, y = position
    return origin[0] + x * cosine + y * sine, origin[1] - x * sine + y * cosine


def alignment(node):
    """Return the anchor and baseline of a text."""
    words = [word for effects in children(node, 'effects') for item in children(effects, 'justify') for word in item]
    anchor = 'start' if 'left' in words else 'end' if 'right' in words else 'middle'
    return anchor, 'top' if 'top' in words else 'bottom' if 'bottom' in words else 'middle'


def text_size(node, default):
    for effects in children(node, 'effects'):
        for font in children(effects, 'font'):
            size = numbers(font, 'size')
            if size:
                return abs(size[0])
    return default


def upright(angle, anchor, baseline='middle'):
    """Keep a text readable: KiCad never shows one upside down."""
    angle %= 360
    if 90 < angle <= 270:
        flipped = {'start': 'end', 'end': 'start', 'middle': 'middle'}
        return angle - 180, flipped[anchor], {'top': 'bottom', 'bottom': 'top', 'middle': 'middle'}[baseline]
    return angle, anchor, baseline


# --- Symbols ---


def read_units(root):
    """Return a symbol, the parts of it that belong to every unit, {unit: its parts} and {unit: its name}."""
    symbols = children(root, 'symbol')
    if not symbols:
        raise KicadError('it holds no symbols.')
    symbol = symbols[0]
    units = {}
    names = {}
    for part in children(symbol, 'symbol'):
        match = re.search(r'_(\d+)_(\d+)$', name_of(part))
        # The second number is the look. The one after the normal look is an alternative.
        if match and int(match[2]) <= 1:
            unit = int(match[1])
            units.setdefault(unit, []).append(part)
            for item in children(part, 'unit_name'):
                names[unit] = name_of(item)
    # Small symbols, such as those of Component Search Engine, often have no units and hold their shapes themselves.
    return symbol, [symbol, *units.pop(0, [])], units, names


def read_pins(data):
    """Return the pins of a symbol, also those that it hides, in the order of their numbers.

    alternates has the functions that the symbol lists for a pin, and can_be also those in its name.
    places has where each is drawn: the view, its tip, where it meets the body, and to which side it points.
    """
    root = parse(EMBEDDED_RE.sub(b'', data))
    try:
        return find_pins(root)
    except (ValueError, IndexError, TypeError, AttributeError, OverflowError) as error:
        if isinstance(error, KicadError):
            raise
        raise KicadError('its contents are damaged.') from None


def find_pins(root):
    _symbol, shared, units, _names = read_units(root)
    pins = {}
    for view, unit in enumerate(sorted(units) or [0]):
        for part in [*shared, *units.get(unit, [])]:
            for item in children(part, 'pin'):
                number_of, name = (children(item, tag) for tag in ('number', 'name'))
                key = unquote(number_of[0][1]) if number_of else ''
                if not key:
                    continue
                name = plain_text(unquote(name[0][1])) if name else ''
                name = '' if name == '~' else name
                alternates = [plain_text(unquote(other[1])) for other in children(item, 'alternate')]
                functions = pin_functions(name, alternates)
                kind = item[1] if isinstance(item[1], str) else ''
                new = {'number': key, 'name': name, 'type': kind, 'can_be': functions, 'places': []}
                new['alternates'] = [text for text in dict.fromkeys(alternates) if text]
                pin = pins.setdefault(key, new)
                at = numbers(item, 'at')
                if at and len(at) > 1 and not is_hidden(item):
                    angle = round((at[2] if len(at) > 2 else 0) / 90) * 90 % 360
                    tip, length = (at[0], -at[1]), (numbers(item, 'length') or [2.54])[0]
                    end = turn_around((length, 0), tip, angle)
                    side = {0: 'left', 90: 'bottom', 180: 'right', 270: 'top'}[angle]
                    place = {'view': view, 'tip': rounded(tip), 'end': rounded(end), 'side': side}
                    pin['places'].append(place)
    return sorted(pins.values(), key=lambda pin: natural(pin['number']))


def rounded(position):
    return [round(value, 4) + 0 for value in position]


def natural(text):
    """Sort 2 before 10, and A2 before A10."""
    return [(0, int(run), '') if run.isdecimal() else (1, 0, run) for run in re.findall(r'[0-9]+|[^0-9]+', text)]


def plain_text(text):
    return ''.join(run for run, _bar in read_markup(text)).strip()


def pin_functions(name, alternates):
    """Return what a pin can be: the alternates in the symbol, and the pieces of a name such as PB6/SCL."""
    pieces = [piece.strip() for piece in re.split(r'[/,|]', name)]
    return [text for text in dict.fromkeys((*alternates, *pieces)) if text and text != name]


def draw_symbol(root):
    symbol, shared, units, names = read_units(root)
    views = []
    # A unit without any drawing of its own would be an empty picture.
    for unit in sorted(units) or [0]:
        drawing = Drawing()
        parts = [*shared, *units.get(unit, [])]
        for part in parts:
            draw_symbol_shapes(drawing, part)
        # Filled bodies lie under everything else.
        drawing.shapes.sort(key=lambda shape: shape['fill'] in ('none', 'outline'))
        for part in parts:
            for pin in children(part, 'pin'):
                draw_pin(drawing, pin, symbol)
        for item in children(symbol, 'property'):
            draw_property(drawing, item)
        views.append(drawing.view(names.get(unit) or f'Unit {unit_letters(unit)}' if len(units) > 1 else ''))
    return views


def unit_letters(unit):
    letters = ''
    while unit > 0:
        unit, rest = divmod(unit - 1, 26)
        letters = chr(ord('A') + rest) + letters
    return letters


def flip(position):
    """Symbols are drawn with Y growing upwards."""
    return position and (position[0], -position[1])


def draw_symbol_shapes(drawing, part):
    for item in part[2:]:
        if not isinstance(item, list) or not item:
            continue
        look = {'width': line_width(item, SYMBOL_LINE), 'fill': fill_of(item)}
        if item[0] == 'rectangle':
            start, end = flip(point(item, 'start')), flip(point(item, 'end'))
            if start and end:
                drawing.polygon('body', [start, (end[0], start[1]), end, (start[0], end[1])], **look)
        elif item[0] == 'polyline':
            drawing.polygon('body', [flip(at) for at in points(item)], closed=False, **look)
        elif item[0] == 'circle':
            center, radius = flip(point(item, 'center')), numbers(item, 'radius')
            if center and radius:
                drawing.circle('body', center, radius[0], **look)
        elif item[0] == 'arc':
            ends = [flip(point(item, tag)) for tag in ('start', 'mid', 'end')]
            if all(ends):
                drawing.arc('body', *ends, **look)
        elif item[0] == 'bezier':
            drawing.curve('body', [flip(at) for at in points(item)], **look)
        elif item[0] in ('text', 'text_box') and not is_hidden(item):
            at = numbers(item, 'at')
            if at and len(at) > 1:
                angle = at[2] if len(at) > 2 else 0
                position = (at[0], -at[1])
                anchor, baseline = alignment(item)
                if item[0] == 'text':
                    # These angles are in tenths of a degree, unlike all others.
                    angle /= 10
                else:
                    size = numbers(item, 'size') or [0, 0]
                    position = (at[0] + size[0] / 2, -at[1] + abs(size[1]) / 2)
                    anchor, baseline = 'middle', 'middle'
                    corners = [(at[0], -at[1]), (at[0] + size[0], -at[1] + abs(size[1]))]
                    (x1, y1), (x2, y2) = corners
                    drawing.polygon('body', [(x1, y1), (x2, y1), (x2, y2), (x1, y2)], **look)
                turned = upright(angle, anchor, baseline)
                drawing.text('body', name_of(item), position, text_size(item, 1.27), *turned)


def draw_property(drawing, item):
    at = numbers(item, 'at')
    if len(item) < 3 or isinstance(item[2], list) or not at or len(at) < 2 or is_hidden(item):
        return
    turned = upright(at[2] if len(at) > 2 else 0, *alignment(item))
    drawing.text('field', unquote(item[2]), (at[0], -at[1]), text_size(item, 1.27), *turned)


def draw_pin(drawing, pin, symbol):
    at = numbers(pin, 'at')
    if not at or len(at) < 2 or is_hidden(pin):
        return
    angle = round((at[2] if len(at) > 2 else 0) / 90) * 90 % 360
    length = (numbers(pin, 'length') or [2.54])[0]
    tip = (at[0], -at[1])

    def along(distance, aside=0.0):
        """Return a point this far from the tip towards the body, and this far to the side."""
        return turn_around((distance, aside), tip, angle)

    look = pin[2] if len(pin) > 2 and isinstance(pin[2], str) else 'line'
    is_inverted = look in ('inverted', 'inverted_clock')
    if length > 0:
        drawing.polygon('pin', [tip, along(length - (1.27 if is_inverted else 0))], SYMBOL_LINE, closed=False)
    if is_inverted:
        drawing.circle('pin', along(length - 0.635), 0.635, SYMBOL_LINE)
    if look in ('clock', 'inverted_clock', 'clock_low', 'edge_clock_high'):
        clock = [along(length, -0.635), along(length + 0.635 * 1.5), along(length, 0.635)]
        drawing.polygon('pin', clock, SYMBOL_LINE, closed=False)
    if look in ('input_low', 'clock_low', 'edge_clock_high'):
        low = [along(length - 1.27), along(length - 1.27, -1.27), along(length)]
        drawing.polygon('pin', low, SYMBOL_LINE, closed=False)
    if look == 'output_low':
        drawing.polygon('pin', [along(length - 1.27), along(length, -1.27)], SYMBOL_LINE, closed=False)
    if look == 'non_logic':
        for side in (1, -1):
            cross = [along(length - 0.635, -0.635 * side), along(length + 0.635, 0.635 * side)]
            drawing.polygon('pin', cross, SYMBOL_LINE, closed=False)

    # Texts run along the pin, from left to right or from bottom to top.
    text_angle = 90 if angle in (90, 270) else 0
    shows_names = not any(is_hidden(item) for item in children(symbol, 'pin_names'))
    shows_numbers = not any(is_hidden(item) for item in children(symbol, 'pin_numbers'))
    offsets = [numbers(item, 'offset') for item in children(symbol, 'pin_names')]
    offset = offsets[0][0] if offsets and offsets[0] else 0.508

    def beside(side):
        """Return the middle of the pin, a little above it (-1) or below it (1) as the text runs."""
        x, y = along(length / 2)
        gap = 0.25 * side
        return (x + gap, y) if text_angle else (x, y + gap)

    name, label = (children(pin, tag) for tag in ('name', 'number'))
    has_name = shows_names and name and unquote(name[0][1]) not in ('', '~')
    if has_name:
        size = text_size(name[0], 1.27)
        if offset > 0:
            anchor = 'start' if angle in (0, 90) else 'end'
            drawing.text('name', unquote(name[0][1]), along(length + offset), size, text_angle, anchor)
        else:
            drawing.text('name', unquote(name[0][1]), beside(-1), size, text_angle, 'middle', 'bottom')
    if shows_numbers and label:
        size = text_size(label[0], 1.27)
        below = has_name and offset <= 0
        place = beside(1 if below else -1)
        drawing.text('number', unquote(label[0][1]), place, size, text_angle, 'middle', 'top' if below else 'bottom')


# --- Footprints ---


def draw_footprint(root):
    drawing = Drawing()
    for item in root[2:]:
        if not isinstance(item, list) or not item:
            continue
        if item[0] == 'pad':
            draw_pad(drawing, item)
            continue
        layer = unquote(children(item, 'layer')[0][1]) if children(item, 'layer') else ''
        if not layer or layer in HIDDEN_LAYERS:
            continue
        style = LAYER_STYLES.get(layer, 'other')
        if item[0] == 'fp_text':
            draw_footprint_text(drawing, item, style)
        elif item[0].startswith('fp_') and item[0] != 'fp_text_box':
            draw_graphic(drawing, item, item[0][3:], style, line_width(item, FOOTPRINT_LINE), lambda at: at)
    drawing.shapes.sort(key=lambda shape: ORDER.index(shape['style']))
    return drawing.view()


def measure_footprint(data):
    """Return the room that a footprint takes: {'x', 'y', 'width', 'height'}, with Y growing downwards.

    That is its courtyard. Without one, it is around the pads and the body.
    """
    data = EMBEDDED_RE.sub(b'', data)
    if len(data) > MAX_SIZE:
        raise KicadError('it is too large for a preview.')
    courtyard, body = Drawing(), Drawing()
    try:
        for item in parse(data)[2:]:
            if not isinstance(item, list) or not item:
                continue
            layer = unquote(children(item, 'layer')[0][1]) if children(item, 'layer') else ''
            if item[0] == 'pad':
                draw_pad(body, item)
            elif item[0].startswith('fp_') and not item[0].startswith('fp_text') and layer in ('F.CrtYd', 'F.Fab'):
                drawing = courtyard if layer == 'F.CrtYd' else body
                draw_graphic(drawing, item, item[0][3:], 'fab', line_width(item, FOOTPRINT_LINE), lambda at: at)
    except (ValueError, IndexError, TypeError, AttributeError, OverflowError) as error:
        if isinstance(error, KicadError):
            raise
        raise KicadError('its contents are damaged.') from None
    drawing = courtyard if courtyard.shapes else body
    if not drawing.shapes:
        raise KicadError('it holds nothing that could be drawn.')
    (left, top), (right, bottom) = drawing.low, drawing.high
    box = {'x': left, 'y': top, 'width': right - left, 'height': bottom - top}
    return {key: round(value, 3) for key, value in box.items()}


def draw_graphic(drawing, item, kind, style, width, place):
    """Draw a line, rectangle, circle, arc, polygon or curve. place moves its points to where they belong."""
    fill = fill_of(item)
    if fill not in (None, 'none'):
        fill = 'outline'
    look = {'width': width, 'fill': fill}
    start, middle, end, center = (point(item, tag) for tag in ('start', 'mid', 'end', 'center'))
    if kind == 'line' and start and end:
        drawing.polygon(style, [place(start), place(end)], width, closed=False)
    elif kind == 'rect' and start and end:
        corners = [start, (end[0], start[1]), end, (start[0], end[1])]
        drawing.polygon(style, [place(corner) for corner in corners], **look)
    elif kind == 'circle' and center and end:
        drawing.circle(style, place(center), math.dist(center, end), **look)
    elif kind == 'arc' and start and end:
        if middle is None:
            # KiCad 5 gave the center, one end, and how far the arc goes clockwise.
            turn = (numbers(item, 'angle') or [0])[0]
            away = (end[0] - start[0], end[1] - start[1])
            start, middle, end = end, turn_around(away, start, -turn / 2), turn_around(away, start, -turn)
        drawing.arc(style, place(start), place(middle), place(end), width)
    elif kind == 'poly':
        # Before KiCad 6, polygons did not say that they are filled.
        drawing.polygon(style, [place(at) for at in points(item)], width, fill or 'outline')
    elif kind == 'curve':
        drawing.curve(style, [place(at) for at in points(item)], width)


def draw_footprint_text(drawing, item, style):
    """Draw a text, but not the names of the part and the footprint: they would cover the pads, or shrink them."""
    at = numbers(item, 'at')
    if len(item) < 3 or item[1] != 'user' or not at or len(at) < 2 or is_hidden(item):
        return
    text = unquote(item[2])
    if '${' in text or text in ('%R', '%V'):
        return
    turned = upright(at[2] if len(at) > 2 else 0, *alignment(item))
    drawing.text(style, text, (at[0], at[1]), text_size(item, 1), *turned)


def draw_pad(drawing, pad):
    at, size = numbers(pad, 'at'), numbers(pad, 'size')
    if len(pad) < 4 or not at or len(at) < 2 or not size:
        raise KicadError('its contents are damaged.')
    kind, shape = pad[2], pad[3]
    layers = {unquote(layer) for item in children(pad, 'layers') for layer in item[1:]}
    if not layers & {'F.Cu', 'B.Cu', '*.Cu', 'F&B.Cu'} and kind != 'np_thru_hole':
        # Only an opening for solder paste, for example.
        return
    is_through = kind in ('thru_hole', 'np_thru_hole')
    style = 'through' if is_through else 'back' if 'B.Cu' in layers and 'F.Cu' not in layers else 'pad'
    origin = (at[0], at[1])
    angle = at[2] if len(at) > 2 else 0
    drill = children(pad, 'drill')
    offset = (point(drill[0], 'offset') if drill else None) or (0, 0)
    width, height = abs(size[0]), abs(size[-1] if len(size) < 2 else size[1])

    def place(position):
        return turn_around(position, origin, angle)

    def place_shape(position):
        return place((position[0] + offset[0], position[1] + offset[1]))

    if shape == 'custom':
        anchors = [item[1] for options in children(pad, 'options') for item in children(options, 'anchor')]
        draw_outline(drawing, style, 'rect' if 'rect' in anchors else 'circle', width, height, pad, place_shape)
        for primitives in children(pad, 'primitives'):
            for item in primitives[1:]:
                if isinstance(item, list) and item and item[0].startswith('gr_'):
                    line = (numbers(item, 'width') or [line_width(item, 0)])[0]
                    draw_graphic(drawing, item, item[0][3:], style, line, place_shape)
    else:
        draw_outline(drawing, style, shape, width, height, pad, place_shape)

    if drill:
        holes = [number(token) for token in drill[0][1:] if isinstance(token, str) and token != 'oval']
        if holes:
            hole = (abs(holes[0]), abs(holes[-1]))
            draw_outline(drawing, 'hole', 'oval', *hole, pad, place)

    label = unquote(pad[1])
    if label and kind != 'np_thru_hole':
        # A narrow pad has its number turned, so that it can be larger.
        is_tall = height > width * 1.2 and len(label) > 1
        length, depth = (height, width) if is_tall else (width, height)
        text = min(depth * 0.7, length / (0.75 * len(label) + 0.3), 2.5)
        turned = upright(round(angle + (90 if is_tall else 0), 2), 'middle')
        drawing.text('number', label, place_shape((0, 0)), text, turned[0])


def draw_outline(drawing, style, shape, width, height, pad, place):
    """Draw a pad or hole of a basic shape around its own center."""
    if not width or not height:
        return
    if shape == 'circle':
        drawing.circle(style, place((0, 0)), width / 2, fill='outline')
        return
    x, y = width / 2, height / 2
    if shape == 'trapezoid':
        dx, dy = (value / 2 for value in (numbers(pad, 'rect_delta') or [0, 0])[:2])
        corners = [(-x - dy, y + dx), (x + dy, y - dx), (x - dy, -y + dx), (-x + dy, -y - dx)]
        drawing.polygon(style, [place(corner) for corner in corners], fill='outline')
        return
    shorter = min(width, height)
    radius = cut = 0.0
    cut_corners = ()
    if shape == 'oval':
        radius = shorter / 2
    elif shape == 'roundrect':
        ratio = numbers(pad, 'roundrect_rratio')
        radius = shorter * min(max(ratio[0] if ratio else 0.25, 0), 0.5)
        ratio = numbers(pad, 'chamfer_ratio')
        cut = shorter * min(max(ratio[0] if ratio else 0, 0), 0.5)
        cut_corners = [word for item in children(pad, 'chamfer') for word in item[1:]] if cut else ()
    # Clockwise from the top left: the corner, and the directions from it to where the path comes from and goes to.
    corners = (
        ('top_left', (-x, -y), (0, 1), (1, 0)),
        ('top_right', (x, -y), (-1, 0), (0, 1)),
        ('bottom_right', (x, y), (0, -1), (-1, 0)),
        ('bottom_left', (-x, y), (1, 0), (0, -1)),
    )
    steps = []
    for name, corner, back, ahead in corners:
        distance = cut if name in cut_corners else radius
        before, after = (place((corner[0] + way[0] * distance, corner[1] + way[1] * distance)) for way in (back, ahead))
        steps.append(pair(before))
        if distance:
            is_round = name not in cut_corners
            steps.append((f'A{plain(radius)} {plain(radius)} 0 0 1 ' if is_round else 'L') + pair(after))
    d = 'M' + steps[0] + ''.join(step if step[0] in 'AL' else f'L{step}' for step in steps[1:]) + 'Z'
    drawing.path(style, d, [place(corner) for _name, corner, _back, _ahead in corners], fill='outline')
