"""The calculators that choose from the values in stock."""

from flask import Blueprint, request

from ..calculators import CALCULATORS, calculate
from .common import ApiError
from .parts import describe_part

bp = Blueprint('calculators', __name__, url_prefix='/api/calculators')


@bp.get('/<kind>')
def show_calculator(kind):
    if kind not in CALCULATORS:
        raise ApiError('There is no such calculator.', status=404)
    reply = calculate(kind, request.args)
    for result in reply['results']:
        for branch in result['branches']:
            for piece in branch['pieces']:
                piece['parts'] = [describe_part(part) for part in piece['parts']]
    return reply
