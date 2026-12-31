"""The pin plan of a project."""

from flask import Blueprint, request

from ..database import get_db
from ..forms import whole_number
from ..pins import PinError, list_chips, save_pins, show_chip
from ..projects import touch
from .common import ApiError, as_text, body, read_form, text_field
from .projects import require_line, require_project

bp = Blueprint('pins', __name__, url_prefix='/api/projects/<int:project_id>/pins')

MAX_ROWS = 2_000


def read_piece(text, line):
    piece = whole_number(text) if text else 1
    if piece is None or not 1 <= piece <= line['quantity']:
        raise ApiError(f'The project has {line["quantity"]:,} of this part.')
    return piece


@bp.get('')
def show_chips(project_id):
    """Return the chips of a project, with how much of each is planned."""
    project = require_project(project_id)
    return {'name': project['name'], 'chips': list_chips(project_id)}


@bp.get('/<int:line_id>')
def show_pins(project_id, line_id):
    require_project(project_id)
    line = require_line(project_id, line_id)
    return show_chip(line, read_piece(request.args.get('piece', ''), line))


@bp.put('/<int:line_id>')
def change_pins(project_id, line_id):
    return set_pins(project_id, line_id, body())


def set_pins(project_id, line_id, form):
    """Set what some pins do. A pin without functions is free again."""
    require_project(project_id)
    found = form.get('pins')
    if not isinstance(found, list) or not 1 <= len(found) <= MAX_ROWS:
        raise ApiError('Choose at least one pin.')
    rows = []
    for row in map(read_form, found):
        pin, functions = text_field(row, 'pin'), row.get('functions')
        if not pin or not isinstance(functions, list):
            raise ApiError('Each pin needs its number and a list of functions.')
        rows.append((pin, [as_text(function) for function in functions]))
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        line = require_line(project_id, line_id)
        piece = read_piece(text_field(form, 'piece'), line)
        save_pins(db, line, piece, rows)
    except PinError as error:
        db.rollback()
        raise ApiError(str(error)) from None
    except ApiError:
        db.rollback()
        raise
    touch(db, project_id)
    db.commit()
    return {'message': 'The pin plan was saved.', **show_chip(line, piece)}
