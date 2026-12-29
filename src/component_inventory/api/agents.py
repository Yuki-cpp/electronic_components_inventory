"""The AI agents that may use the inventory, and their keys."""

from flask import Blueprint

from ..agents import MAX_NAME, add_agent, list_agents
from ..database import get_db
from ..mcp_server import PATH
from .common import ApiError, body, is_yes, refuse_other_devices, text_field

bp = Blueprint('agents', __name__, url_prefix='/api/agents')
# A key opens the inventory, so only who may change the password may make one.
bp.before_request(refuse_other_devices)

GONE = 'That agent no longer has access.'


@bp.get('')
def show_agents():
    return {'agents': list_agents(), 'path': PATH, 'max_name': MAX_NAME}


@bp.post('')
def create_agent():
    form = body()
    name = ' '.join(text_field(form, 'name').split())
    if not name:
        raise ApiError('Enter a name for the agent.')
    if len(name) > MAX_NAME:
        raise ApiError(f'The name can have at most {MAX_NAME} characters.')
    added = add_agent(name, is_yes(form.get('can_change_stock')))
    if added is None:
        raise ApiError(f'There is an agent called {name} already. Choose another name.')
    agent_id, key = added
    return {'id': agent_id, 'name': name, 'key': key, 'message': f'{name} can now use your inventory.'}, 201


@bp.patch('/<int:agent_id>')
def change_agent(agent_id):
    """Let an agent change the stock, or no longer."""
    form = body()
    if 'can_change_stock' not in form:
        raise ApiError('Choose what to change.')
    is_allowed = is_yes(form['can_change_stock'])
    name = require_agent(agent_id)
    db = get_db()
    db.execute('UPDATE agents SET can_change_stock = ? WHERE id = ?', (is_allowed, agent_id))
    db.commit()
    return {'message': f'{name} can {"now" if is_allowed else "no longer"} change the stock.'}


@bp.delete('/<int:agent_id>')
def remove_agent(agent_id):
    name = require_agent(agent_id)
    db = get_db()
    db.execute('DELETE FROM agents WHERE id = ?', (agent_id,))
    db.commit()
    return {'message': f'{name} can no longer use your inventory.'}


def require_agent(agent_id):
    row = get_db().execute('SELECT name FROM agents WHERE id = ?', (agent_id,)).fetchone()
    if row is None:
        raise ApiError(GONE, status=404)
    return row['name']
