"""Spotting KiCad files that the user downloaded with a browser."""

import zipfile
from pathlib import Path

from flask import current_app

from . import kicad

MAX_CAD_UPLOAD = 60 * 1024 * 1024


def find_kicad_zips(since=0):
    """Return the zips in the Downloads folder that hold KiCad or STEP files, newest first."""
    found = []
    try:
        paths = list(Path(current_app.config['DOWNLOADS']).glob('*.zip'))
    except OSError:
        return []
    for path in paths:
        try:
            details = path.stat()
            # A browser may give the file the date it had on the website, so its creation counts as well.
            saved = max(details.st_mtime, details.st_ctime)
            if saved < since or details.st_size > MAX_CAD_UPLOAD:
                continue
            with zipfile.ZipFile(path) as archive:
                if any(kicad.suffix_of(name) in kicad.KINDS_BY_SUFFIX for name in archive.namelist()):
                    found.append((saved, path))
        except (OSError, zipfile.BadZipFile):
            # Not finished downloading, or not a real zip.
            continue
    return [path for _saved, path in sorted(found, reverse=True)]
