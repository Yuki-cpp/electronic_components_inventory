"""The stock matrices."""

from flask import Blueprint, request

from ..choices import list_sizes
from ..matrix import MATRIX_VIEWS, build_matrix
from ..parts import find_components
from .parts import describe_part

bp = Blueprint('matrix', __name__, url_prefix='/api/matrix')


@bp.get('')
def show_matrix():
    kind = request.args.get('type')
    if kind not in MATRIX_VIEWS:
        kind = 'Resistors'
    view = MATRIX_VIEWS[kind]
    columns_by = request.args.get('columns')
    if columns_by not in view['columns']:
        columns_by = 'size'
    components = [describe_part(component) for component in find_components(view['filters'])[0]]
    column_field = view['columns'][columns_by][1]
    sizes = list_sizes() if column_field == 'size_code' else ()
    return {
        'type': kind,
        'columns_by': columns_by,
        'column_choices': [{'key': key, 'label': label} for key, (label, _field) in view['columns'].items()],
        'column_label': view['columns'][columns_by][0],
        'value_label': view['value_label'],
        **build_matrix(components, view['filters'], view['value_field'], column_field, sizes),
    }
