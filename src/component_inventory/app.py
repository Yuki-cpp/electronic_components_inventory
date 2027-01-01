"""Putting the web app together."""

from pathlib import Path

from flask import Flask, abort, request
from platformdirs import user_downloads_dir
from werkzeug.exceptions import HTTPException

from . import auth, frontend, mcp_server
from .api import (
    agents,
    attachments,
    blocks,
    calculators,
    catalog,
    choices,
    compare,
    conductors,
    connections,
    exchange,
    files,
    find,
    guide,
    library,
    matrix,
    orders,
    overview,
    part_data,
    part_pins,
    parts,
    pins,
    plan,
    power,
    profiles,
    project_compare,
    projects,
    refill,
    session,
    settings,
    statistics,
    supply_designer,
    symbol_pins,
    tray,
)
from .api import backups as backups_api
from .api.common import ApiError
from .backups import back_up_before_upgrade
from .cad_search import new_cad_job
from .database import close_db, get_db, init_db
from .datasheets import new_datasheet_job
from .import_review import new_review_cache
from .network import ALL_ADDRESSES, NETWORK_PORT, NetworkAccess, is_allowed_request
from .partreel import new_list
from .paths import DATABASE_NAME, data_folder
from .web import SupplierError

# Another website can make the browser send requests here, but not with this header.
HEADER = 'X-Inventory'
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.json.sort_keys = False
    app.config.from_mapping(
        DATABASE=str(data_folder() / DATABASE_NAME),
        DOWNLOADS=user_downloads_dir(),
        NETWORK_HOST=ALL_ADDRESSES,
        NETWORK_PORT=NETWORK_PORT,
        IS_SERVER=False,
        # Names that lead to the app besides the computer's own, such as that of a proxy.
        HOST_NAMES=(),
        MAX_CONTENT_LENGTH=orders.MAX_ORDER_PDF,
    )
    app.config.update(config or {})
    app.extensions['throttle'] = auth.Throttle()
    app.extensions['import_review_cache'] = new_review_cache()
    app.extensions['digikey_token'] = {}
    app.extensions['digikey_account_token'] = {}
    app.extensions['digikey_sign_in'] = {}
    app.extensions['products'] = {}
    app.extensions['digikey_filters'] = {}
    app.extensions['datasheet_job'] = new_datasheet_job()
    app.extensions['cad_job'] = new_cad_job()
    app.extensions['partreel_list'] = new_list()
    app.extensions['network'] = NetworkAccess(app)

    Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    app.teardown_appcontext(close_db)
    with app.app_context():
        back_up_before_upgrade()
        init_db(get_db())

    # The order matters: strangers must not even learn whether a password is right.
    app.before_request(refuse_strangers)
    app.before_request(refuse_other_websites)
    app.before_request(require_sign_in)
    for part in (
        session,
        overview,
        parts,
        attachments,
        exchange,
        files,
        orders,
        refill,
        compare,
        catalog,
        library,
        matrix,
        projects,
        blocks,
        pins,
        symbol_pins,
        part_pins,
        project_compare,
        plan,
        power,
        connections,
        profiles,
        part_data,
        calculators,
        conductors,
        choices,
        guide,
        find,
        statistics,
        tray,
        supply_designer,
        settings,
        backups_api,
        agents,
        mcp_server,
        frontend,
    ):
        app.register_blueprint(part.bp)
    app.after_request(auth.set_session_cookie)
    app.after_request(add_security_headers)
    app.register_error_handler(ApiError, ApiError.reply)
    app.register_error_handler(SupplierError, lambda error: ApiError(str(error)).reply())
    app.register_error_handler(HTTPException, explain_http_error)
    return app


def is_api_request():
    return request.path.startswith('/api/')


def refuse_strangers():
    if not is_allowed_request():
        abort(400)


def refuse_other_websites():
    """Stop a website open in the same browser from sending changes to the app."""
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        # Without a password there is no cookie that browsers keep from other websites. Those cannot read the answers,
        # but could still find out things, such as whether a picture loads.
        if is_api_request() and request.headers.get('Sec-Fetch-Site') == 'cross-site':
            abort(403)
        return
    origin = request.headers.get('Origin')
    # Agents do not know the header. Their key does the same, because a browser never adds it by itself.
    has_header = HEADER in request.headers or request.path == mcp_server.PATH
    if not has_header or (origin and not is_own_origin(origin)):
        abort(403)


def is_own_origin(origin):
    # A proxy may add the encryption, so the app cannot know whether its address starts with http or https.
    scheme, _, host = origin.partition('://')
    return scheme in ('http', 'https') and host == request.host


def require_sign_in():
    """Everything but the empty pages and signing in itself needs a session, unless the user wants no password.

    New parts of the API are included.
    """
    if is_api_request() and request.endpoint not in session.PUBLIC and not auth.is_signed_in():
        raise ApiError('Sign in first.', status=401)


def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    if is_api_request():
        response.headers['Cache-Control'] = 'no-store'
    if response.mimetype == 'text/html':
        response.headers['Content-Security-Policy'] = PAGE_POLICY
    return response


def explain_http_error(error):
    """Answer the API's requests with JSON, whatever went wrong."""
    if not is_api_request():
        return error
    if error.code == 413:
        limit = {
            'files.add_files': files.MAX_CAD_UPLOAD,
            'orders.upload_order': orders.MAX_UPLOAD,
            'projects.add_files': projects.MAX_UPLOAD,
            'backups.restore_upload': backups_api.MAX_BACKUP,
            'attachments.add_attachments': attachments.MAX_UPLOAD,
            'exchange.review_file': exchange.MAX_FILE,
            'exchange.import_file': exchange.MAX_FILE,
        }.get(request.endpoint, orders.MAX_ORDER_PDF)
        what = 'PDFs' if request.endpoint == 'orders.upload_order' else 'files'
        return ApiError(f'The {what} must be smaller than {limit // (1024 * 1024)} MB in total.', status=413).reply()
    texts = {404: 'That does not exist.', 500: 'Something went wrong in the app.'}
    return ApiError(texts.get(error.code, 'That request was refused.'), status=error.code or 500).reply()
