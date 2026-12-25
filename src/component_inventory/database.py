"""The SQLite database: connection, tables and upgrades from older versions."""

import re
import secrets
import sqlite3

from flask import current_app, g

from . import kicad
from .categories import normalize_category
from .specs import LED_COLORS


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


def close_db(_error=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    has_choices = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'choices'").fetchone()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS components (
            id TEXT PRIMARY KEY,
            component_type TEXT NOT NULL,
            category TEXT,
            quantity INTEGER NOT NULL CHECK (quantity >= 0),
            resistance_ohm TEXT,
            tolerance_percent TEXT,
            power_w TEXT,
            capacitance_pf TEXT,
            capacitor_type TEXT,
            voltage_v TEXT,
            size_code TEXT
        );
        CREATE TABLE IF NOT EXISTS component_fields (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS component_cad (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('symbol', 'footprint', 'model')),
            filename TEXT NOT NULL,
            content BLOB NOT NULL,
            PRIMARY KEY (component_id, kind)
        );
        -- Where the user put the 3D model on the footprint, as JSON. Without it, the footprint's own placement counts.
        CREATE TABLE IF NOT EXISTS component_placement (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            placement TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS component_datasheet (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            content BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deleted_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL,
            description TEXT NOT NULL,
            deleted_at TEXT NOT NULL,
            data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS choices (
            list TEXT NOT NULL,
            value TEXT NOT NULL,
            UNIQUE (list, value)
        );
        CREATE TABLE IF NOT EXISTS library_items (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE
        );
        CREATE TABLE IF NOT EXISTS refill_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT UNIQUE REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            part_number TEXT UNIQUE COLLATE NOCASE,
            digikey_number TEXT,
            mouser_number TEXT,
            supplier TEXT,
            description TEXT,
            quantity INTEGER NOT NULL CHECK (quantity > 0)
        );
        CREATE TABLE IF NOT EXISTS stock_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            changed_at TEXT NOT NULL,
            delta INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            reason TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            is_undone INTEGER NOT NULL DEFAULT 0
        );
        -- Parts on a DigiKey list or in a Mouser cart that have not arrived yet.
        CREATE TABLE IF NOT EXISTS order_marks (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            quantity INTEGER NOT NULL,
            supplier TEXT NOT NULL,
            ordered_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            renewed_at REAL NOT NULL,
            expires_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_components_type ON components(component_type);
        CREATE INDEX IF NOT EXISTS idx_component_fields_component ON component_fields(component_id);
        CREATE INDEX IF NOT EXISTS idx_stock_changes_component ON stock_changes(component_id);
        """
    )
    if not has_choices:
        # Only once, so that colors the user removes stay removed.
        db.executemany("INSERT INTO choices (list, value) VALUES ('led_colors', ?)", [(color,) for color in LED_COLORS])
        db.commit()
    columns = {row['name'] for row in db.execute('PRAGMA table_info(components)')}
    if 'description' not in columns:
        # Databases from before v0.5.0: reuse the description DigiKey imports saved as a custom field.
        db.execute('BEGIN IMMEDIATE')
        db.execute("ALTER TABLE components ADD COLUMN description TEXT NOT NULL DEFAULT ''")
        db.execute(
            """UPDATE components SET description = COALESCE((
                SELECT TRIM(value) FROM component_fields
                WHERE component_id = components.id AND name = 'DigiKey Description' COLLATE NOCASE
                ORDER BY component_fields.id LIMIT 1
            ), '')"""
        )
    if 'location' not in columns:
        # Added in v0.7.0. Symbols attached before then may already hold a datasheet link.
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        db.execute('ALTER TABLE components ADD COLUMN location TEXT')
        db.execute('ALTER TABLE components ADD COLUMN datasheet_url TEXT')
        for row in db.execute("SELECT component_id, content FROM component_cad WHERE kind = 'symbol'").fetchall():
            use_symbol_datasheet(db, row['component_id'], row['content'])
    # Categories from before they had levels may use other separators.
    db.create_function('normalize_category', 1, normalize_category, deterministic=True)
    db.execute(
        """UPDATE components SET category = NULLIF(normalize_category(category), '')
        WHERE category != normalize_category(category)"""
    )
    db.execute(
        """UPDATE OR REPLACE choices SET value = normalize_category(value)
        WHERE list = 'categories' AND value != normalize_category(value)"""
    )
    db.commit()
    if 'inductance_nh' not in columns:
        add_type_columns(db)
    if 'from_link' not in {row['name'] for row in db.execute('PRAGMA table_info(component_datasheet)')}:
        # Added in v0.9.0. Whether older PDFs came from the part's link or from the user is not known.
        db.execute('ALTER TABLE component_datasheet ADD COLUMN from_link INTEGER NOT NULL DEFAULT 0')
        db.commit()
    if 'minimum_quantity' not in columns:
        # Added after v1.0.0.
        db.execute('ALTER TABLE components ADD COLUMN minimum_quantity INTEGER')
    refill_columns = {row['name'] for row in db.execute('PRAGMA table_info(refill_items)')}
    for column in ('mouser_number', 'supplier'):
        # Added after v1.0.0.
        if column not in refill_columns:
            db.execute(f'ALTER TABLE refill_items ADD COLUMN {column} TEXT')
    db.execute("INSERT OR IGNORE INTO settings (name, value) VALUES ('instance_id', ?)", (secrets.token_hex(4),))
    db.commit()


def add_type_columns(db):
    """Add the v0.8.0 columns, and drop the old rule that only allowed resistors, capacitors and others.

    SQLite cannot drop a CHECK rule, so the table is copied. Foreign keys are off meanwhile, because dropping
    the old table would otherwise delete every file and custom field that belongs to its parts.
    """
    db.execute('PRAGMA foreign_keys = OFF')
    try:
        db.execute('BEGIN IMMEDIATE')
        schema = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'components'").fetchone()[0]
        schema = re.sub(r'\s*CHECK \(component_type IN \([^)]*\)\)', '', schema)
        db.execute(re.sub(r'^CREATE TABLE "?components"?', 'CREATE TABLE components_new', schema))
        db.execute('INSERT INTO components_new SELECT * FROM components')
        db.execute('DROP TABLE components')
        db.execute('ALTER TABLE components_new RENAME TO components')
        db.execute('CREATE INDEX idx_components_type ON components(component_type)')
        for column in ('inductance_nh', 'current_a', 'led_color', 'diode_type'):
            db.execute(f'ALTER TABLE components ADD COLUMN {column} TEXT')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise sqlite3.IntegrityError('The inventory could not be upgraded.')
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute('PRAGMA foreign_keys = ON')


def get_setting(name):
    row = get_db().execute('SELECT value FROM settings WHERE name = ?', (name,)).fetchone()
    return row['value'] if row else ''


def use_symbol_datasheet(db, component_id, symbol):
    """Take the datasheet link from a KiCad symbol if the part has none yet."""
    db.execute(
        'UPDATE components SET datasheet_url = ? WHERE id = ? AND datasheet_url IS NULL',
        (kicad.symbol_datasheet(symbol) or None, component_id),
    )


def save_settings(**values):
    db = get_db()
    db.executemany('INSERT OR REPLACE INTO settings (name, value) VALUES (?, ?)', values.items())
    db.commit()
