"""Signing in: one password for the whole app, and a session for each browser that knows it.

The user can also decide to have no password. Then everyone who can reach the app is let in.
"""

import hashlib
import secrets
from threading import Lock
from time import time

from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from .database import get_db, get_setting, save_settings

MIN_PASSWORD = 10
MAX_PASSWORD = 200
SESSION_LIFETIME = 30 * 24 * 60 * 60
# How old a session may get before using it makes it last longer again.
RENEW_AFTER = 24 * 60 * 60
FREE_ATTEMPTS = 5
FIRST_WAIT = 30
LONGEST_WAIT = 15 * 60
PASSWORD_SETTING = 'password_hash'
CODE_SETTING = 'setup_code'
# Says that the user wants no password. Without it, an app that has none asks for one before it shows anything.
OPEN_SETTING = 'no_password'
# Without the letters and digits that look alike.
CODE_LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


class Throttle:
    """Slows down guessing: after a few wrong passwords, an address has to wait longer and longer."""

    def __init__(self):
        self.lock = Lock()
        self.failures = {}

    def wait(self, address):
        """Return for how many more seconds an address may not try."""
        _count, until = self.failures.get(address, (0, 0))
        return max(0, until - time())

    def failed(self, address):
        now = time()
        # Forget the addresses that stopped trying, so that the list cannot grow forever.
        self.failures = {key: value for key, value in self.failures.items() if value[1] > now - LONGEST_WAIT}
        count = self.failures.get(address, (0, 0))[0] + 1
        extra = count - FREE_ATTEMPTS
        self.failures[address] = (count, now + min(LONGEST_WAIT, FIRST_WAIT * 2**extra) if extra >= 0 else now)

    def succeeded(self, address):
        self.failures.pop(address, None)


def has_password():
    return bool(get_setting(PASSWORD_SETTING))


def is_open():
    """Tell whether the user decided that no password is needed. A password always counts for more."""
    return not has_password() and get_setting(OPEN_SETTING) == 'yes'


def password_problem(password):
    if len(password) < MIN_PASSWORD:
        return f'The password needs at least {MIN_PASSWORD} characters.'
    if len(password) > MAX_PASSWORD:
        return f'The password can have at most {MAX_PASSWORD} characters.'
    return ''


def create_password(password):
    """Save the first password. Return whether there was none yet, also if two requests come at once."""
    db = get_db()
    created = db.execute(
        'INSERT OR IGNORE INTO settings (name, value) VALUES (?, ?)', (PASSWORD_SETTING, hash_password(password))
    ).rowcount
    db.execute('DELETE FROM settings WHERE name IN (?, ?)', (CODE_SETTING, OPEN_SETTING))
    db.commit()
    return bool(created)


def go_without_password():
    """Let everyone in who can reach the app, until a password is chosen again."""
    db = get_db()
    db.execute('DELETE FROM settings WHERE name IN (?, ?)', (PASSWORD_SETTING, CODE_SETTING))
    db.execute("INSERT OR REPLACE INTO settings (name, value) VALUES (?, 'yes')", (OPEN_SETTING,))
    # Otherwise these browsers would still be signed in after a new password is chosen.
    db.execute('DELETE FROM sessions')
    db.commit()


def change_password(password):
    save_settings(**{PASSWORD_SETTING: hash_password(password)})


def hash_password(password):
    with current_app.extensions['throttle'].lock:
        return generate_password_hash(password, 'scrypt')


def get_setup_code():
    """Return the code that the first password needs on a server, where anyone on the network could get there first.

    Only the server's own log shows it. It stays the same until a password is chosen.
    """
    if not get_setting(CODE_SETTING):
        code = '-'.join(''.join(secrets.choice(CODE_LETTERS) for _ in range(4)) for _ in range(3))
        db = get_db()
        db.execute('INSERT OR IGNORE INTO settings (name, value) VALUES (?, ?)', (CODE_SETTING, code))
        db.commit()
    return get_setting(CODE_SETTING)


def try_setup_code(text):
    code = ''.join(filter(str.isalnum, text)).upper()
    expected = get_setup_code().replace('-', '')
    return try_secret(lambda: secrets.compare_digest(code.encode(), expected.encode()))


def try_password(password):
    # Limiting the length first keeps a huge password from keeping the computer busy.
    return try_secret(
        lambda: len(password) <= MAX_PASSWORD and check_password_hash(get_setting(PASSWORD_SETTING), password)
    )


def try_secret(is_right):
    """Return whether the secret is right, and for how many seconds this address has to wait if it may not try."""
    throttle = current_app.extensions['throttle']
    address = request.remote_addr or ''
    # One at a time: checking takes a lot of memory on purpose, and guesses sent together must be counted.
    with throttle.lock:
        wait = throttle.wait(address)
        if wait:
            return False, wait
        if is_right():
            throttle.succeeded(address)
            return True, 0
        throttle.failed(address)
        return False, throttle.wait(address)


def forget_password():
    """Remove the password and end every session, so that a new password can be chosen."""
    db = get_db()
    db.execute('DELETE FROM settings WHERE name IN (?, ?)', (PASSWORD_SETTING, OPEN_SETTING))
    db.execute('DELETE FROM sessions')
    db.commit()


def hash_token(token):
    # Tokens are long and random, so a fast hash is enough. A copy of the database then lets nobody in.
    return hashlib.sha256(token.encode()).hexdigest()


def cookie_name():
    """Browsers share cookies between all programs at one address, so each inventory has its own name."""
    return f'inventory_{get_setting("instance_id")}'


def start_session():
    db = get_db()
    now = time()
    token = secrets.token_urlsafe(32)
    db.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
    db.execute(
        'INSERT INTO sessions (token_hash, renewed_at, expires_at) VALUES (?, ?, ?)',
        (hash_token(token), now, now + SESSION_LIFETIME),
    )
    db.commit()
    g.new_token = token
    return token


def is_signed_in():
    """Check the session of the request, and make it last longer when it is in use."""
    if is_open():
        return True
    token = request.cookies.get(cookie_name(), '')
    if not token or not has_password():
        return False
    db = get_db()
    now = time()
    row = db.execute(
        'SELECT renewed_at FROM sessions WHERE token_hash = ? AND expires_at > ?', (hash_token(token), now)
    ).fetchone()
    if row is None:
        return False
    if now - row['renewed_at'] > RENEW_AFTER:
        db.execute(
            'UPDATE sessions SET renewed_at = ?, expires_at = ? WHERE token_hash = ?',
            (now, now + SESSION_LIFETIME, hash_token(token)),
        )
        db.commit()
        g.new_token = token
    return True


def end_session():
    db = get_db()
    db.execute('DELETE FROM sessions WHERE token_hash = ?', (hash_token(request.cookies.get(cookie_name(), '')),))
    db.commit()
    g.new_token = ''


def end_other_sessions():
    """Sign out every other browser. Return how many there were."""
    db = get_db()
    ended = db.execute(
        'DELETE FROM sessions WHERE token_hash != ? AND expires_at > ?',
        (hash_token(request.cookies.get(cookie_name(), '')), time()),
    ).rowcount
    db.commit()
    return ended


def set_session_cookie(response):
    """Give the browser its new session, or take the old one away after signing out."""
    token = g.pop('new_token', None)
    if token:
        response.set_cookie(
            cookie_name(), token, max_age=SESSION_LIFETIME, httponly=True, samesite='Strict', secure=request.is_secure
        )
    elif token == '':
        response.delete_cookie(cookie_name(), httponly=True, samesite='Strict')
    return response
