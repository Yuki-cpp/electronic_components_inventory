"""Figures about the whole inventory, and the changes of the stock of all parts in one list."""

from datetime import UTC, datetime

from .database import get_db
from .parts import IS_LOW
from .specs import COMPONENT_TYPES
from .stock_history import can_undo

MAX_ACTIVITY = 200
TOP = 10
MONTHS = 12


def count(sql, *values):
    return get_db().execute(sql, values).fetchone()[0] or 0


def inventory_statistics():
    """Return how many parts and pieces there are, what they lack, how they are used, and how the stock moved."""
    db = get_db()
    by_type = {
        row['component_type']: {'parts': row['parts'], 'pieces': row['pieces']}
        for row in db.execute(
            'SELECT component_type, COUNT(*) AS parts, SUM(quantity) AS pieces FROM components GROUP BY component_type'
        )
    }
    used = db.execute(
        """SELECT components.id, components.description, COUNT(DISTINCT project_id) AS projects
        FROM project_parts JOIN components ON components.id = component_id
        JOIN projects ON projects.id = project_id AND projects.deleted_at IS NULL
        GROUP BY components.id ORDER BY projects DESC, components.id LIMIT ?""",
        (TOP,),
    )
    largest = db.execute('SELECT id, description, quantity FROM components ORDER BY quantity DESC, id LIMIT ?', (TOP,))
    places = db.execute(
        # As a label finds a location: whatever the case of its letters and the spaces around it.
        """SELECT MIN(TRIM(location)) AS location, COUNT(*) AS parts, SUM(quantity) AS pieces FROM components
        WHERE TRIM(COALESCE(location, '')) != '' GROUP BY TRIM(location) COLLATE NOCASE
        ORDER BY parts DESC, location LIMIT ?""",
        (TOP,),
    )
    now = datetime.now(UTC)
    first = f'{now.year - (1 if now.month < MONTHS else 0)}-{(now.month % MONTHS) + 1:02d}'
    months = {
        row['month']: {'added': row['added'], 'taken': row['taken']}
        for row in db.execute(
            """SELECT substr(changed_at, 1, 7) AS month,
                SUM(CASE WHEN delta > 0 THEN delta ELSE 0 END) AS added,
                SUM(CASE WHEN delta < 0 THEN -delta ELSE 0 END) AS taken
            FROM stock_changes
            WHERE substr(changed_at, 1, 7) >= ? AND reason NOT IN ('earlier', 'undo') AND NOT is_undone
            GROUP BY month""",
            (first,),
        )
    }
    history = []
    year, month = now.year, now.month
    for _ in range(MONTHS):
        key = f'{year}-{month:02d}'
        history.append({'month': key, **months.get(key, {'added': 0, 'taken': 0})})
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    projects = {
        row['status']: row['projects']
        for row in db.execute(
            'SELECT status, COUNT(*) AS projects FROM projects WHERE deleted_at IS NULL GROUP BY status'
        )
    }
    return {
        'parts': count('SELECT COUNT(*) FROM components'),
        'pieces': count('SELECT SUM(quantity) FROM components'),
        'by_type': [{'type': kind, **by_type.get(kind, {'parts': 0, 'pieces': 0})} for kind in COMPONENT_TYPES],
        'categories': count("SELECT COUNT(DISTINCT category) FROM components WHERE COALESCE(category, '') != ''"),
        'locations': count(
            "SELECT COUNT(DISTINCT lower(TRIM(location))) FROM components WHERE TRIM(COALESCE(location, '')) != ''"
        ),
        'tags': count('SELECT COUNT(DISTINCT tag) FROM part_tags'),
        'out_of_stock': count('SELECT COUNT(*) FROM components WHERE quantity = 0'),
        'running_low': count(f'SELECT COUNT(*) FROM components WHERE {IS_LOW}'),
        'favorites': count('SELECT COUNT(*) FROM components WHERE is_favorite = 1'),
        'need_review': count('SELECT COUNT(*) FROM components WHERE needs_review = 1'),
        # What is missing, so that the user knows where to fill in.
        'missing': {
            'location': count("SELECT COUNT(*) FROM components WHERE TRIM(COALESCE(location, '')) = ''"),
            'category': count("SELECT COUNT(*) FROM components WHERE COALESCE(category, '') = ''"),
            'datasheet': count(
                """SELECT COUNT(*) FROM components WHERE COALESCE(datasheet_url, '') = ''
                AND id NOT IN (SELECT component_id FROM component_datasheet)"""
            ),
            'footprint': count(
                """SELECT COUNT(*) FROM components WHERE id NOT IN (
                    SELECT component_cad.component_id FROM component_cad JOIN cad_sources USING (component_id, source)
                    WHERE kind = 'footprint' AND is_used = 1)"""
            ),
            'minimum': count('SELECT COUNT(*) FROM components WHERE minimum_quantity IS NULL'),
        },
        'projects': {'total': sum(projects.values()), 'by_status': projects},
        'most_used': [dict(row) for row in used],
        'largest_stock': [dict(row) for row in largest],
        'locations_with_most': [dict(row) for row in places],
        'months': list(reversed(history)),
    }


def list_activity(limit=50, offset=0, reason=''):
    """Return the latest changes of the stock of all parts, newest first."""
    db = get_db()
    where, values = ('WHERE reason = ?', [reason]) if reason else ('', [])
    rows = db.execute(
        f"""SELECT stock_changes.*, components.description FROM stock_changes
        JOIN components ON components.id = component_id {where}
        ORDER BY stock_changes.id DESC LIMIT ? OFFSET ?""",
        (*values, min(limit, MAX_ACTIVITY), offset),
    )
    total = db.execute(f'SELECT COUNT(*) FROM stock_changes {where}', values).fetchone()[0]
    changes = [{**dict(row), 'is_undone': bool(row['is_undone']), 'can_undo': can_undo(row)} for row in rows]
    return {'changes': changes, 'total': total}
