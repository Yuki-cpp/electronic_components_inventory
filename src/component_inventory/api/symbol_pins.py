"""Changing the pins of a part's symbol."""

from contextlib import contextmanager

from flask import Blueprint, request

from ..cad_sources import read_files, used_source
from ..database import get_db
from ..kicad import KicadError
from ..symbol_pins import FIELDS, PIN_TYPES, PinError, mark_checked, reset_symbol_pins, save_symbol_pins, show_symbol
from .common import ApiError, as_text, body, read_form, text_field
from .parts import require_part

bp = Blueprint('symbol_pins', __name__, url_prefix='/api/part/pins')

MAX_ROWS = 2_000


def find_symbol(component_id, source=''):
    """Return the name of the source that is asked for, or of the one in use, if it has a symbol."""
    source = source or used_source(component_id)
    if source is None or 'symbol' not in read_files(component_id, source):
        raise ApiError(f'{component_id} has no KiCad symbol yet, so its pins are not known.', status=404)
    return source


def show(component_id, source):
    try:
        return {'part_number': component_id, **show_symbol(component_id, source)}
    except KicadError as error:
        raise ApiError(f'The symbol cannot be used: {error}') from None


@contextmanager
def one_change():
    """Save all of it, or nothing if something is wrong."""
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
    except BaseException as error:
        db.rollback()
        if isinstance(error, PinError):
            raise ApiError(str(error)) from None
        if isinstance(error, KicadError):
            raise ApiError(f'The symbol cannot be used: {error}') from None
        raise
    db.commit()


@bp.get('')
def show_pins():
    component_id = require_part()['id']
    types = [{'key': key, 'label': label} for key, label in PIN_TYPES.items()]
    return {**show(component_id, find_symbol(component_id, request.args.get('source', ''))), 'types': types}


@bp.put('')
def change_pins():
    component_id = require_part()['id']
    source = find_symbol(component_id, request.args.get('source', ''))
    set_pins(component_id, source, body())
    return {'message': 'The pins were saved.', **show(component_id, source)}


def set_pins(component_id, source, form, agent=''):
    """Change what the form has of some pins, and return what an agent may not replace."""
    found = form.get('pins')
    if not isinstance(found, list) or not 1 <= len(found) <= MAX_ROWS:
        raise ApiError('Choose at least one pin.')
    rows = []
    for data in map(read_form, found):
        row = {'pin': text_field(data, 'pin')}
        row |= {key: text_field(data, key) for key in ('name', 'type') if key in data}
        if 'functions' in data:
            if not isinstance(data['functions'], list):
                raise ApiError('The functions of a pin must be a list.')
            row['functions'] = [as_text(function) for function in data['functions']]
        if not row['pin'] or not row.keys() & set(FIELDS):
            raise ApiError('Each pin needs its number, and a name, a type or a list of functions.')
        rows.append(row)
    with one_change() as db:
        return save_symbol_pins(db, component_id, source, rows, agent)


@bp.delete('')
def reset_pins():
    """Bring back what the file has, for one pin or for all."""
    component_id = require_part()['id']
    source = find_symbol(component_id, request.args.get('source', ''))
    pin = request.args.get('pin')
    with one_change() as db:
        reset_symbol_pins(db, component_id, source, None if pin is None else [pin])
    message = 'All pins are' if pin is None else f'Pin {pin} is'
    return {'message': f'{message} as in the file again.', **show(component_id, source)}


@bp.post('/checked')
def check_pins():
    component_id = require_part()['id']
    source = find_symbol(component_id, request.args.get('source', ''))
    with one_change() as db:
        mark_checked(db, component_id, source)
    return {'message': 'Marked as checked.', **show(component_id, source)}
