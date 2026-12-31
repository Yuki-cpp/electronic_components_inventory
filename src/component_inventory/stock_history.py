"""When a part's stock changed, by how much and why, and undoing such a change."""

from datetime import UTC, datetime, timedelta

from .database import get_db
from .forms import MAX_STOCK

MAX_NOTE = 200
# The page shows this many. Older changes are kept.
SHOWN = 50
# Pressing the button for one piece several times in a row is one change.
STEP_TIME = timedelta(minutes=1)
# "step" is one piece at a time, "change" any other number, "edit" a new number in the form, "order" an import, and
# "agent" a change by an AI agent, whose name starts the note, "import" the stock of a part from a file of parts, and
# "earlier" a change that the part had in the inventory that file came from.
# A "build" of a project is undone as a whole, on the project's page.
CAN_UNDO = ('step', 'change', 'edit', 'order', 'agent', 'import')


def write_time(moment):
    return f'{moment:%Y-%m-%dT%H:%M:%SZ}'


def record_change(db, component_id, delta, quantity, reason, note=''):
    """Remember a change of the stock and return its ID. The quantity is what there is after it."""
    if not delta and reason != 'added':
        return None
    now = datetime.now(UTC)
    if reason == 'step':
        last = db.execute(
            'SELECT * FROM stock_changes WHERE component_id = ? ORDER BY id DESC LIMIT 1', (component_id,)
        ).fetchone()
        if (
            last
            and last['reason'] == 'step'
            and not last['is_undone']
            and last['note'] == note
            and (last['delta'] > 0) == (delta > 0)
            and last['changed_at'] >= write_time(now - STEP_TIME)
        ):
            db.execute(
                'UPDATE stock_changes SET delta = delta + ?, quantity = ?, changed_at = ? WHERE id = ?',
                (delta, quantity, write_time(now), last['id']),
            )
            return last['id']
    cursor = db.execute(
        'INSERT INTO stock_changes (component_id, changed_at, delta, quantity, reason, note) VALUES (?, ?, ?, ?, ?, ?)',
        (component_id, write_time(now), delta, quantity, reason, note),
    )
    return cursor.lastrowid


def list_changes(component_id):
    """Return the latest changes of a part, newest first."""
    rows = get_db().execute(
        'SELECT id, changed_at, delta, quantity, reason, note, is_undone FROM stock_changes '
        'WHERE component_id = ? ORDER BY id DESC LIMIT ?',
        (component_id, SHOWN),
    )
    return [{**dict(row), 'is_undone': bool(row['is_undone']), 'can_undo': can_undo(row)} for row in rows]


def can_undo(change):
    return change['reason'] in CAN_UNDO and not change['is_undone']


def change_stock(db, component_id, delta):
    """Change the stock and return the new number, or None if that is less than nothing or too much."""
    changed = db.execute(
        'UPDATE components SET quantity = quantity + ? WHERE id = ? AND quantity + ? BETWEEN 0 AND ?',
        (delta, component_id, delta, MAX_STOCK),
    ).rowcount
    if not changed:
        return None
    return db.execute('SELECT quantity FROM components WHERE id = ?', (component_id,)).fetchone()['quantity']


def undo_change(db, component_id, change_id):
    """Take a change back. Later changes stay. Return the new stock, or None if there are too few pieces left."""
    change = db.execute(
        'SELECT * FROM stock_changes WHERE id = ? AND component_id = ?', (change_id, component_id)
    ).fetchone()
    if change is None or not can_undo(change):
        raise LookupError
    quantity = change_stock(db, component_id, -change['delta'])
    if quantity is not None:
        db.execute('UPDATE stock_changes SET is_undone = 1 WHERE id = ?', (change_id,))
        record_change(db, component_id, -change['delta'], quantity, 'undo', change['note'])
    return quantity
