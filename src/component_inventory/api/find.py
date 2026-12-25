"""The Find button: tells a device of the user, such as lights on the drawers, which part or place to show."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request

from flask import Blueprint

from .. import web
from ..database import get_setting
from ..parts import get_component
from .common import ApiError, body, text_field
from .parts import NOT_FOUND

bp = Blueprint('find', __name__, url_prefix='/api/find')


@bp.post('')
def find_part():
    """Send a part and its storage location, or only a location, to the address in Settings."""
    form = body()
    component_id = text_field(form, 'id')
    if component_id:
        component = get_component(component_id)
        if component is None:
            raise ApiError(NOT_FOUND, status=404)
        if not component['location']:
            raise ApiError('This part has no storage location yet.')
        message = {
            'part': component['id'],
            'description': component['description'],
            'location': component['location'],
            'quantity': component['quantity'],
        }
    elif location := text_field(form, 'location'):
        message = {'location': location}
    else:
        raise ApiError('Choose a part or a storage location.')
    url = get_setting('find_url')
    if not url:
        raise ApiError('Enter an address for the Find button in Settings first.')
    call_webhook(url, message)
    return {'message': f'Asked to show {message["location"]}.'}


def call_webhook(url, message):
    request = Request(url, json.dumps(message).encode(), {'Content-Type': 'application/json'}, method='POST')
    try:
        with web.send(request, timeout=10):
            pass
    except HTTPError as error:
        raise ApiError(f'The address of the Find button answered with error {error.code}.', status=502) from None
    except (OSError, HTTPException, ValueError):
        raise ApiError('The address of the Find button could not be reached.', status=502) from None
