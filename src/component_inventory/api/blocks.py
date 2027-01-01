"""The block diagram of a project."""

from flask import Blueprint

from ..blocks import (
    KINDS,
    LINK_KINDS,
    MAX_BLOCKS,
    MAX_LINKS,
    MAX_X,
    MAX_Y,
    count_free,
    find_block,
    find_spot,
    list_blocks,
    list_links,
    list_power,
    list_supplies,
    place,
    set_quantity,
)
from ..database import get_db
from ..forms import whole_number
from ..power_sources import sync_rails
from ..projects import MAX_QUANTITY, touch
from .common import ApiError, body, read_form, text_field
from .projects import read_quantity, require_line, require_project

bp = Blueprint('blocks', __name__, url_prefix='/api/projects/<int:project_id>/blocks')

MAX_NAME = 60
NO_BLOCK = 'That block is no longer in the diagram.'


def require_block(project_id, block_id):
    require_project(project_id)
    row = find_block(project_id, block_id)
    if row is None:
        raise ApiError(NO_BLOCK, status=404)
    return row


def read_details(form):
    """Return the columns of a block that the form has."""
    values = {}
    if 'name' in form:
        values['name'] = text_field(form, 'name')
        if not values['name']:
            raise ApiError('Enter a name for the block.')
        if len(values['name']) > MAX_NAME:
            raise ApiError(f'The name of a block can have at most {MAX_NAME} characters.')
    if 'kind' in form:
        values['kind'] = text_field(form, 'kind')
        if values['kind'] not in KINDS:
            raise ApiError('Choose what the block is.')
    for name, highest in (('x', MAX_X), ('y', MAX_Y)):
        if name in form:
            values[name] = whole_number(form[name])
            if values[name] is None or not 0 <= values[name] <= highest:
                raise ApiError('The block is outside of the drawing.')
    return values


@bp.get('')
def show_blocks(project_id):
    require_project(project_id)
    return {
        'blocks': list_blocks(project_id),
        'links': list_links(project_id),
        'power': list_power(project_id),
        'supplies': list_supplies(project_id),
    }


@bp.patch('/supplies/<int:rail_id>')
def move_supply(project_id, rail_id):
    """Move a supply that no part makes. Everything else about it is changed in the power budget."""
    require_project(project_id)
    if all(row['rail_id'] != rail_id for row in list_supplies(project_id)):
        raise ApiError('That supply is no longer in the diagram.', status=404)
    form = body()
    values = read_details({key: form.get(key) for key in ('x', 'y')})
    db = get_db()
    db.execute('UPDATE project_rails SET diagram_x = ?, diagram_y = ? WHERE id = ?', (*values.values(), rail_id))
    touch(db, project_id)
    db.commit()
    return {'message': 'The supply was moved.'}


@bp.post('')
def create_blocks(project_id):
    return add_blocks(project_id, body()), 201


def add_blocks(project_id, form):
    """Add blocks. All of them, or none if one is wrong. Undo also sends the parts that a deleted block had."""
    require_project(project_id)
    rows = form.get('blocks')
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    if not rows:
        raise ApiError('Add at least one block.')
    db = get_db()
    if len(rows) + len(list_blocks(project_id)) > MAX_BLOCKS:
        raise ApiError(f'A diagram can have at most {MAX_BLOCKS} blocks.')
    found = [(read_details({'name': '', 'kind': 'other', **read_form(row)}), row) for row in rows]
    shown = [*list_blocks(project_id), *(row for row in list_supplies(project_id) if row['x'] is not None)]
    taken = [(block['x'], block['y']) for block in shown]
    for values, _row in found:
        if 'x' not in values or 'y' not in values:
            values['x'], values['y'] = find_spot(taken)
        taken.append((values['x'], values['y']))
    db.execute('BEGIN IMMEDIATE')
    ids = []
    for values, row in found:
        parts, links = row.get('parts'), row.get('links')
        block_id = db.execute(
            'INSERT INTO project_blocks (project_id, name, kind, x, y) VALUES (?, ?, ?, ?, ?)',
            (project_id, *(values[key] for key in ('name', 'kind', 'x', 'y'))),
        ).lastrowid
        ids.append(block_id)
        lines = {row['id'] for row in db.execute('SELECT id FROM project_parts WHERE project_id = ?', (project_id,))}
        for part in map(read_form, parts if isinstance(parts, list) else []):
            line_id, quantity = whole_number(part.get('line_id')), whole_number(part.get('quantity'))
            if line_id not in lines or quantity is None:
                continue
            quantity = min(quantity, count_free(db, line_id))
            if quantity > 0:
                place(db, block_id, line_id, quantity)
        for link in map(read_form, links if isinstance(links, list) else []):
            # One end is the block that was deleted, whose number is a new one now.
            ends = [whole_number(link.get(key)) for key in ('from_block', 'to_block')]
            ends = [block_id if end == whole_number(str(row.get('id'))) else end for end in ends]
            if all(end is not None and find_block(project_id, end) for end in ends) and ends[0] != ends[1]:
                insert_link(db, *ends, read_link(link))
    touch(db, project_id)
    db.commit()
    names = [values['name'] for values, _row in found]
    return {'message': f'{names[0]} was added.' if len(ids) == 1 else f'Added {len(ids)} blocks.', 'ids': ids}


@bp.patch('/<int:block_id>')
def change_block(project_id, block_id):
    return edit_block(project_id, block_id, body())


def edit_block(project_id, block_id, form):
    block = require_block(project_id, block_id)
    values = read_details(form)
    if not values:
        raise ApiError('Choose what to change.')
    db = get_db()
    db.execute(
        f'UPDATE project_blocks SET {", ".join(f"{column} = ?" for column in values)} WHERE id = ?',
        (*values.values(), block_id),
    )
    touch(db, project_id)
    db.commit()
    return {'message': f'{values.get("name", block["name"])} was changed.'}


@bp.delete('/<int:block_id>')
def delete_block(project_id, block_id):
    return remove_block(project_id, block_id)


def remove_block(project_id, block_id):
    """Delete a block. Its parts stay in the project. The block is sent along, so that Undo can add it again."""
    block = require_block(project_id, block_id)
    restore = next(row for row in list_blocks(project_id) if row['id'] == block_id)
    restore['links'] = [link for link in list_links(project_id) if block_id in (link['from_block'], link['to_block'])]
    db = get_db()
    db.execute('DELETE FROM project_blocks WHERE id = ?', (block_id,))
    touch(db, project_id)
    db.commit()
    return {'message': f'{block["name"]} was deleted. Its parts are still in the project.', 'restore': restore}


@bp.post('/<int:block_id>/lines')
def move_line(project_id, block_id):
    """Put a line of the project in a block: the pieces of another block, or those that are in none."""
    return move_pieces(project_id, block_id, body())


def move_pieces(project_id, block_id, form):
    block = require_block(project_id, block_id)
    line_id = whole_number(form.get('line_id'))
    line = require_line(project_id, line_id)
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    if text_field(form, 'from_block'):
        source = whole_number(form['from_block'])
        row = find_part(source, line_id)
        if source != block_id:
            set_quantity(db, source, line_id, 0)
            place(db, block_id, line_id, row['quantity'])
    else:
        free = count_free(db, line_id)
        if free <= 0:
            db.rollback()
            raise ApiError('All pieces of that part are in a block already.', status=409)
        place(db, block_id, line_id, free)
    touch(db, project_id)
    db.commit()
    return {'message': f'{line["component_id"] or line["part_number"]} is in {block["name"]} now.'}


def find_part(block_id, line_id):
    row = (
        get_db().execute('SELECT * FROM block_parts WHERE block_id = ? AND line_id = ?', (block_id, line_id)).fetchone()
    )
    if row is None:
        raise ApiError('That part is no longer in the block.', status=404)
    return row


@bp.patch('/<int:block_id>/lines/<int:line_id>')
def change_quantity(project_id, block_id, line_id):
    """Change how many of a part a block has, and with it how many the project needs. Pieces that are in no block yet
    are used before the project needs more."""
    require_block(project_id, block_id)
    line = require_line(project_id, line_id)
    quantity = read_quantity(body().get('quantity'))
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    more = quantity - find_part(block_id, line_id)['quantity']
    change = max(more - count_free(db, line_id), 0) if more > 0 else more
    if line['quantity'] + change > MAX_QUANTITY:
        db.rollback()
        raise ApiError(f'A project can have at most {MAX_QUANTITY:,} of a part.')
    db.execute('UPDATE project_parts SET quantity = quantity + ? WHERE id = ?', (change, line_id))
    set_quantity(db, block_id, line_id, quantity)
    sync_rails(db, project_id)
    touch(db, project_id)
    db.commit()
    return {'message': 'The block was changed.'}


@bp.delete('/<int:block_id>/lines/<int:line_id>')
def take_out(project_id, block_id, line_id):
    return take_part_out(project_id, block_id, line_id)


def take_part_out(project_id, block_id, line_id):
    """Take a part out of a block. It stays in the project."""
    block = require_block(project_id, block_id)
    line = require_line(project_id, line_id)
    find_part(block_id, line_id)
    db = get_db()
    set_quantity(db, block_id, line_id, 0)
    touch(db, project_id)
    db.commit()
    return {'message': f'{line["component_id"] or line["part_number"]} is no longer in {block["name"]}.'}


def read_link(form):
    kind, label = text_field(form, 'kind') or 'other', text_field(form, 'label')
    if kind not in LINK_KINDS:
        raise ApiError('Choose what the line is.')
    if len(label) > MAX_NAME:
        raise ApiError(f'The name of a line can have at most {MAX_NAME} characters.')
    return {'kind': kind, 'label': label}


def insert_link(db, from_block, to_block, values):
    return db.execute(
        'INSERT INTO block_links (from_block, to_block, kind, label) VALUES (?, ?, ?, ?)',
        (from_block, to_block, values['kind'], values['label']),
    ).lastrowid


@bp.post('/links')
def create_link(project_id):
    return add_link(project_id, body()), 201


def add_link(project_id, form):
    ends = [require_block(project_id, whole_number(form.get(key))) for key in ('from_block', 'to_block')]
    if ends[0]['id'] == ends[1]['id']:
        raise ApiError('A line needs two different blocks.')
    values = read_link(form)
    if len(list_links(project_id)) >= MAX_LINKS:
        raise ApiError(f'A diagram can have at most {MAX_LINKS} lines.')
    db = get_db()
    link_id = insert_link(db, ends[0]['id'], ends[1]['id'], values)
    touch(db, project_id)
    db.commit()
    return {'message': f'{ends[0]["name"]} and {ends[1]["name"]} are linked.', 'id': link_id}


def require_link(project_id, link_id):
    require_project(project_id)
    link = next((row for row in list_links(project_id) if row['id'] == link_id), None)
    if link is None:
        raise ApiError('That line is no longer in the diagram.', status=404)
    return link


@bp.patch('/links/<int:link_id>')
def change_link(project_id, link_id):
    return edit_link(project_id, link_id, body())


def edit_link(project_id, link_id, form):
    values = read_link({**require_link(project_id, link_id), **form})
    db = get_db()
    db.execute('UPDATE block_links SET kind = ?, label = ? WHERE id = ?', (values['kind'], values['label'], link_id))
    touch(db, project_id)
    db.commit()
    return {'message': 'The line was changed.'}


@bp.delete('/links/<int:link_id>')
def delete_link(project_id, link_id):
    return remove_link(project_id, link_id)


def remove_link(project_id, link_id):
    link = require_link(project_id, link_id)
    db = get_db()
    db.execute('DELETE FROM block_links WHERE id = ?', (link_id,))
    touch(db, project_id)
    db.commit()
    return {'message': 'The line was deleted.', 'restore': link}
