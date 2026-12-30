"""Copies of the whole inventory: those the user saves, and those the app makes before it changes everything."""

import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from flask import current_app

from . import auth, network
from .database import NewerInventoryError, close_db, connect, describe_tables, get_db, init_db, needs_upgrade
from .import_review import forget_import_reviews

FOLDER_NAME = 'backups'
BEFORE_UPGRADE = 'before-upgrade'
BEFORE_RESTORE = 'before-restore'
BEFORE_IMPORT = 'before-import'
# How many are kept for each of the two reasons.
MAX_KEPT = 3
NAME = re.compile(rf'({BEFORE_UPGRADE}|{BEFORE_RESTORE}|{BEFORE_IMPORT})-(\d{{4}}-\d\d-\d\d-\d{{6}})\.sqlite3')
TIME = '%Y-%m-%d-%H%M%S'

# DigiKey replaces this at every use, so the one in a backup is worthless or belongs to another computer by now.
ACCOUNT_SETTING = 'digikey_refresh_token'
# These are about who can open the app here, not about the inventory. Restoring a backup leaves them as they are.
OWN_SETTINGS = (
    auth.PASSWORD_SETTING,
    auth.CODE_SETTING,
    auth.OPEN_SETTING,
    'instance_id',
    'copied_from',
    network.SETTING,
    network.ADDRESS_SETTING,
    network.CLIENTS_SETTING,
)
# A backup asks for a new password when it is used by itself, also if this inventory has none.
SECRET_SETTINGS = (auth.PASSWORD_SETTING, auth.CODE_SETTING, auth.OPEN_SETTING, ACCOUNT_SETTING)

restoring = Lock()


class BackupError(Exception):
    """A backup that could not be made or restored, with a message meant for the user."""


def backup_folder():
    return Path(current_app.config['DATABASE']).parent / FOLDER_NAME


@contextmanager
def explained(action):
    """Turn what can go wrong with files and databases into a message."""
    try:
        yield
    except (OSError, sqlite3.Error) as error:
        is_about_disk = isinstance(error, (OSError, sqlite3.OperationalError))
        hint = ' Check that the disk has enough free space.' if is_about_disk else ''
        raise BackupError(f'{action} ({error}).{hint}') from error


def work_folder():
    """A folder for unfinished files. It is with the inventory, as other places may be too small or less private."""
    folder = backup_folder()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return TemporaryDirectory(prefix='unfinished-', dir=folder, ignore_cleanup_errors=True)


def back_up_before_upgrade():
    if needs_upgrade(get_db()):
        keep_copy(BEFORE_UPGRADE)


def keep_copy(reason):
    """Save the inventory as it is now next to it, and delete the oldest copies made for the same reason."""
    folder = backup_folder()
    with explained('The backup could not be saved'), work_folder() as unfinished:
        copy = Path(unfinished) / 'copy.sqlite3'
        # Unlike a copy of the file, this is whole even while something is being saved.
        get_db().execute('VACUUM INTO ?', (str(copy),))
        when = datetime.now()
        while (target := folder / f'{reason}-{when.strftime(TIME)}.sqlite3').exists():
            when += timedelta(seconds=1)
        copy.replace(target)
        for old in [backup for backup in list_backups() if backup['reason'] == reason][MAX_KEPT:]:
            (folder / old['name']).unlink(missing_ok=True)


def list_backups():
    """Return the copies the app made, the newest first."""
    folder = backup_folder()
    backups = []
    for path in folder.iterdir() if folder.is_dir() else ():
        match = NAME.fullmatch(path.name)
        if match:
            when = datetime.strptime(match[2], TIME).astimezone()
            backups.append(
                {'name': path.name, 'reason': match[1], 'saved_at': when.isoformat(), 'size': path.stat().st_size}
            )
    return sorted(backups, key=lambda backup: NAME.fullmatch(backup['name'])[2], reverse=True)


def find_backup(name):
    if not any(backup['name'] == name for backup in list_backups()):
        raise BackupError('That backup is no longer there.')
    return backup_folder() / name


def write_backup(target):
    """Write the inventory to a file for the user, without what lets someone or an agent in."""
    with explained('The backup could not be saved'):
        get_db().execute('VACUUM INTO ?', (str(target),))
        with closing(connect(target)) as copy:
            # Otherwise deleted text stays readable in the file.
            copy.execute('PRAGMA secure_delete = ON')
            copy.execute('DELETE FROM sessions')
            copy.execute('DELETE FROM agents')
            copy.executemany('DELETE FROM settings WHERE name = ?', [(name,) for name in SECRET_SETTINGS])
            copy.commit()


def restore(path):
    """Replace the inventory with the one in a file, which is changed on the way. Return how many parts it has.

    Nothing is replaced before the file is known to be whole and upgraded to this version.
    """
    with restoring:
        with closing(open_backup(path)) as backup:
            with explained('The backup could not be prepared'):
                keep_own_access(backup)
            keep_copy(BEFORE_RESTORE)
            for job in ('datasheet_job', 'cad_job'):
                # They are about parts of the inventory that goes away.
                current_app.extensions[job].cancel()
            close_db()
            with (
                explained('The backup could not be restored, and nothing was changed'),
                closing(connect(current_app.config['DATABASE'])) as db,
            ):
                # SQLite does this as one change, so an interrupted one leaves the inventory as it was.
                backup.backup(db)
            count = backup.execute('SELECT COUNT(*) FROM components').fetchone()[0]
        forget_import_reviews()
        for name in ('digikey_token', 'digikey_account_token', 'digikey_sign_in', 'products', 'digikey_filters'):
            current_app.extensions[name].clear()
    return count


def open_backup(path):
    """Check a file and upgrade it, if it is from an older version."""
    db = None
    try:
        db = connect(path)
        if not {'id', 'component_type', 'quantity'} <= describe_tables(db).get('components', set()):
            raise BackupError('That file is not a backup of this app.')
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise BackupError('That backup is damaged, so it was not restored.')
        # The way the file was written must not become that of the inventory.
        db.execute('PRAGMA journal_mode = DELETE')
        init_db(db)
    except BaseException as error:
        if db is not None:
            db.close()
        if isinstance(error, NewerInventoryError):
            raise BackupError('That backup is from a newer version of the app. Update the app first.') from None
        if isinstance(error, sqlite3.DatabaseError):
            raise BackupError('That file is not a backup of this app, or it is damaged.') from None
        raise
    return db


def keep_own_access(backup):
    """Give the backup the password, the signed-in browsers, the agents and the network access of the inventory it
    replaces."""
    db = get_db()
    names = [*OWN_SETTINGS, ACCOUNT_SETTING]
    own = {row['name']: row['value'] for row in db.execute('SELECT name, value FROM settings')}
    client_id = backup.execute("SELECT value FROM settings WHERE name = 'digikey_client_id'").fetchone()
    if client_id is None or client_id['value'] != own.get('digikey_client_id'):
        # The sign-in for lists belongs to the DigiKey app it was made with.
        own.pop(ACCOUNT_SETTING, None)
    backup.executemany('DELETE FROM settings WHERE name = ?', [(name,) for name in names])
    backup.executemany(
        'INSERT INTO settings (name, value) VALUES (?, ?)', [(name, own[name]) for name in names if name in own]
    )
    for table, columns in (
        ('sessions', 'token_hash, renewed_at, expires_at'),
        ('agents', 'id, name, key_hash, can_change_stock, created_at, used_at'),
    ):
        backup.execute(f'DELETE FROM {table}')
        marks = ', '.join('?' for _ in columns.split(', '))
        backup.executemany(
            f'INSERT INTO {table} ({columns}) VALUES ({marks})',
            [tuple(row) for row in db.execute(f'SELECT {columns} FROM {table}')],
        )
    backup.commit()
