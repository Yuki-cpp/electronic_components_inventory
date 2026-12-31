"""Copying a project, such as for a second version of a board, with its parts, power, companions, connections, notes and
files."""

import json
from datetime import UTC, datetime

from .project_tray import copy_layout
from .stock_history import write_time

# Tables that belong to a line of the project, by the column that names the line. Some name another line too.
LINE_TABLES = (
    ('project_loads', 'line_id'),
    ('project_inputs', 'line_id'),
    ('project_rails_on', 'line_id'),
    ('project_rails_off', 'line_id'),
    ('skipped_companions', 'line_id'),
    ('covered_companions', 'line_id'),
    ('project_pins', 'line_id'),
)
PROJECT_TABLES = ('project_values', 'project_profiles', 'project_companions', 'project_conductors', 'project_files')


def rows_of(db, table, column, value):
    return [dict(row) for row in db.execute(f'SELECT * FROM {table} WHERE {column} = ? ORDER BY rowid', (value,))]


def insert(db, table, row):
    return db.execute(
        f'INSERT INTO {table} ({", ".join(row)}) VALUES ({", ".join("?" for _ in row)})', list(row.values())
    ).lastrowid


def copy_project(db, project_id, name):
    """Make a new project like this one, as an idea, and return its ID. Its builds stay with the old one."""
    return copy_with_ids(db, project_id, name)[0]


def copy_with_ids(db, project_id, name):
    """Copy a project, and return its new ID and the new IDs of its lines and of its rails by the old ones."""
    project = dict(db.execute('SELECT * FROM projects WHERE id = ?', (project_id,)).fetchone())
    new_id = insert(
        db,
        'projects',
        {
            **{key: value for key, value in project.items() if key not in ('id', 'deleted_at')},
            'name': name,
            'status': 'idea',
            'changed_at': write_time(datetime.now(UTC)),
        },
    )
    lines = {}
    for row in rows_of(db, 'project_parts', 'project_id', project_id):
        old = row.pop('id')
        lines[old] = insert(db, 'project_parts', {**row, 'project_id': new_id})
    rails = {}
    old_rails = rows_of(db, 'project_rails', 'project_id', project_id)
    # A rail is copied after the one that feeds it.
    waiting = sorted(old_rails, key=lambda rail: rail['id'])
    while waiting:
        ready = [rail for rail in waiting if rail['fed_by'] is None or rail['fed_by'] in rails]
        if not ready:
            ready = waiting
        for rail in ready:
            old = rail['id']
            row = {key: value for key, value in rail.items() if key != 'id'}
            rails[old] = insert(
                db,
                'project_rails',
                {
                    **row,
                    'project_id': new_id,
                    'fed_by': rails.get(rail['fed_by']),
                    'line_id': lines.get(rail['line_id']),
                },
            )
            waiting.remove(rail)
    for table, column in LINE_TABLES:
        for old, new in lines.items():
            for row in rows_of(db, table, column, old):
                row[column] = new
                if 'rail_id' in row:
                    row['rail_id'] = rails.get(row['rail_id'])
                if 'covered_by' in row:
                    row['covered_by'] = lines.get(row['covered_by'])
                    if row['covered_by'] is None:
                        continue
                insert(db, table, row)
    for row in rows_of(db, 'project_connections', 'project_id', project_id):
        old = row.pop('id')
        new_connection = insert(db, 'project_connections', {**row, 'project_id': new_id})
        for table in ('connection_parts', 'connection_pullups'):
            for part in rows_of(db, table, 'connection_id', old):
                part.pop('id', None)
                part |= {'line_id': lines[part['line_id']], 'through_id': lines.get(part['through_id'])}
                insert(db, table, {**part, 'connection_id': new_connection})
    blocks = {}
    for row in rows_of(db, 'project_blocks', 'project_id', project_id):
        old = row.pop('id')
        block = blocks[old] = insert(db, 'project_blocks', {**row, 'project_id': new_id})
        for part in rows_of(db, 'block_parts', 'block_id', old):
            insert(db, 'block_parts', {**part, 'block_id': block, 'line_id': lines[part['line_id']]})
    for old in blocks:
        for link in rows_of(db, 'block_links', 'from_block', old):
            link.pop('id')
            ends = {key: blocks[link[key]] for key in ('from_block', 'to_block')}
            insert(db, 'block_links', {**link, **ends})
    for table in PROJECT_TABLES:
        for row in rows_of(db, table, 'project_id', project_id):
            row.pop('id', None)
            insert(db, table, {**row, 'project_id': new_id})
    for row in rows_of(db, 'project_trays', 'project_id', project_id):
        layout = copy_layout(json.loads(row['layout']), lines)
        insert(db, 'project_trays', {'project_id': new_id, 'layout': json.dumps(layout)})
    return new_id, lines, rails
