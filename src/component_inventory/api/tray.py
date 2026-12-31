"""The 3D tray of a project: its parts at their true size, and where the user put them on a board."""

from flask import Blueprint

from ..database import get_db
from ..project_tray import TrayError, list_tray_parts, load_layout, save_layout
from .common import ApiError, body
from .parts import describe_part
from .projects import require_project

bp = Blueprint('tray', __name__, url_prefix='/api/projects')


@bp.get('/<int:project_id>/tray')
def show_tray(project_id):
    project = require_project(project_id)
    return {
        'name': project['name'],
        'layout': load_layout(project_id),
        'parts': [
            {**part, 'component': part['component'] and describe_part(part['component'])}
            for part in list_tray_parts(project_id)
        ],
    }


@bp.put('/<int:project_id>/tray')
def change_tray(project_id):
    """Save the whole layout. Trying out places is no change to the project, so it does not move up in the list."""
    require_project(project_id)
    db = get_db()
    try:
        save_layout(db, project_id, body())
    except TrayError as error:
        raise ApiError(str(error)) from None
    db.commit()
    return {'message': 'The tray was saved.'}
