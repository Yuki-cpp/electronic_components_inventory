"""How wide the traces and how thick the cables must be: a calculator, and the same for each rail of a project."""

from flask import Blueprint, request

from ..conductors import DEFAULTS, calculate, find_sizes, read_length, read_options
from ..database import get_db
from ..project_power import evaluate_project
from ..projects import touch
from .common import ApiError, body, text_field
from .projects import require_project

bp = Blueprint('conductors', __name__, url_prefix='/api')
# The lengths that are saved with a rail, with the unit of a number without one.
LENGTHS = {'trace_mm': ('mm', 'The length of the trace'), 'cable_mm': ('cm', 'The length of the cable')}


@bp.get('/calculators/width')
def show_sizes():
    return calculate(request.args)


@bp.get('/projects/<int:project_id>/power/widths')
def show_widths(project_id):
    return project_widths(project_id)


def saved_options(project_id):
    row = get_db().execute('SELECT * FROM project_conductors WHERE project_id = ?', (project_id,)).fetchone()
    return {name: row[name] for name in DEFAULTS} if row else dict(DEFAULTS)


def project_widths(project_id):
    """Return for each rail what its trace and its cable need when everything on it is active at once."""
    require_project(project_id)
    options, power = saved_options(project_id), evaluate_project(project_id)
    rails = []
    for rail in power['rails']:
        figures = power['figures'].get(rail['id'])
        current = figures['current_a'] if figures else 0
        lengths = {name: rail.get(name) for name in LENGTHS}
        sizes = find_sizes(current, rail['voltage_v'], *lengths.values(), options) if current else None
        rails.append(
            {
                'rail_id': rail['id'],
                'name': rail['name'],
                'voltage_v': rail['voltage_v'],
                'current_a': float(current),
                **lengths,
                'sizes': sizes,
            }
        )
    return {'options': options, 'rails': rails}


@bp.patch('/projects/<int:project_id>/power/widths')
def change_options(project_id):
    return save_options(project_id, body())


def save_options(project_id, form):
    """Change what counts for all rails of a project, such as the weight of the copper. The rest stays."""
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    require_project(project_id)
    errors = []
    texts = {name: text_field(form, name) for name in form}
    options = read_options(texts, errors, saved_options(project_id))
    if errors:
        raise ApiError(*errors)
    db.execute(
        f'INSERT OR REPLACE INTO project_conductors (project_id, {", ".join(options)}) '
        f'VALUES (?, {", ".join("?" for _ in options)})',
        (project_id, *options.values()),
    )
    touch(db, project_id)
    db.commit()
    return {'message': 'The widths were worked out again.'}


@bp.patch('/projects/<int:project_id>/power/widths/<int:rail_id>')
def change_lengths(project_id, rail_id):
    return save_lengths(project_id, rail_id, body())


def save_lengths(project_id, rail_id, form):
    """Set how long the trace and the cable of a rail are. An empty one is removed, and what is left out stays."""
    db = get_db()
    require_project(project_id)
    errors = []
    lengths = {
        name: read_length(text_field(form, name), unit, label, errors)
        for name, (unit, label) in LENGTHS.items()
        if name in form
    }
    if errors:
        raise ApiError(*errors)
    if not lengths:
        raise ApiError('Give the length of the trace or of the cable.')
    changed = db.execute(
        f'UPDATE project_rails SET {", ".join(f"{name} = ?" for name in lengths)} WHERE id = ? AND project_id = ?',
        (*lengths.values(), rail_id, project_id),
    )
    if not changed.rowcount:
        raise ApiError('That rail is no longer in the project.', status=404)
    touch(db, project_id)
    db.commit()
    return {'message': 'The length was saved.'}
