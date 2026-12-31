"""The parts of a project at their true size, to try them out on the outline of a board."""

import json
import math
import re

from .cad_sources import list_sources
from .database import get_db
from .kicad import KicadError
from .kicad_preview import measure_footprint
from .packages import find_package
from .projects import list_lines

SHAPES = ('rectangle', 'round')
MIN_BOARD = 5
MAX_BOARD = 1000
MAX_PIECES = 2000
MAX_PLACE = 2000
# The fields where parts from suppliers have their package.
PACKAGE_FIELDS = ('package / case', 'supplier device package', 'package', 'case', 'size / dimension', 'size')
# A line of the project, or a line of a project that it uses: 12 or 12-34.
LINE = re.compile(r'\d{1,12}(?:-\d{1,12})?')
# The same with the number of the piece.
PIECE = re.compile(rf'({LINE.pattern})\.\d{{1,6}}')


class TrayError(ValueError):
    """A layout that cannot be saved, with a message meant for the user."""


def list_tray_parts(project_id):
    """Return the parts for one unit, those of projects among them included. key stays the same between visits."""
    found = {}
    for line in list_lines(project_id, 1):
        for part in line['parts'] if line['module'] else [line]:
            key = f'{line["id"]}-{part["id"]}' if line['module'] else str(line['id'])
            if key in found:
                # A project inside a project can come in twice.
                found[key]['quantity'] += part['needed']
                continue
            found[key] = {
                'key': key,
                'component': part['component'],
                'part_number': part['part_number'],
                'description': part['description'],
                'note': part['note'],
                'quantity': part['needed'],
                'module': line['module'] and line['module']['name'],
            }
    parts = list(found.values())
    footprints = measure_footprints({part['component']['id'] for part in parts if part['component']})
    for part in parts:
        component = part['component']
        part['footprint'] = footprints.get(component['id']) if component else None
        part['package'] = find_part_package(part)
    return parts


def find_part_package(part):
    component = part['component'] or {}
    fields = {row['name'].casefold(): row['value'] for row in component.get('custom_fields', [])}
    size = component.get('size_code') or ''
    named = [fields[name] for name in PACKAGE_FIELDS if name in fields]
    return find_package(component.get('component_type'), size, *named, part['description'], part['part_number'])


def measure_footprints(component_ids):
    """Return {component_id: box} of the footprints in use, as in measure_footprint."""
    db = get_db()
    boxes = {}
    for component_id, sources in list_sources(component_ids).items():
        source = next((source for source in sources if source['is_used'] and 'footprint' in source['files']), None)
        if not source:
            continue
        row = db.execute(
            "SELECT content FROM component_cad WHERE component_id = ? AND source = ? AND kind = 'footprint'",
            (component_id, source['name']),
        ).fetchone()
        try:
            boxes[component_id] = measure_footprint(row['content'])
        except KicadError:
            # The part is then as large as its package says.
            continue
    return boxes


def load_layout(project_id):
    row = get_db().execute('SELECT layout FROM project_trays WHERE project_id = ?', (project_id,)).fetchone()
    return json.loads(row['layout']) if row else {'board': None, 'pieces': {}, 'sizes': {}}


def save_layout(db, project_id, form):
    """Save the board, where each piece is on it, and the sizes that the user typed."""
    layout = read_layout(form)
    lines = {str(row['id']) for row in db.execute('SELECT id FROM project_parts WHERE project_id = ?', (project_id,))}
    for name in ('pieces', 'sizes'):
        # Parts that have left the project in the meantime.
        layout[name] = {key: value for key, value in layout[name].items() if re.split(r'[-.]', key)[0] in lines}
    db.execute(
        'INSERT OR REPLACE INTO project_trays (project_id, layout) VALUES (?, ?)', (project_id, json.dumps(layout))
    )


def copy_layout(layout, lines):
    """Return the layout for a copy of the project, whose lines have other IDs: {old: new}."""

    def rename(values):
        renamed = {}
        for key, value in values.items():
            line, rest = re.fullmatch(r'(\d+)(.*)', key).groups()
            if int(line) in lines:
                renamed[f'{lines[int(line)]}{rest}'] = value
        return renamed

    return {**layout, 'pieces': rename(layout['pieces']), 'sizes': rename(layout['sizes'])}


def read_layout(form):
    board = form.get('board')
    if board is not None:
        shape = board.get('shape') if isinstance(board, dict) else None
        size = read_numbers([board.get('width'), board.get('height')], 2, MIN_BOARD, MAX_BOARD) if shape else None
        if shape not in SHAPES or size is None:
            raise TrayError(f'The board must be between {MIN_BOARD} and {MAX_BOARD:,} mm on each side.')
        board = {'shape': shape, 'width': size[0], 'height': size[1] if shape == 'rectangle' else size[0]}
    pieces = read_rows(form.get('pieces'), PIECE, 3, -MAX_PLACE, MAX_PLACE, 'The places of the parts are not valid.')
    sizes = read_rows(form.get('sizes'), LINE, 3, 0.1, 500, 'The size of a part must be between 0.1 and 500 mm.')
    return {'board': board, 'pieces': pieces, 'sizes': sizes}


def read_rows(rows, pattern, count, low, high, problem):
    if rows is None:
        return {}
    if not isinstance(rows, dict) or len(rows) > MAX_PIECES:
        raise TrayError(problem)
    values = {key: read_numbers(row, count, low, high) for key, row in rows.items()}
    if None in values.values() or not all(pattern.fullmatch(key) for key in values):
        raise TrayError(problem)
    return values


def read_numbers(values, count, low, high):
    """Return the numbers rounded to a hundredth of a millimeter, or None if one is not valid."""
    if not isinstance(values, list) or len(values) != count:
        return None
    # Python counts True as a number.
    if not all(type(value) in (int, float) and math.isfinite(value) and low <= value <= high for value in values):
        return None
    return [round(float(value), 2) for value in values]


# The page shows at most this many pieces, fewer of each part when there are more.
MOST_PIECES = 400


def list_pieces(parts, most=MOST_PIECES):
    """Return the pieces of {key: quantity} that the page shows, as listPieces in lib/tray.ts does."""
    limit = most
    while limit > 1 and sum(min(quantity, limit) for quantity in parts.values()) > most:
        limit = math.floor(limit * 0.8)
    return {key: [f'{key}.{number}' for number in range(min(quantity, limit))] for key, quantity in parts.items()}


# What the page assumes for a part of unknown size, and for the height of one with only a footprint.
UNKNOWN_SIZE = (10.0, 10.0, 3.0)
USUAL_HEIGHT = 1.5


def size_of(part, typed):
    """Return the room a part takes, in millimeters, and where that comes from, as the page of the tray does.

    The page also measures the 3D model of a part without a footprint, which only a browser can do.
    """
    footprint, package = part['footprint'], part['package']
    if footprint:
        height = typed[2] if typed else package['height'] if package else USUAL_HEIGHT
        return [footprint['width'], footprint['height'], height], 'footprint'
    if typed:
        return list(typed), 'typed'
    if package:
        return [package['width'], package['depth'], package['height']], 'package'
    return list(UNKNOWN_SIZE), 'unknown'


def corners(rect):
    x, y, width, depth, turn = rect
    angle = math.radians(turn)
    cosine, sine = math.cos(angle), math.sin(angle)
    points = []
    for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = a * width / 2, b * depth / 2
        points.append((x + dx * cosine - dy * sine, y + dx * sine + dy * cosine))
    return points


def overlaps(first, second, gap=0.0):
    """Tell whether two turned rectangles overlap, as lib/tray.ts does: they are apart if some direction along their
    sides has room between them."""
    reach = (math.hypot(first[2], first[3]) + math.hypot(second[2], second[3])) / 2 + gap
    if math.hypot(first[0] - second[0], first[1] - second[1]) >= reach:
        return False
    one, other = corners(first), corners(second)
    for turn in (first[4], first[4] + 90, second[4], second[4] + 90):
        cosine, sine = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        along_one = [x * cosine + y * sine for x, y in one]
        along_other = [x * cosine + y * sine for x, y in other]
        room = max(min(along_other) - max(along_one), min(along_one) - max(along_other))
        if room >= gap - 1e-6:
            return False
    return True


def is_inside(rect, board):
    width, height = board['width'], board['height']
    if board['shape'] == 'round':
        return all(math.hypot(x, y) <= width / 2 + 1e-6 for x, y in corners(rect))
    return all(abs(x) <= width / 2 + 1e-6 and abs(y) <= height / 2 + 1e-6 for x, y in corners(rect))


def judge_layout(sizes, places, board):
    """Return which pieces are placed, overlap or stick out over the edge, and how much of the board they cover.

    sizes is {piece: size}, places {piece: [x, y, turn]} of the pieces on the board.
    """
    placed = [piece for piece in sizes if piece in places]
    rects = {piece: (*places[piece][:2], *sizes[piece][:2], places[piece][2]) for piece in placed}
    overlapping, over_edge = set(), set()
    for index, piece in enumerate(placed):
        if board and not is_inside(rects[piece], board):
            over_edge.add(piece)
        for other in placed[index + 1 :]:
            # Not for less than what rounding can cause.
            if overlaps(rects[piece], rects[other], -0.02):
                overlapping.update((piece, other))
    area = (
        (math.pi * board['width'] ** 2 / 4 if board['shape'] == 'round' else board['width'] * board['height'])
        if board
        else 0
    )
    covered = sum(rect[2] * rect[3] for rect in rects.values())
    return {
        'placed': len(placed),
        'pieces': len(sizes),
        'overlapping': sorted(overlapping),
        'over_edge': sorted(over_edge),
        'covered_percent': round(covered / area * 100, 1) if area else None,
    }
