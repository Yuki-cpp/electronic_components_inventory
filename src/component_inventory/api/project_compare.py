"""Two projects beside each other, such as two versions of a board."""

from flask import Blueprint, request

from ..forms import whole_number
from ..project_compare import (
    compare_costs,
    compare_draws,
    compare_modules,
    compare_parts,
    compare_rails,
    find_other_version,
    items_of_both,
    sum_up_power,
)
from ..projects import list_projects
from .common import ApiError
from .power import show_power
from .projects import read_units, require_project
from .refill import look_up_prices

bp = Blueprint('project_compare', __name__, url_prefix='/api/projects')


def read_projects():
    ids = [whole_number(request.args.get(name)) for name in ('first', 'second')]
    if None in ids:
        raise ApiError('Choose two projects.')
    return ids


@bp.get('/compare')
def show_comparison():
    return compare(*read_projects())


def compare(first_id, second_id):
    """Return how two projects differ in their parts, stock and power, for one unit of each."""
    for project_id in (first_id, second_id):
        require_project(project_id)
    if first_id == second_id:
        raise ApiError('Choose two different projects.')
    summaries = {row['id']: row for row in list_projects()}
    parts, modules = compare_parts(first_id, second_id), compare_modules(first_id, second_id)
    powers = {side: show_power(found) for side, found in (('first', first_id), ('second', second_id))}

    def describe(side, project_id):
        own = [row[side] for row in parts if row[side]]
        return {
            **{key: summaries[project_id][key] for key in ('id', 'name', 'description', 'status', 'buildable')},
            'different_parts': len(own),
            'pieces': sum(part['quantity'] for part in own),
            'missing': sum(1 for part in own if part['missing']),
            **sum_up_power(powers[side]),
        }

    return {
        'first': describe('first', first_id),
        'second': describe('second', second_id),
        'parts': parts,
        'modules': modules,
        'rails': compare_rails(powers['first']['rails'], powers['second']['rails']),
        'draws': compare_draws(powers['first']['loads'], powers['second']['loads'], parts + modules),
    }


@bp.get('/compare/prices')
def show_prices():
    return compare_prices(*read_projects(), read_units(request.args.get('units', '1')))


def compare_prices(first_id, second_id, units):
    """Return what all parts of each project cost, as if none were in stock."""
    for project_id in (first_id, second_id):
        require_project(project_id)
    items, count = items_of_both(first_id, second_id, units)
    prices, problems = look_up_prices(items) if items else ({}, [])
    return {'problem': ' '.join(problems), **compare_costs(items, count, prices)}


@bp.get('/<int:project_id>/other-version')
def show_other_version(project_id):
    """Return the project that is most likely another version of this one, with the older of the two first."""
    require_project(project_id)
    other = find_other_version(project_id)
    first, second = (project_id, None) if other is None else sorted((project_id, other))
    return {'first': first, 'second': second}
