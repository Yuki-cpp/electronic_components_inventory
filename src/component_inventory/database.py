"""The SQLite database: connection, tables and upgrades from older versions."""

import re
import secrets
import sqlite3
from contextlib import closing
from functools import cache

from flask import current_app, g

from . import __version__, kicad
from .categories import normalize_category
from .specs import LED_COLORS

# Raise this when older versions of the app could no longer use the inventory. They then refuse to, and damage nothing.
DATABASE_FORMAT = 1
# Which version of the app used the inventory last.
VERSION_SETTING = 'app_version'
# Set once the rails that parts made before the user could choose them were cleaned up. Until then, an upgrade is due,
# so that a backup is made before anything is deleted.
RAILS_CLEANED_SETTING = 'unchosen_rails_dropped'
# The source of files that the user added without saying where they are from.
MY_FILES = 'My files'
CAD_TABLES = {
    'component_cad': """CREATE TABLE component_cad (
        component_id TEXT NOT NULL,
        source TEXT NOT NULL COLLATE NOCASE,
        kind TEXT NOT NULL CHECK (kind IN ('symbol', 'footprint', 'model')),
        filename TEXT NOT NULL,
        content BLOB NOT NULL,
        PRIMARY KEY (component_id, source, kind),
        FOREIGN KEY (component_id, source) REFERENCES cad_sources ON DELETE CASCADE ON UPDATE CASCADE
    )""",
    # Where the user put the 3D model on the footprint, as JSON. Without it, the footprint's own placement counts.
    'component_placement': """CREATE TABLE component_placement (
        component_id TEXT NOT NULL,
        source TEXT NOT NULL COLLATE NOCASE,
        placement TEXT NOT NULL,
        PRIMARY KEY (component_id, source),
        FOREIGN KEY (component_id, source) REFERENCES cad_sources ON DELETE CASCADE ON UPDATE CASCADE
    )""",
    # What was changed about the pins of a symbol, which stays as it is. old_name is what the symbol calls the pin, so
    # that a change never ends up on another pin of a new symbol. What is NULL was not changed, functions is a JSON
    # list, and agent names the agent that filled in agent_fields, such as 'name functions', until the user has
    # checked them.
    'symbol_pins': """CREATE TABLE symbol_pins (
        component_id TEXT NOT NULL,
        source TEXT NOT NULL COLLATE NOCASE,
        pin TEXT NOT NULL,
        old_name TEXT NOT NULL,
        name TEXT,
        type TEXT,
        functions TEXT,
        agent TEXT NOT NULL DEFAULT '',
        agent_fields TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (component_id, source, pin),
        FOREIGN KEY (component_id, source) REFERENCES cad_sources ON DELETE CASCADE ON UPDATE CASCADE
    )""",
}


class NewerInventoryError(Exception):
    """The inventory was changed by a newer version of the app in a way that this one does not know."""


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def get_db():
    if 'db' not in g:
        g.db = connect(current_app.config['DATABASE'])
    return g.db


def close_db(_error=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def describe_tables(db):
    """Return the names of the columns of each table."""
    tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()]
    return {
        table: {row['name'] for row in db.execute('SELECT name FROM pragma_table_info(?)', (table,))}
        for table in tables
    }


@cache
def current_tables():
    with closing(connect(':memory:')) as db:
        init_db(db)
        return describe_tables(db)


def check_format(db):
    if db.execute('PRAGMA user_version').fetchone()[0] > DATABASE_FORMAT:
        raise NewerInventoryError


def needs_upgrade(db):
    """Tell whether another version of the app used this inventory last, or one with other tables."""
    check_format(db)
    tables = describe_tables(db)
    if 'components' not in tables:
        return False
    if any(columns - tables.get(table, set()) for table, columns in current_tables().items()):
        return True
    if db.execute('SELECT 1 FROM settings WHERE name = ?', (RAILS_CLEANED_SETTING,)).fetchone() is None:
        return True
    row = db.execute('SELECT value FROM settings WHERE name = ?', (VERSION_SETTING,)).fetchone()
    return row is None or row['value'] != __version__


def init_db(db):
    """Create the tables, or upgrade those of an older version."""
    check_format(db)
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
        -- A part can have KiCad files from several sources. They stay together, and one source is in use.
        CREATE TABLE IF NOT EXISTS cad_sources (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            source TEXT NOT NULL COLLATE NOCASE,
            is_used INTEGER NOT NULL DEFAULT 0,
            is_fetched INTEGER NOT NULL DEFAULT 0,
            details TEXT NOT NULL DEFAULT '',
            license TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (component_id, source)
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
        -- The lines of the orders that were imported, each with the change of the stock that it made.
        CREATE TABLE IF NOT EXISTS imported_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            change_id INTEGER NOT NULL REFERENCES stock_changes(id) ON DELETE CASCADE,
            supplier TEXT NOT NULL,
            order_number TEXT NOT NULL,
            -- Mouser has two numbers for an order.
            other_number TEXT NOT NULL DEFAULT '',
            part_number TEXT NOT NULL COLLATE NOCASE,
            supplier_part_number TEXT NOT NULL COLLATE NOCASE,
            quantity INTEGER NOT NULL
        );
        -- Parts on a DigiKey list or in a Mouser cart that have not arrived yet.
        CREATE TABLE IF NOT EXISTS order_marks (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            quantity INTEGER NOT NULL,
            supplier TEXT NOT NULL,
            ordered_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            links TEXT NOT NULL DEFAULT '[]',
            changed_at TEXT NOT NULL,
            deleted_at TEXT
        );
        -- The parts for one unit. One that is not in the inventory, or no longer, only has its number and description.
        CREATE TABLE IF NOT EXISTS project_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            component_id TEXT REFERENCES components(id) ON DELETE SET NULL ON UPDATE CASCADE,
            part_number TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            -- Another project that is used as a part of this one.
            module_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
            -- What this project sets for the parameters of the part's profile, as JSON.
            params TEXT NOT NULL DEFAULT '{}'
        );
        -- What a project gives when another one uses it as a power source, with the names of part_values.
        CREATE TABLE IF NOT EXISTS project_values (
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (project_id, name)
        );
        -- A photo has the type of its picture. Any other file has none.
        CREATE TABLE IF NOT EXISTS project_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            photo_type TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL,
            content BLOB NOT NULL
        );
        -- Where the user put the parts on a board in the 3D tray, as JSON: the board, the pieces and typed sizes.
        CREATE TABLE IF NOT EXISTS project_trays (
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            layout TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS project_builds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            built_at TEXT NOT NULL,
            units INTEGER NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            is_undone INTEGER NOT NULL DEFAULT 0
        );
        -- What a build took from the stock, and the entry in the part's stock history.
        CREATE TABLE IF NOT EXISTS build_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            build_id INTEGER NOT NULL REFERENCES project_builds(id) ON DELETE CASCADE,
            component_id TEXT REFERENCES components(id) ON DELETE SET NULL ON UPDATE CASCADE,
            part_number TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            change_id INTEGER NOT NULL
        );
        -- What supplies a project: its sources, which nothing feeds, and the regulators behind them. One that a part
        -- makes follows the datasheet values of the part, except for the columns that the user typed.
        CREATE TABLE IF NOT EXISTS project_rails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            -- source, linear, switching or passthrough
            kind TEXT NOT NULL,
            fed_by INTEGER REFERENCES project_rails(id) ON DELETE CASCADE,
            voltage_v TEXT NOT NULL,
            max_current_a TEXT,
            efficiency_percent TEXT,
            own_current_a TEXT,
            battery_mah TEXT,
            usable_percent TEXT,
            line_id INTEGER REFERENCES project_parts(id) ON DELETE SET NULL,
            typed TEXT NOT NULL DEFAULT '',
            -- Which output of the part makes it. The first one has none.
            output_key TEXT NOT NULL DEFAULT '',
            -- How long its trace and its cable are, to work out their size.
            trace_mm TEXT,
            cable_mm TEXT,
            -- Where the user put it in the block diagram, which only draws it while no part makes it.
            diagram_x INTEGER,
            diagram_y INTEGER
        );
        -- What counts for the size of all traces and cables of a project. The options are in conductors.py.
        CREATE TABLE IF NOT EXISTS project_conductors (
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            rise_c TEXT NOT NULL,
            copper_oz TEXT NOT NULL,
            max_loss_percent TEXT NOT NULL,
            standard TEXT NOT NULL,
            cable_use TEXT NOT NULL
        );
        -- The outputs that the user chose, of parts whose outputs only make a rail when they are chosen.
        CREATE TABLE IF NOT EXISTS project_rails_on (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            output_key TEXT NOT NULL,
            PRIMARY KEY (line_id, output_key)
        );
        -- What one piece of a part draws, and from which rail.
        CREATE TABLE IF NOT EXISTS project_loads (
            line_id INTEGER PRIMARY KEY REFERENCES project_parts(id) ON DELETE CASCADE,
            rail_id INTEGER REFERENCES project_rails(id) ON DELETE SET NULL,
            current_a TEXT,
            sleep_current_a TEXT,
            active_percent TEXT,
            -- The user deleted the rail that the part would make.
            no_rail INTEGER NOT NULL DEFAULT 0
        );
        -- What the datasheet of a part says, for the calculators. An agent that filled it in is named, and until the
        -- user has checked it, it is not certain.
        CREATE TABLE IF NOT EXISTS part_values (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            name TEXT NOT NULL,
            value TEXT NOT NULL,
            agent TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            page INTEGER,
            is_checked INTEGER NOT NULL DEFAULT 1,
            changed_at TEXT NOT NULL,
            PRIMARY KEY (component_id, name)
        );
        -- The parts that a part needs around it, such as the capacitors of a regulator. They have a value or a range of
        -- values, or they are one part of the inventory, or they only have a name.
        CREATE TABLE IF NOT EXISTS part_companions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            type TEXT NOT NULL,
            value TEXT,
            highest TEXT,
            rating TEXT,
            part_id TEXT REFERENCES components(id) ON DELETE SET NULL ON UPDATE CASCADE,
            name TEXT NOT NULL DEFAULT '',
            purpose TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            agent TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            page INTEGER,
            is_checked INTEGER NOT NULL DEFAULT 1,
            -- Only needed when this formula is true, such as inputs.VIN.voltage > 12.
            condition TEXT NOT NULL DEFAULT '',
            -- The value worked out in each project, instead of value and highest.
            formula TEXT NOT NULL DEFAULT '',
            tolerance_percent TEXT,
            -- How to choose it when the datasheet leaves that to the design, such as a capacitor that depends on
            -- the regulator.
            note TEXT NOT NULL DEFAULT ''
        );
        -- The pins of a part as its datasheet lists them, one row for each pin number: its name, its electrical type
        -- as KiCad calls it, what else it can be (a JSON list), its I/O structure, such as FT for 5 V tolerant, and a
        -- note. They do not depend on a KiCad symbol. agent names the agent that filled a row in until the user has
        -- checked it.
        CREATE TABLE IF NOT EXISTS part_pins (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            pin TEXT NOT NULL,
            position INTEGER NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            type TEXT NOT NULL DEFAULT '',
            functions TEXT NOT NULL DEFAULT '[]',
            structure TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            agent TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            page INTEGER,
            is_checked INTEGER NOT NULL DEFAULT 1,
            changed_at TEXT NOT NULL,
            PRIMARY KEY (component_id, pin)
        );
        -- What a part needs and gives in projects, as JSON: its inputs, outputs, parameters and script. A part without
        -- one has the profile that its datasheet values stand for.
        CREATE TABLE IF NOT EXISTS part_profiles (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            profile TEXT NOT NULL,
            agent TEXT NOT NULL DEFAULT '',
            is_checked INTEGER NOT NULL DEFAULT 1,
            changed_at TEXT NOT NULL
        );
        -- The same for a project that other projects use as a part.
        CREATE TABLE IF NOT EXISTS project_profiles (
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            profile TEXT NOT NULL,
            agent TEXT NOT NULL DEFAULT '',
            changed_at TEXT NOT NULL
        );
        -- The inputs of a part beyond its first, which is in project_loads: their rail, and what one piece draws there,
        -- if the user typed it rather than taking it from the profile.
        CREATE TABLE IF NOT EXISTS project_inputs (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            input_key TEXT NOT NULL,
            rail_id INTEGER REFERENCES project_rails(id) ON DELETE SET NULL,
            current_a TEXT,
            sleep_current_a TEXT,
            active_percent TEXT,
            PRIMARY KEY (line_id, input_key)
        );
        -- The outputs of a part beyond its first whose rail the user deleted, so that it is not made again.
        CREATE TABLE IF NOT EXISTS project_rails_off (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            output_key TEXT NOT NULL,
            PRIMARY KEY (line_id, output_key)
        );
        -- The parts that a project needs around it when another project uses it, like part_companions.
        CREATE TABLE IF NOT EXISTS project_companions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            type TEXT NOT NULL,
            value TEXT,
            highest TEXT,
            rating TEXT,
            part_id TEXT REFERENCES components(id) ON DELETE SET NULL ON UPDATE CASCADE,
            name TEXT NOT NULL DEFAULT '',
            purpose TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            condition TEXT NOT NULL DEFAULT '',
            formula TEXT NOT NULL DEFAULT '',
            tolerance_percent TEXT,
            note TEXT NOT NULL DEFAULT '',
            agent TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            page INTEGER,
            is_checked INTEGER NOT NULL DEFAULT 1
        );
        -- The companions that a project does without. The key is the ID of the companion, or for one that a script
        -- adds, its type and purpose.
        CREATE TABLE IF NOT EXISTS skipped_companions (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            companion_key TEXT NOT NULL,
            PRIMARY KEY (line_id, companion_key)
        );
        -- The line of a project that the user says is a companion, where the app cannot tell by itself.
        CREATE TABLE IF NOT EXISTS covered_companions (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            companion_key TEXT NOT NULL,
            covered_by INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            PRIMARY KEY (line_id, companion_key)
        );
        -- The parts of a project that talk to each other: an I2C or SPI bus, a UART or single signals.
        CREATE TABLE IF NOT EXISTS project_connections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            -- i2c, spi, uart or other
            kind TEXT NOT NULL,
            speed_khz INTEGER
        );
        -- The chips on a connection. Each piece of a line of the project is on it by itself, from 1.
        CREATE TABLE IF NOT EXISTS connection_parts (
            connection_id INTEGER NOT NULL REFERENCES project_connections(id) ON DELETE CASCADE,
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            piece INTEGER NOT NULL DEFAULT 1,
            role TEXT NOT NULL,
            -- The I2C address that the user chose, such as 0x68.
            address TEXT NOT NULL DEFAULT '',
            -- The voltage of its signals, if the user typed one, and otherwise the input whose rail sets it.
            voltage_v TEXT,
            input_key TEXT NOT NULL DEFAULT '',
            -- The level shifter or multiplexer between it and the others, and its channel there.
            through_id INTEGER REFERENCES project_parts(id) ON DELETE SET NULL,
            channel INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (connection_id, line_id, piece)
        );
        -- The resistors that pull up an I2C bus, on the side of the controller or behind a shifter or multiplexer.
        CREATE TABLE IF NOT EXISTS connection_pullups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            connection_id INTEGER NOT NULL REFERENCES project_connections(id) ON DELETE CASCADE,
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            through_id INTEGER REFERENCES project_parts(id) ON DELETE CASCADE,
            channel INTEGER NOT NULL DEFAULT 0
        );
        -- What the pins of a chip do in a project. Each piece of a line has a plan of its own, and pin_name is what the
        -- symbol called the pin at that time. A pin with several rows is used more than once.
        CREATE TABLE IF NOT EXISTS project_pins (
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            piece INTEGER NOT NULL,
            pin TEXT NOT NULL,
            pin_name TEXT NOT NULL DEFAULT '',
            function TEXT NOT NULL COLLATE NOCASE,
            PRIMARY KEY (line_id, piece, pin, function)
        );
        -- Words that group parts across categories, such as "audio" or "for the robot".
        CREATE TABLE IF NOT EXISTS part_tags (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            tag TEXT NOT NULL COLLATE NOCASE,
            PRIMARY KEY (component_id, tag)
        );
        -- Photos and other files of a part, such as a picture of its bag or an application note.
        CREATE TABLE IF NOT EXISTS part_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            filename TEXT NOT NULL,
            photo_type TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL,
            content BLOB NOT NULL
        );
        -- The blocks of a project's diagram, such as its power supply or its sensors, and where they are drawn.
        CREATE TABLE IF NOT EXISTS project_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            x INTEGER NOT NULL,
            y INTEGER NOT NULL
        );
        -- How many pieces of a line are in a block. The other pieces are in other blocks, or in none.
        CREATE TABLE IF NOT EXISTS block_parts (
            block_id INTEGER NOT NULL REFERENCES project_blocks(id) ON DELETE CASCADE,
            line_id INTEGER NOT NULL REFERENCES project_parts(id) ON DELETE CASCADE,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            PRIMARY KEY (block_id, line_id)
        );
        -- What the user drew between two blocks before it is known which chips it joins.
        CREATE TABLE IF NOT EXISTS block_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_block INTEGER NOT NULL REFERENCES project_blocks(id) ON DELETE CASCADE,
            to_block INTEGER NOT NULL REFERENCES project_blocks(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            renewed_at REAL NOT NULL,
            expires_at REAL NOT NULL
        );
        -- The AI agents that may use the inventory, each with a key of its own.
        CREATE TABLE IF NOT EXISTS agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            key_hash TEXT NOT NULL UNIQUE,
            can_change_stock INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            used_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_components_type ON components(component_type);
        CREATE INDEX IF NOT EXISTS idx_component_fields_component ON component_fields(component_id);
        CREATE INDEX IF NOT EXISTS idx_stock_changes_component ON stock_changes(component_id);
        CREATE INDEX IF NOT EXISTS idx_imported_lines_component ON imported_lines(component_id);
        CREATE INDEX IF NOT EXISTS idx_imported_lines_change ON imported_lines(change_id);
        CREATE INDEX IF NOT EXISTS idx_project_parts_project ON project_parts(project_id);
        CREATE INDEX IF NOT EXISTS idx_project_parts_component ON project_parts(component_id);
        CREATE INDEX IF NOT EXISTS idx_project_files_project ON project_files(project_id);
        CREATE INDEX IF NOT EXISTS idx_project_builds_project ON project_builds(project_id);
        CREATE INDEX IF NOT EXISTS idx_project_rails_project ON project_rails(project_id);
        CREATE INDEX IF NOT EXISTS idx_part_companions_component ON part_companions(component_id);
        CREATE INDEX IF NOT EXISTS idx_part_companions_part ON part_companions(part_id);
        CREATE INDEX IF NOT EXISTS idx_build_parts_build ON build_parts(build_id);
        CREATE INDEX IF NOT EXISTS idx_build_parts_component ON build_parts(component_id);
        CREATE INDEX IF NOT EXISTS idx_project_inputs_rail ON project_inputs(rail_id);
        CREATE INDEX IF NOT EXISTS idx_project_companions_project ON project_companions(project_id);
        CREATE INDEX IF NOT EXISTS idx_project_connections_project ON project_connections(project_id);
        CREATE INDEX IF NOT EXISTS idx_connection_parts_line ON connection_parts(line_id);
        CREATE INDEX IF NOT EXISTS idx_connection_pullups_connection ON connection_pullups(connection_id);
        CREATE INDEX IF NOT EXISTS idx_project_blocks_project ON project_blocks(project_id);
        CREATE INDEX IF NOT EXISTS idx_block_parts_line ON block_parts(line_id);
        CREATE INDEX IF NOT EXISTS idx_block_links_from ON block_links(from_block);
        CREATE INDEX IF NOT EXISTS idx_block_links_to ON block_links(to_block);
        CREATE INDEX IF NOT EXISTS idx_part_tags_tag ON part_tags(tag);
        CREATE INDEX IF NOT EXISTS idx_part_files_component ON part_files(component_id);
        """
    )
    for statement in CAD_TABLES.values():
        db.execute(statement.replace('CREATE TABLE', 'CREATE TABLE IF NOT EXISTS', 1))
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
    for column in ('is_favorite', 'needs_review'):
        # Added after v2.0.0.
        if column not in columns:
            db.execute(f'ALTER TABLE components ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0')
    refill_columns = {row['name'] for row in db.execute('PRAGMA table_info(refill_items)')}
    for column in ('mouser_number', 'supplier'):
        # Added after v1.0.0.
        if column not in refill_columns:
            db.execute(f'ALTER TABLE refill_items ADD COLUMN {column} TEXT')
    for table, column, definition in (
        # Added after the first projects, but before any release.
        ('project_parts', 'module_id', 'INTEGER REFERENCES projects(id) ON DELETE SET NULL'),
        ('project_rails', 'line_id', 'INTEGER REFERENCES project_parts(id) ON DELETE SET NULL'),
        ('project_rails', 'typed', "TEXT NOT NULL DEFAULT ''"),
        ('project_loads', 'no_rail', 'INTEGER NOT NULL DEFAULT 0'),
        # Added after v1.1.0, for the profiles of parts.
        ('project_parts', 'params', "TEXT NOT NULL DEFAULT '{}'"),
        ('project_rails', 'output_key', "TEXT NOT NULL DEFAULT ''"),
        ('part_companions', 'condition', "TEXT NOT NULL DEFAULT ''"),
        ('part_companions', 'formula', "TEXT NOT NULL DEFAULT ''"),
        ('part_companions', 'tolerance_percent', 'TEXT'),
        ('part_companions', 'note', "TEXT NOT NULL DEFAULT ''"),
        ('project_companions', 'note', "TEXT NOT NULL DEFAULT ''"),
        # Added after v2.0.0.
        ('project_rails', 'trace_mm', 'TEXT'),
        ('project_rails', 'cable_mm', 'TEXT'),
        ('project_rails', 'diagram_x', 'INTEGER'),
        ('project_rails', 'diagram_y', 'INTEGER'),
    ):
        if column not in {row['name'] for row in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
    db.commit()
    allow_other_rails(db)
    drop_unchosen_rails(db)
    if 'source' not in {row['name'] for row in db.execute('PRAGMA table_info(component_cad)')}:
        add_cad_sources(db)
    db.execute("INSERT OR IGNORE INTO settings (name, value) VALUES ('instance_id', ?)", (secrets.token_hex(4),))
    db.execute('INSERT OR REPLACE INTO settings (name, value) VALUES (?, ?)', (VERSION_SETTING, __version__))
    db.execute(f'PRAGMA user_version = {DATABASE_FORMAT}')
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


def allow_other_rails(db):
    """Drop the rule of v1.1.0 that only allowed three kinds of rails. As for the parts, that takes a copy."""
    schema = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'project_rails'").fetchone()[0]
    without = re.sub(r'\s*CHECK \(kind IN \([^)]*\)\)', '', schema)
    if without == schema:
        return
    db.execute('PRAGMA foreign_keys = OFF')
    try:
        db.execute('BEGIN IMMEDIATE')
        # Other tables name this one, and a rail names the one that feeds it. Both stay right, because the copy gets
        # the old name back.
        db.execute(re.sub(r'^CREATE TABLE "?project_rails"?', 'CREATE TABLE project_rails_new', without))
        db.execute('INSERT INTO project_rails_new SELECT * FROM project_rails')
        db.execute('DROP TABLE project_rails')
        db.execute('ALTER TABLE project_rails_new RENAME TO project_rails')
        # Dropping the old table took its index with it.
        db.execute('CREATE INDEX IF NOT EXISTS idx_project_rails_project ON project_rails(project_id)')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise sqlite3.IntegrityError('The inventory could not be upgraded.')
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute('PRAGMA foreign_keys = ON')


def drop_unchosen_rails(db):
    """Delete the rails that a part with several outputs made before the user had a choice, unless they are in use or
    were changed. power_sources.py does the same whenever a project changes, so nothing else is lost here.

    It runs once, when needs_upgrade has made a backup first.
    """
    if db.execute('SELECT 1 FROM settings WHERE name = ?', (RAILS_CLEANED_SETTING,)).fetchone():
        return
    db.execute(
        """DELETE FROM project_rails WHERE line_id IS NOT NULL AND kind != 'source' AND typed = ''
        AND (SELECT COUNT(*) FROM project_rails AS others
            WHERE others.line_id = project_rails.line_id AND others.kind != 'source') > 1
        AND NOT EXISTS (SELECT 1 FROM project_rails_on AS chosen
            WHERE chosen.line_id = project_rails.line_id AND chosen.output_key = project_rails.output_key)
        AND NOT EXISTS (SELECT 1 FROM project_rails AS fed WHERE fed.fed_by = project_rails.id)
        AND NOT EXISTS (SELECT 1 FROM project_loads WHERE rail_id = project_rails.id)
        AND NOT EXISTS (SELECT 1 FROM project_inputs WHERE rail_id = project_rails.id)"""
    )
    db.execute("INSERT OR REPLACE INTO settings (name, value) VALUES (?, '1')", (RAILS_CLEANED_SETTING,))
    db.commit()


def add_cad_sources(db):
    """Upgrade from v1.1.0, where a part had one symbol, one footprint and one 3D model."""
    db.commit()
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute(
            'INSERT INTO cad_sources (component_id, source, is_used) '
            'SELECT DISTINCT component_id, ?, 1 FROM component_cad',
            (MY_FILES,),
        )
        for table, columns in (('component_cad', 'kind, filename, content'), ('component_placement', 'placement')):
            schema = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[
                0
            ]
            if 'source' in schema:
                continue
            db.execute(f'ALTER TABLE {table} RENAME TO old_{table}')
            db.execute(CAD_TABLES[table])
            db.execute(
                f"""INSERT INTO {table} (component_id, source, {columns}) SELECT component_id, ?, {columns}
                FROM old_{table} WHERE component_id IN (SELECT component_id FROM cad_sources)""",
                (MY_FILES,),
            )
            db.execute(f'DROP TABLE old_{table}')
        db.commit()
    except BaseException:
        db.rollback()
        raise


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
