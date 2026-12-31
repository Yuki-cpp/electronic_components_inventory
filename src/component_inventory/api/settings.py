"""Settings, and resetting the database.

Other devices cannot reach any of this, even when they are signed in, unless the app runs as a server.
"""

import re
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, current_app

from ..connection import digikey_site, forget_account, save_account_tokens
from ..database import get_db, get_setting, save_settings
from ..digikey import SITES, exchange_code, request_token, sign_in_url
from ..import_review import forget_import_reviews
from ..mouser import SEARCH_KEY_REFUSED, check_order_key, search_group
from ..network import change_access, describe_access, is_own_address, is_server, read_clients, why_closed, write_clients
from ..suppliers import SUPPLIERS, is_enabled
from ..web import SupplierError, web_address
from .common import ApiError, body, is_yes, refuse_other_devices, text_field

bp = Blueprint('settings', __name__, url_prefix='/api/settings')
# Keeps the suppliers' keys, network access and the reset out of reach of everyone else on the network.
bp.before_request(refuse_other_devices)

RESET_WORD = 'RESET'
# DigiKey suggests this address for programs without a website. Nothing needs to answer there.
DEFAULT_CALLBACK = 'https://localhost'


@bp.get('')
def show_settings():
    return {
        'digikey': {
            'is_on': is_enabled('digikey'),
            'client_id': get_setting('digikey_client_id'),
            'callback': get_setting('digikey_callback') or DEFAULT_CALLBACK,
            'account_id': get_setting('digikey_account_id'),
            'is_signed_in': bool(get_setting('digikey_refresh_token')),
            'site': digikey_site(),
            'sites': [{'key': key, 'name': name, 'currency': currency} for key, (name, currency) in SITES.items()],
        },
        'mouser': {
            'is_on': is_enabled('mouser'),
            # The keys themselves are never sent to the page.
            'has_search_key': bool(get_setting('mouser_search_key')),
            'has_order_key': bool(get_setting('mouser_order_key')),
        },
        'lcsc': {'is_on': is_enabled('lcsc')},
        'find': {'url': get_setting('find_url')},
        'network': describe_access(),
        'data_folder': str(Path(current_app.config['DATABASE']).parent),
        'copied_from': get_setting('copied_from'),
        'reset_word': RESET_WORD,
    }


@bp.put('/digikey')
def connect_to_digikey():
    form = body()
    current_app.extensions['digikey_token'].clear()
    client_id = text_field(form, 'client_id')
    # The saved secret is never sent to the page, so a blank field means "keep it".
    client_secret = text_field(form, 'client_secret') or get_setting('digikey_client_secret')
    if not client_id or not client_secret:
        raise ApiError('Enter both the Client ID and the Client Secret.')
    try:
        request_token(client_id, client_secret)
    except SupplierError as error:
        raise ApiError(f'Not saved: {error}') from None
    if client_id != get_setting('digikey_client_id'):
        # The sign-in for lists belongs to the DigiKey app it was made with.
        forget_account()
    save_settings(digikey_client_id=client_id, digikey_client_secret=client_secret)
    return {'message': 'Connected to DigiKey.'}


@bp.delete('/digikey')
def disconnect_digikey():
    current_app.extensions['digikey_token'].clear()
    current_app.extensions['digikey_account_token'].clear()
    db = get_db()
    db.execute("DELETE FROM settings WHERE name LIKE 'digikey_%'")
    db.commit()
    return {'message': 'The DigiKey connection was removed.'}


@bp.put('/suppliers')
def turn_supplier_on_or_off():
    """Turning a supplier off keeps its keys, so that it can be turned on again."""
    form = body()
    key = form.get('supplier')
    if not isinstance(key, str) or key not in SUPPLIERS:
        raise ApiError('Choose a supplier.')
    is_on = is_yes(form.get('is_on'))
    save_settings(**{f'use_{key}': 'yes' if is_on else 'no'})
    return {'message': f'{SUPPLIERS[key].name} is now {"on" if is_on else "off"}.'}


@bp.put('/network')
def change_network_access():
    if is_server():
        raise ApiError('This app runs as a server, so other devices can always open it.')
    form = body()
    if not is_yes(form.get('is_open')):
        change_access(False)
        return {'message': 'Only this computer can now open the app.'}
    if 'address' not in form or 'clients' not in form:
        raise ApiError('Choose an address and which devices may connect.')
    address = text_field(form, 'address')
    if address and not is_own_address(address):
        raise ApiError(why_closed(address))
    try:
        clients = read_clients(text_field(form, 'clients'))
    except ValueError as error:
        raise ApiError(str(error)) from None
    try:
        change_access(True, address, clients)
    except OSError as error:
        raise ApiError(str(error), status=500) from None
    who = f'Devices in {write_clients(clients)}' if clients else 'Other devices on your local network'
    return {'message': f'{who} can now open the app{f" at {address}" if address else ""}.'}


@bp.put('/mouser')
def connect_to_mouser():
    form = body()
    # The saved keys are never sent to the page, so a blank field means "keep it".
    search_key = text_field(form, 'search_key')
    order_key = text_field(form, 'order_key')
    if not search_key and not get_setting('mouser_search_key'):
        raise ApiError('Enter the Search API key.')
    checks = (
        ('mouser_search_key', search_key, lambda: search_group(['NE555P'], search_key)),
        ('mouser_order_key', order_key, lambda: check_order_key(order_key)),
    )
    saved, problems = False, []
    for name, key, check in checks:
        if not key:
            continue
        try:
            check()
        except SupplierError as error:
            hint = ''
            if str(error) == SEARCH_KEY_REFUSED:
                hint = ' It is not the same key as the one for carts and orders.'
            problems.append(f'Not saved: {error}{hint}')
        else:
            save_settings(**{name: key})
            saved = True
    if not saved:
        raise ApiError(*(problems or ['Enter a key.']))
    current_app.extensions['products'].clear()
    return {'message': 'Connected to Mouser.', 'problem': ' '.join(problems)}


@bp.delete('/mouser')
def disconnect_mouser():
    db = get_db()
    db.execute("DELETE FROM settings WHERE name IN ('mouser_search_key', 'mouser_order_key')")
    db.commit()
    return {'message': 'The Mouser connection was removed.'}


@bp.put('/find')
def change_find_address():
    """Set what the Find button asks. Without an address there is no such button."""
    text = text_field(body(), 'url')
    url = web_address(text)
    try:
        has_host = bool(urlsplit(url).hostname)
    except ValueError:
        has_host = False
    if text and not has_host:
        raise ApiError('Enter an address that starts with http:// or https://.')
    save_settings(find_url=url)
    return {'message': 'Parts now have a Find button.' if url else 'The Find button was removed.'}


@bp.put('/prices')
def change_price_site():
    site = text_field(body(), 'site')
    if site not in SITES:
        raise ApiError('Choose a country.')
    save_settings(price_site=site)
    return {'message': f'Prices are now for {SITES[site][0]}, in {SITES[site][1]}.'}


@bp.post('/account')
def start_sign_in():
    """Return the address where the user allows the app to create lists in their DigiKey account."""
    form = body()
    callback = text_field(form, 'callback')
    account_id = text_field(form, 'account_id')
    if not re.match(r'https?://\S+$', callback) or not re.fullmatch(r'[0-9]*', account_id):
        raise ApiError('Enter the OAuth Callback of your DigiKey app. An account ID has only digits.')
    client_id = get_setting('digikey_client_id')
    if not client_id:
        raise ApiError('Connect to DigiKey first.')
    save_settings(digikey_callback=callback, digikey_account_id=account_id)
    state = secrets.token_urlsafe(16)
    current_app.extensions['digikey_sign_in']['state'] = state
    return {'url': sign_in_url(client_id, callback, state)}


@bp.delete('/account')
def sign_out_of_digikey():
    forget_account()
    return {'message': 'Signed out of your DigiKey account.'}


@bp.post('/account/finish')
def finish_sign_in():
    """Read the code from the address DigiKey sent the browser to, and trade it for access."""
    try:
        reply = parse_qs(urlsplit(text_field(body(), 'address')).query)
    except ValueError:
        reply = {}
    code = reply.get('code', [''])[0]
    # DigiKey may leave the state out, but one from another sign-in must not be used.
    state = reply.get('state', [''])[0]
    if not code:
        raise ApiError('That address has no sign-in code. Copy the whole address of the page DigiKey sent you to.')
    if state not in ('', 'null', current_app.extensions['digikey_sign_in'].get('state')):
        raise ApiError('That address belongs to another sign-in. Start again.')
    save_account_tokens(
        exchange_code(
            get_setting('digikey_client_id'),
            get_setting('digikey_client_secret'),
            code,
            get_setting('digikey_callback'),
        )
    )
    current_app.extensions['digikey_sign_in'].clear()
    return {
        'message': 'Signed in. You can now import orders by their number and create DigiKey lists from the refill list.'
    }


@bp.post('/reset')
def reset_database():
    if text_field(body(), 'confirm') != RESET_WORD:
        raise ApiError(f'Database reset was cancelled because {RESET_WORD} was not typed.')
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    # Custom fields and files go along with their parts.
    db.execute('DELETE FROM components')
    db.execute('DELETE FROM deleted_parts')
    db.execute('DELETE FROM refill_items')
    # Their parts, files and builds go along with them.
    db.execute('DELETE FROM projects')
    db.execute("DELETE FROM settings WHERE name = 'cleared_refill'")
    db.commit()
    forget_import_reviews()
    return {'message': 'Database has been reset. All components and projects were removed.'}
