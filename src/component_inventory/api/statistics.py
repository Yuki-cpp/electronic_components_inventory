"""Figures about the inventory, and the changes of the stock of all parts."""

from flask import Blueprint, request

from ..forms import whole_number
from ..statistics import inventory_statistics, list_activity
from ..stock_history import CAN_UNDO
from .common import ApiError

bp = Blueprint('statistics', __name__, url_prefix='/api')
REASONS = (*CAN_UNDO, 'added', 'build', 'undo', 'earlier')


@bp.get('/statistics')
def show_statistics():
    return inventory_statistics()


@bp.get('/activity')
def show_activity():
    limit = whole_number(request.args.get('limit', '50'))
    offset = whole_number(request.args.get('offset', '0'))
    reason = request.args.get('reason', '')
    if limit is None or offset is None or limit < 1 or not 0 <= offset <= 10_000_000:
        raise ApiError('limit and offset must be whole numbers.')
    if reason and reason not in REASONS:
        raise ApiError('Choose a kind of change.')
    return list_activity(limit, offset, reason)
