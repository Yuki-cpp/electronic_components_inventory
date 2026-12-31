"""Where the power profiles of parts and projects are kept, and the parameters that projects set for their parts."""

import json
from datetime import UTC, datetime

from .database import get_db
from .part_data import ADDRESS, FIELDS, SIGNAL_FIELDS, guess_regulator, load_values
from .profiles import ProfileError, derive_profile, read_line_params, read_profile
from .stock_history import write_time


def numbers_of(values):
    """Return datasheet values the way formulas read them: numbers in their unit, and texts for choices."""
    found = {}
    for name, value in values.items():
        found[name] = value if FIELDS[name].choices or FIELDS[name].unit == ADDRESS else float(value)
    return found


def stored_profile(table, column, key):
    row = get_db().execute(f'SELECT * FROM {table} WHERE {column} = ?', (key,)).fetchone()
    if row is None:
        return None
    try:
        return {**dict(row), 'profile': read_profile(row['profile'])}
    except ProfileError:
        # Changed by hand, or by a newer version of the app: it is shown as if there were none.
        return None


def part_profile(component, values=None):
    """Return the profile of a part, whether it is its own, and the datasheet values that formulas can read.

    values has the rows of part_values by their names, if they are loaded already.
    """
    values = load_values(component['id']) if values is None else values
    texts = {name: row['value'] for name, row in values.items()}
    own = stored_profile('part_profiles', 'component_id', component['id'])
    profile = own['profile'] if own else derive_profile(texts, guess_regulator(component))
    return {
        'profile': profile,
        'is_own': own is not None,
        'agent': own['agent'] if own else '',
        'is_checked': bool(own['is_checked']) if own else True,
        'values': numbers_of(texts),
        # What its signals are like says nothing about its power.
        'has_values': any(name not in SIGNAL_FIELDS for name in texts),
    }


def project_profile(project_id):
    """Return the profile of a project that others use as a part. Without its own, it follows what it gives."""
    from .power_sources import load_project_values

    values = load_project_values(project_id)
    own = stored_profile('project_profiles', 'project_id', project_id)
    return {
        'profile': own['profile'] if own else derive_profile(values),
        'is_own': own is not None,
        'agent': own['agent'] if own else '',
        'is_checked': True,
        'values': numbers_of(values),
        'has_values': bool(values),
    }


def save_part_profile(db, component_id, profile, agent=''):
    """Save a part's own profile, or forget it with None, so that its datasheet values count again."""
    if profile is None:
        db.execute('DELETE FROM part_profiles WHERE component_id = ?', (component_id,))
        return
    db.execute(
        'INSERT OR REPLACE INTO part_profiles (component_id, profile, agent, is_checked, changed_at) '
        'VALUES (?, ?, ?, ?, ?)',
        (component_id, json.dumps(profile, ensure_ascii=False), agent, not agent, write_time(datetime.now(UTC))),
    )


def save_project_profile(db, project_id, profile, agent=''):
    if profile is None:
        db.execute('DELETE FROM project_profiles WHERE project_id = ?', (project_id,))
        return
    db.execute(
        'INSERT OR REPLACE INTO project_profiles (project_id, profile, agent, changed_at) VALUES (?, ?, ?, ?)',
        (project_id, json.dumps(profile, ensure_ascii=False), agent, write_time(datetime.now(UTC))),
    )


def mark_profile_checked(db, component_id):
    db.execute('UPDATE part_profiles SET is_checked = 1 WHERE component_id = ?', (component_id,))


def line_params(line):
    """Return the parameters that a project set for one of its parts, as texts by their keys."""
    try:
        found = json.loads(line['params'] or '{}')
    except (ValueError, TypeError):
        return {}
    return {key: value for key, value in found.items() if isinstance(key, str) and isinstance(value, str)}


def save_line_params(db, line_id, profile, raw):
    """Change what a project sets for the parameters of a part. Those that raw leaves out stay, and an empty one goes
    back to its default. Raise ProfileError for one the profile does not have."""
    given = read_line_params(profile, raw)
    keys = {param['key'] for param in profile['params']}
    row = db.execute('SELECT params FROM project_parts WHERE id = ?', (line_id,)).fetchone()
    params = {key: value for key, value in line_params(row or {'params': ''}).items() if key in keys}
    for key in raw if isinstance(raw, dict) else {}:
        if key in keys and not given.get(key):
            # Left empty, so its default counts again.
            params.pop(key, None)
    params |= given
    db.execute('UPDATE project_parts SET params = ? WHERE id = ?', (json.dumps(params, ensure_ascii=False), line_id))
    return params
