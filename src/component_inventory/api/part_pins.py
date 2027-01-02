"""The pin table of a part, as its datasheet lists the pins."""

from flask import Blueprint

from ..cad_sources import read_files, used_source
from ..kicad import KicadError
from ..kicad_preview import read_pins
from ..part_data import DataError
from ..part_pins import describe_pins, mark_checked, put_into_symbol, save_user_pins
from ..symbol_pins import PIN_TYPES, PinError, edit_symbol, load_edits
from .common import ApiError, body
from .parts import require_part
from .symbol_pins import one_change

bp = Blueprint('part_pins', __name__, url_prefix='/api/part/pin-table')


def show(component_id):
    source = used_source(component_id)
    has_symbol = bool(source) and 'symbol' in read_files(component_id, source)
    types = [{'key': key, 'label': label} for key, label in PIN_TYPES.items()]
    return {'part_number': component_id, **describe_pins(component_id), 'has_symbol': has_symbol, 'types': types}


@bp.get('')
def show_table():
    return show(require_part()['id'])


@bp.put('')
def change_table():
    component_id = require_part()['id']
    pins = body().get('pins')
    try:
        with one_change() as db:
            save_user_pins(db, component_id, pins if isinstance(pins, list) else None)
    except DataError as error:
        raise ApiError(' '.join(error.messages)) from None
    return {'message': 'The pin table was saved.', **show(component_id)}


@bp.post('/checked')
def check_table():
    component_id = require_part()['id']
    with one_change() as db:
        mark_checked(db, component_id)
    return {'message': 'Marked as checked.', **show(component_id)}


@bp.post('/to-symbol')
def table_to_symbol():
    """Add the functions of the table to the pins of the symbol in use, and its types where the symbol's are vague."""
    component_id = require_part()['id']
    result = to_symbol(component_id)
    parts = [f'{result["changed"]} pins of the symbol got functions or types from the pin table.']
    if result['not_on_symbol']:
        parts.append(f'The symbol has no pin {", ".join(result["not_on_symbol"][:10])}.')
    if result['cut']:
        parts.append(f'Pins {", ".join(result["cut"][:10])} had too many functions, so the last ones were left out.')
    if result['kept']:
        parts.append(f'{len(result["kept"])} changes that you made to the symbol stayed as they were.')
    return {'message': ' '.join(parts), **result, **show(component_id)}


def to_symbol(component_id, agent=''):
    source = used_source(component_id)
    files = read_files(component_id, source) if source else {}
    if 'symbol' not in files:
        raise ApiError(f'{component_id} has no KiCad symbol to put the pin table into.', status=404)
    try:
        edits = load_edits(component_id, source)
        names = {pin['number']: pin['name'] for pin in read_pins(files['symbol'][1])}
        pins = read_pins(edit_symbol(files['symbol'][1], edits))
        # A change for a pin that the file has since renamed no longer applies.
        edits = {number: edit for number, edit in edits.items() if names.get(number) == edit['old_name']}
    except KicadError as error:
        raise ApiError(f'The symbol cannot be used: {error}') from None
    try:
        with one_change() as db:
            return put_into_symbol(db, component_id, source, pins, edits, agent)
    except (DataError, PinError) as error:
        raise ApiError(str(error)) from None
