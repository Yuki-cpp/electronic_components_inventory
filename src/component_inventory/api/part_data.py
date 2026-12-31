"""The datasheet values of a part, the parts that go with it, and what of it is in stock."""

from flask import Blueprint, request

from ..database import get_db
from ..feature_guide import explain_kinds, part_readiness
from ..part_data import (
    MAX_COMPANIONS,
    DataError,
    add_companion,
    change_companion,
    check_type,
    describe_values,
    fill_calculator,
    kind_of,
    load_companions,
    load_values,
    mark_checked,
    match_companions,
    read_companion,
    save_own_values,
    suggest_values,
)
from ..parts import add_related_data, find_components
from ..power_sources import sync_projects_with
from .common import ApiError, body, read_form, text_field
from .parts import describe_part, require_part
from .projects import read_units

bp = Blueprint('part_data', __name__, url_prefix='/api')

GONE = 'That entry is no longer there.'
# The kind of part that each calculator can start from.
USED_BY = {'led': 'led', 'regulator': 'feedback', 'crystal': 'crystal'}


def show_companions(component_id, units=1, size=''):
    return [
        {**row, 'choices': [describe_part(part) for part in row['choices']]}
        for row in match_companions(component_id, units, size)
    ]


@bp.get('/part/data')
def show_data():
    component = require_part()
    values = load_values(component['id'])
    return {
        'kind': kind_of(component, values),
        'kinds': explain_kinds(),
        'values': describe_values(values),
        'readiness': part_readiness(add_related_data([component])[0], values),
        'suggested': {} if values else suggest_values(component),
        'companions': show_companions(
            component['id'], read_units(request.args.get('units', '1')), request.args.get('size', '')
        ),
    }


@bp.get('/calculators/parts')
def list_usable_parts():
    """Return the parts that a calculator can start from, with what it can take over from each."""
    values = load_values()
    companions = dict(get_db().execute('SELECT component_id, COUNT(*) FROM part_companions GROUP BY component_id'))
    found = []
    for component in find_components({})[0]:
        own = values.get(component['id'], {})
        kind, count = kind_of(component, own), companions.get(component['id'], 0)
        if not (kind or count):
            continue
        calculator = USED_BY.get(kind, '')
        if calculator == 'feedback' and 'output_v' in own and 'reference_v' not in own:
            # Its output cannot be set.
            calculator = ''
        found.append(
            {
                'part': describe_part(component),
                'calculator': calculator,
                'fill': fill_calculator(calculator, own),
                'values': describe_values(own),
                'companions': count,
            }
        )
    return {'parts': found}


@bp.put('/part/values')
def save_values():
    component, form = require_part(), body()
    values = form.get('values')
    kind = 'led' if component['component_type'] == 'LEDs' else text_field(form, 'kind')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        check_type(component)
        save_own_values(db, component['id'], kind, read_form(values))
        sync_projects_with(db, component['id'])
    except DataError as error:
        db.rollback()
        raise ApiError(*error.messages) from None
    db.commit()
    return {'message': 'The datasheet values were saved.'}


@bp.post('/part/checked')
def confirm_data():
    component = require_part()
    db = get_db()
    try:
        mark_checked(db, component['id'], text_field(body(), 'what'))
    except DataError as error:
        raise ApiError(*error.messages) from None
    db.commit()
    return {'message': f'You checked what was filled in for {component["id"]}.'}


def read_body():
    try:
        return read_companion({name: text_field(form, name) for form in (body(),) for name in form})
    except DataError as error:
        raise ApiError(*error.messages) from None


@bp.post('/part/companions')
def create_companion():
    component, companion = require_part(), read_body()
    if len(load_companions(component['id'])) >= MAX_COMPANIONS:
        raise ApiError(f'A part can have at most {MAX_COMPANIONS} companions.')
    db = get_db()
    try:
        check_type(component)
        companion_id = add_companion(db, component['id'], companion)
    except DataError as error:
        raise ApiError(*error.messages) from None
    db.commit()
    return {'message': 'The companion part was added.', 'id': companion_id}, 201


@bp.put('/part/companions/<int:companion_id>')
def edit_companion(companion_id):
    component, companion = require_part(), read_body()
    db = get_db()
    try:
        changed = change_companion(db, component['id'], companion_id, companion)
    except DataError as error:
        raise ApiError(*error.messages) from None
    db.commit()
    if not changed:
        raise ApiError(GONE, status=404)
    return {'message': 'The companion part was changed.'}


@bp.delete('/part/companions/<int:companion_id>')
def remove_companion(companion_id):
    component = require_part()
    db = get_db()
    removed = db.execute(
        'DELETE FROM part_companions WHERE id = ? AND component_id = ?', (companion_id, component['id'])
    ).rowcount
    db.commit()
    if not removed:
        raise ApiError(GONE, status=404)
    return {'message': 'The companion part was removed.'}
