"""Where the inventory is kept on each system."""

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from platformdirs import user_data_dir

DATABASE_NAME = 'inventory-v2.sqlite3'
# What the first builds used. It is only read, so that they keep working.
OLD_DATABASE_NAME = 'inventory.sqlite3'


def data_folder():
    """Return the user's data folder, such as AppData\\Local on Windows or ~/.local/share on Linux."""
    return Path(os.environ.get('COMPONENT_INVENTORY_DATA') or user_data_dir('component-inventory', appauthor=False))


def find_old_database(folder, is_own_folder=True):
    """Return the inventory of an older version, if there is one: in the data folder, or next to the program."""
    places = [folder / OLD_DATABASE_NAME]
    if is_own_folder and getattr(sys, 'frozen', False):
        # Versions before 1.0 kept it there.
        places.append(Path(sys.executable).parent / 'instance' / OLD_DATABASE_NAME)
    return next((path for path in places if path.is_file()), None)


def carry_over(old_database, folder):
    """Copy an older version's inventory for this version to use. The original stays as it was.

    A sqlite3.Error says that it could not be read.
    """
    target = folder / DATABASE_NAME
    if old_database is None or target.exists():
        return False
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Copying under another name first means that an interrupted copy is never mistaken for the inventory.
    unfinished = target.with_suffix('.partial')
    unfinished.unlink(missing_ok=True)
    # SQLite's own copy also works while an older version is still open. Read-only, so that nothing can change there.
    with (
        closing(sqlite3.connect(f'{old_database.resolve().as_uri()}?mode=ro', uri=True)) as source,
        closing(sqlite3.connect(unfinished)) as copy,
    ):
        source.backup(copy)
        copy.execute('CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        # DigiKey replaces this at every use. Using it here would sign the older version out.
        copy.execute("DELETE FROM settings WHERE name = 'digikey_refresh_token'")
        copy.execute("INSERT OR REPLACE INTO settings VALUES ('copied_from', ?)", (str(old_database),))
        copy.commit()
    unfinished.replace(target)
    return True
