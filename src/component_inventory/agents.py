"""AI agents that may use the inventory. Each has a key of its own, which the user makes and takes back in Settings."""

import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

from .auth import hash_token
from .database import get_db
from .stock_history import write_time

MAX_NAME = 40
# Makes a key easy to recognize, also for programs that look for keys in files that are about to be published.
KEY_START = 'inventory_'
# Remembering every single use would write to the disk all the time.
USE_TIME = timedelta(minutes=1)


def list_agents():
    rows = get_db().execute('SELECT id, name, can_change_stock, created_at, used_at FROM agents ORDER BY id')
    return [{**dict(row), 'can_change_stock': bool(row['can_change_stock'])} for row in rows]


def add_agent(name, can_change_stock):
    """Return the ID and the key of a new agent, or None if the name is taken. The key itself is not saved."""
    key = KEY_START + secrets.token_urlsafe(32)
    db = get_db()
    try:
        agent_id = db.execute(
            'INSERT INTO agents (name, key_hash, can_change_stock, created_at) VALUES (?, ?, ?, ?)',
            (name, hash_token(key), can_change_stock, write_time(datetime.now(UTC))),
        ).lastrowid
    except sqlite3.IntegrityError:
        db.rollback()
        return None
    db.commit()
    return agent_id, key


def find_agent(key):
    """Return the agent with this key, or None."""
    db = get_db()
    row = db.execute('SELECT * FROM agents WHERE key_hash = ?', (hash_token(key),)).fetchone()
    if row is None:
        return None
    now = datetime.now(UTC)
    if (row['used_at'] or '') < write_time(now - USE_TIME):
        db.execute('UPDATE agents SET used_at = ? WHERE id = ?', (write_time(now), row['id']))
        db.commit()
    return dict(row)
