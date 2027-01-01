"""Splitting a line of a project, so that the pieces of a part can be on different rails, and joining lines again.

Each line has one rail for each input, and a regulator makes its rail once for each line. So pieces that differ there
need a line of their own. The app counts all lines of a part together wherever the stock matters.
"""

import json
import re

from .blocks import count_free, place, set_quantity
from .power_sources import find_made_rail, release_rail
from .project_copy import insert, rows_of
from .project_tray import list_tray_parts
from .projects import MAX_QUANTITY
from .stock_history import MAX_NOTE

# What a new line takes over from the one that it was split from. Its pins, connections and blocks go by piece.
COPIED = ('project_loads', 'project_inputs', 'project_rails_on', 'project_rails_off')
COPIED += ('skipped_companions', 'covered_companions')
# Tables with the number of a piece.
BY_PIECE = ('connection_parts', 'project_pins')
TRAY_KEY = re.compile(r'(\d+)((?:-\d+)?)(?:\.(\d+))?')


class SplitError(ValueError):
    """Pieces that cannot be split or joined, with a message meant for the user."""


def name_of(line):
    return line['component_id'] or line['part_number']


def split_line(db, project_id, line, pieces):
    """Move the last pieces of a line to a new one with the same settings, and return its ID."""
    if not 1 <= pieces < line['quantity']:
        raise SplitError(
            f'Choose between 1 and {line["quantity"] - 1:,} pieces.'
            if line['quantity'] > 1
            else f'The project has only one {name_of(line)} here.'
        )
    kept = line['quantity'] - pieces
    tray_pieces = count_tray_pieces(db, project_id)
    settings = {key: value for key, value in dict(line).items() if key != 'id'}
    new_id = insert(db, 'project_parts', {**settings, 'quantity': pieces})
    # Those in no block are the last ones, and before them those in the newest block.
    from_blocks = max(pieces - count_free(db, line['id']), 0)
    for row in db.execute(
        'SELECT block_id, quantity FROM block_parts WHERE line_id = ? ORDER BY block_id DESC', (line['id'],)
    ).fetchall():
        moved = min(from_blocks, row['quantity'])
        if moved:
            set_quantity(db, row['block_id'], line['id'], row['quantity'] - moved)
            place(db, row['block_id'], new_id, moved)
            from_blocks -= moved
    db.execute('UPDATE project_parts SET quantity = ? WHERE id = ?', (kept, line['id']))
    for table in COPIED:
        for row in rows_of(db, table, 'line_id', line['id']):
            insert(db, table, {**row, 'line_id': new_id})
    for table in BY_PIECE:
        db.execute(
            f'UPDATE {table} SET line_id = ?, piece = piece - ? WHERE line_id = ? AND piece > ?',
            (new_id, kept, line['id'], kept),
        )

    def move(rest, number):
        if number is None:
            return [(line['id'], None), (new_id, None)]
        # A project that is used as a part has several of some parts in each piece.
        first = tray_pieces.get(f'{line["id"]}{rest}', line['quantity']) // line['quantity'] * kept
        return [(line['id'], number) if number < first else (new_id, number - first)]

    change_tray(db, project_id, {line['id']: move})
    return new_id


def join_lines(db, project_id, line, other):
    """Put the pieces of the other line, which has the same part, back on a line. They get its rails and currents."""
    same = ('component_id', 'module_id')
    if line['id'] == other['id'] or any(line[key] != other[key] for key in same):
        raise SplitError('Only lines with the same part can be joined.')
    if (
        line['component_id'] is None
        and line['module_id'] is None
        and line['part_number'].casefold() != other['part_number'].casefold()
    ):
        raise SplitError('Only lines with the same part can be joined.')
    total = line['quantity'] + other['quantity']
    if total > MAX_QUANTITY:
        raise SplitError(f'A project can have at most {MAX_QUANTITY:,} of a part.')
    for rail in rows_of(db, 'project_rails', 'line_id', other['id']):
        # The remaining line makes its own, so what is on this one would lose its supply.
        if not release_rail(db, rail) and find_made_rail(line['id'], rail['output_key']):
            raise SplitError(
                f'{rail["name"]}, which these pieces make, still supplies something. Choose another rail there first.'
            )
        db.execute('UPDATE project_rails SET line_id = ? WHERE id = ?', (line['id'], rail['id']))
    tray_pieces = count_tray_pieces(db, project_id)
    numbers = number_pieces(db, line, other)
    for table in BY_PIECE:
        rows = [row for source in (line, other) for row in rows_of(db, table, 'line_id', source['id'])]
        db.execute(f'DELETE FROM {table} WHERE line_id IN (?, ?)', (line['id'], other['id']))
        for row in rows:
            # What is left of pieces that the project no longer has would end up with others.
            if (row['line_id'], row['piece']) in numbers:
                insert(db, table, {**row, 'line_id': line['id'], 'piece': numbers[row['line_id'], row['piece']]})
    for row in rows_of(db, 'block_parts', 'line_id', other['id']):
        place(db, row['block_id'], line['id'], row['quantity'])
    for table, column in (
        ('connection_parts', 'through_id'),
        ('connection_pullups', 'line_id'),
        ('connection_pullups', 'through_id'),
        ('covered_companions', 'covered_by'),
    ):
        db.execute(f'UPDATE {table} SET {column} = ? WHERE {column} = ?', (line['id'], other['id']))

    def move(rest, number):
        if number is None:
            return []
        return [(line['id'], number + tray_pieces.get(f'{line["id"]}{rest}', line['quantity']))]

    change_tray(db, project_id, {other['id']: move})
    notes = dict.fromkeys(text for text in (line['note'], other['note']) if text)
    db.execute('DELETE FROM project_parts WHERE id = ?', (other['id'],))
    db.execute(
        'UPDATE project_parts SET quantity = ?, note = ? WHERE id = ?',
        (total, ', '.join(notes)[:MAX_NOTE], line['id']),
    )


def number_pieces(db, line, other):
    """Return the numbers that the pieces of two lines get on one: {(line ID, piece): number}. They follow the blocks
    in the order these were made, since that is how the diagram tells which piece is where."""
    found = []
    for source in (line, other):
        blocks = []
        for row in sorted(rows_of(db, 'block_parts', 'line_id', source['id']), key=lambda row: row['block_id']):
            blocks += [row['block_id']] * row['quantity']
        # Those in no block come last.
        blocks += [float('inf')] * (source['quantity'] - len(blocks))
        found += [(block, source['id'], piece) for piece, block in enumerate(blocks, start=1)]
    found.sort(key=lambda row: row[0])
    return {(line_id, piece): number for number, (_block, line_id, piece) in enumerate(found, start=1)}


def count_tray_pieces(db, project_id):
    """Return how many pieces the 3D tray has of each part by its key, if a board was ever laid out."""
    if not rows_of(db, 'project_trays', 'project_id', project_id):
        return {}
    return {part['key']: part['quantity'] for part in list_tray_parts(project_id)}


def change_tray(db, project_id, moves):
    """Rename what the layout of the tray has for some lines. Each move takes the rest of a key and the number of the
    piece, or None for a size, and returns the lines and numbers that take its place."""
    for row in rows_of(db, 'project_trays', 'project_id', project_id):
        layout = json.loads(row['layout'])
        for name in ('pieces', 'sizes'):
            renamed = {}
            for key, value in layout[name].items():
                line, rest, number = TRAY_KEY.fullmatch(key).groups()
                move = moves.get(int(line))
                if move is None:
                    renamed[key] = value
                    continue
                for new_line, new_number in move(rest, None if number is None else int(number)):
                    renamed[f'{new_line}{rest}' + ('' if new_number is None else f'.{new_number}')] = value
            layout[name] = renamed
        db.execute('UPDATE project_trays SET layout = ? WHERE project_id = ?', (json.dumps(layout), project_id))
