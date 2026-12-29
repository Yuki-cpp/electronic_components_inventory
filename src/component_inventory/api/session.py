"""Signing in and out, and the password."""

from math import ceil

from flask import Blueprint

from .. import __version__, auth
from ..database import get_setting
from ..network import is_server, may_manage
from .common import ApiError, body, is_yes, this_computer_only

bp = Blueprint('session', __name__, url_prefix='/api/session')

# These work without being signed in. Nothing else does.
PUBLIC = ('session.show_session', 'session.sign_in', 'session.set_up')
HAS_PASSWORD = 'There is a password already. Sign in with it.'


@bp.get('')
def show_session():
    state = 'signed-in' if auth.is_signed_in() else 'signed-out' if auth.has_password() else 'setup'
    can_manage = may_manage()
    return {
        'state': state,
        'has_password': auth.has_password(),
        'can_manage': can_manage,
        'is_server': is_server(),
        'version': __version__,
        'min_password': auth.MIN_PASSWORD,
        'was_copied': state == 'setup' and can_manage and bool(get_setting('copied_from')),
    }


@bp.post('/setup')
@this_computer_only
def set_up():
    """Choose the first password, or none. Whoever uses the app without one can choose one here later."""
    wants_none = is_yes(body().get('no_password'))
    password = read_password('password')
    problem = '' if wants_none else auth.password_problem(password)
    if problem:
        raise ApiError(problem)
    if auth.has_password():
        raise ApiError(HAS_PASSWORD, status=409)
    if is_server() and not auth.is_open():
        refuse_unless(*auth.try_setup_code(read_password('code')), 'That setup code is not right.')
    if wants_none:
        auth.go_without_password()
        return {'message': 'The app opens without a password.'}
    if not auth.create_password(password):
        raise ApiError(HAS_PASSWORD, status=409)
    auth.start_session()
    return {'message': 'Your password was saved.'}


@bp.post('')
def sign_in():
    if auth.is_open():
        # The page to sign in was still open when the password was turned off.
        return {'message': 'No password is needed.'}
    if not auth.has_password():
        where = '' if may_manage() else ' on the computer the app runs on'
        raise ApiError(f'Choose a password{where} first.', status=409)
    check('password', 'That password is not right.')
    auth.start_session()
    return {'message': 'Signed in.'}


@bp.delete('')
def sign_out():
    auth.end_session()
    return {'message': 'Signed out.'}


@bp.post('/password')
@this_computer_only
def change_password():
    require_password()
    check('current', 'The current password is not right.')
    password = read_password('password')
    problem = auth.password_problem(password)
    if problem:
        raise ApiError(problem)
    auth.change_password(password)
    auth.end_other_sessions()
    return {'message': 'Your password was changed. Other browsers and devices have to sign in again.'}


@bp.post('/password/off')
@this_computer_only
def turn_password_off():
    require_password()
    check('current', 'The current password is not right.')
    auth.go_without_password()
    return {'message': 'The app now opens without a password.'}


@bp.post('/sign-out-others')
def sign_out_others():
    ended = auth.end_other_sessions()
    if not ended:
        return {'message': 'No other browser or device was signed in.'}
    return {'message': f'Signed out {ended} other browser{"" if ended == 1 else "s"}.'}


def require_password():
    if not auth.has_password():
        raise ApiError('The app has no password.', status=409)


def read_password(name):
    password = body().get(name, '')
    return password if isinstance(password, str) else ''


def check(name, message):
    refuse_unless(*auth.try_password(read_password(name)), message)


def refuse_unless(is_right, wait, message):
    if is_right:
        return
    if wait:
        minutes = ceil(wait / 60)
        text = f'{minutes} minutes' if minutes > 1 else f'{ceil(wait)} seconds'
        raise ApiError(f'{message} Wait {text} before you try again.', status=429, wait=ceil(wait))
    raise ApiError(message, status=403)
