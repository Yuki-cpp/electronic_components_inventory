"""How the features work, and what a project still lacks for them."""

from flask import Blueprint, request

from ..feature_guide import FEATURES, guide
from ..forms import whole_number
from .common import ApiError
from .projects import require_project

bp = Blueprint('guide', __name__, url_prefix='/api/guide')


@bp.get('/<feature>')
def show_guide(feature):
    if feature not in FEATURES:
        raise ApiError('There is no help for that.', status=404)
    project_id = whole_number(request.args.get('project', ''))
    if project_id is not None:
        require_project(project_id)
    return guide(feature, project_id)
