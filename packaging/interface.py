"""Building the interface in web/ into the Python package, for the downloads and for wheels."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / 'web'
STATIC = ROOT / 'src' / 'component_inventory' / 'static'
# The build writes this file last.
RESULT = STATIC / 'licenses.txt'
SOURCES = ('src', 'public', 'scripts', 'index.html', 'package-lock.json', 'vite.config.ts')


def is_current():
    if not RESULT.is_file():
        return False
    built = RESULT.stat().st_mtime
    paths = [WEB / name for name in SOURCES]
    files = [file for path in paths for file in (path.rglob('*') if path.is_dir() else [path]) if file.is_file()]
    return all(file.stat().st_mtime <= built for file in files)


def build():
    if is_current():
        return
    npm = shutil.which('npm')
    if not npm:
        raise SystemExit('Building the interface needs Node.js 22.12 or newer, from https://nodejs.org.')
    for command in (['ci', '--no-audit', '--no-fund'], ['run', 'build']):
        subprocess.run([npm, *command], cwd=WEB, check=True)
