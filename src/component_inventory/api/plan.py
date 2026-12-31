"""Planning several projects at once."""

from flask import Blueprint

from ..database import get_db
from ..plan import PlanError, items_to_price, plan_projects, refill_plan
from ..refill import price_summary
from .common import ApiError, body, count_parts, is_yes
from .refill import look_up_prices

bp = Blueprint('plan', __name__, url_prefix='/api/plan')


@bp.errorhandler(PlanError)
def explain(error):
    return ApiError(str(error)).reply()


@bp.post('')
def show_plan():
    return plan_projects(body().get('projects'))


@bp.post('/refill')
def refill():
    count = refill_plan(body().get('projects'))
    get_db().commit()
    if not count:
        return {'message': 'Nothing is missing that is not on order already.', 'count': 0}
    return {'message': f'{count_parts(count)} went on the refill list.', 'count': count}


@bp.post('/prices')
def prices():
    """What buying the missing parts costs at each supplier, or with everything, all parts of the plan."""
    form = body()
    items = items_to_price(form.get('projects'), is_yes(form.get('everything')))
    if not items:
        return {'rows': [], 'suppliers': {}, 'can_compare': True, 'problem': '', 'items': []}
    found, problems = look_up_prices(items)
    summary = price_summary(items, found)
    return {
        **summary,
        'problem': ' '.join(problems),
        'items': [
            {'id': item['id'], 'part_number': item['part_number'], 'quantity': item['quantity']} for item in items
        ],
    }
