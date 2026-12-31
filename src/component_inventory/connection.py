"""Signing in to DigiKey: the app's own key, and the user's account for creating lists."""

from time import time

from flask import current_app

from .database import get_db, get_setting, save_settings
from .digikey import DEFAULT_SITE, SITES, refresh_user_token, request_token
from .web import SupplierError

SIGN_IN_FIRST = 'Sign in to your DigiKey account in Settings first.'


def digikey_site():
    """Return the DigiKey site whose prices are shown, such as "US"."""
    site = get_setting('price_site')
    return site if site in SITES else DEFAULT_SITE


def connect_digikey():
    """Return what every request to DigiKey needs: the Client ID, an access token and the site."""
    client_id = get_setting('digikey_client_id')
    if not client_id:
        raise SupplierError('Connect to DigiKey in Settings first.')
    cached = current_app.extensions['digikey_token']
    if cached.get('expires', 0) <= time():
        token, lifetime = request_token(client_id, get_setting('digikey_client_secret'))
        # Renew early, so that a token does not run out while an order is being looked up.
        cached.update(token=token, expires=time() + lifetime - 120)
    return client_id, cached['token'], digikey_site()


def connect_digikey_account():
    """Like connect_digikey, but on behalf of the user's DigiKey account, which lists belong to."""
    client_id = get_setting('digikey_client_id')
    refresh_token = get_setting('digikey_refresh_token')
    if not client_id or not refresh_token:
        raise SupplierError(SIGN_IN_FIRST)
    cached = current_app.extensions['digikey_account_token']
    if cached.get('expires', 0) <= time():
        save_account_tokens(refresh_user_token(client_id, get_setting('digikey_client_secret'), refresh_token))
    return client_id, cached['token'], digikey_site()


def save_account_tokens(tokens):
    # DigiKey replaces the refresh token on every use, so the new one must be kept.
    save_settings(digikey_refresh_token=tokens['refresh_token'])
    current_app.extensions['digikey_account_token'].update(
        token=tokens['access_token'], expires=time() + tokens['lifetime'] - 120
    )


def forget_account():
    db = get_db()
    db.execute("DELETE FROM settings WHERE name = 'digikey_refresh_token'")
    db.commit()
    current_app.extensions['digikey_account_token'].clear()
