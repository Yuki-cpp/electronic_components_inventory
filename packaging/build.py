"""Build the program for the system this runs on, as one archive in dist/.

Run it with: uv run --python 3.12.16 --managed-python --group build python packaging/build.py
"""

import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from importlib import metadata
from pathlib import Path

import interface

from component_inventory import __version__

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / 'build'
DIST = ROOT / 'dist'
NAME = 'component-inventory'
IS_WINDOWS = sys.platform == 'win32'
# Python brings its own OpenSSL, so an old Python would ship known security problems.
OLDEST_PYTHON = (3, 12, 16)


def main():
    if sys.version_info < OLDEST_PYTHON:
        raise SystemExit(
            f'Build with Python {".".join(map(str, OLDEST_PYTHON))} or newer, not {platform.python_version()}.'
        )
    system = 'windows' if IS_WINDOWS else sys.platform
    machine = {'amd64': 'x64', 'x86_64': 'x64', 'aarch64': 'arm64'}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    folder = BUILD / f'{NAME}-{__version__}-{system}-{machine}'
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    DIST.mkdir(exist_ok=True)

    interface.build()
    run_pyinstaller(folder)
    shutil.copy(ROOT / 'LICENSE', folder / 'LICENSE.txt')
    (folder / 'THIRD-PARTY-LICENSES.txt').write_text(third_party_licenses(), encoding='utf-8')
    if not IS_WINDOWS:
        for path in (ROOT / 'packaging' / 'linux').iterdir():
            shutil.copy(path, folder)
        shutil.copy(ROOT / 'src' / 'component_inventory' / 'static' / 'icon.svg', folder / f'{NAME}.svg')
    print(pack(folder))


def run_pyinstaller(folder):
    package = ROOT / 'src' / 'component_inventory'
    entry = BUILD / 'start.py'
    entry.write_text('from component_inventory.__main__ import main\n\nmain()\n', encoding='utf-8')
    subprocess.run(
        [
            *(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--log-level=WARN', '--onefile', '--console'),
            *(f'--name={NAME}', f'--distpath={folder}', f'--workpath={BUILD / "work"}', f'--specpath={BUILD}'),
            f'--add-data={package / "static"}:component_inventory/static',
            str(entry),
        ],
        check=True,
    )


def third_party_licenses():
    """Return the license texts of Python, its system libraries, the interface and every other library inside."""
    texts = [f'Python {platform.python_version()}\n\n{python_license()}']
    for path in sorted((ROOT / 'packaging' / 'licenses').glob('*.txt')):
        texts.append(f'{path.stem} (comes with Python)\n\n{path.read_text(encoding="utf-8").strip()}')
    libraries = interface.RESULT.read_text(encoding='utf-8').strip()
    texts.append(f'The interface: its font and libraries\n\n{libraries}')
    for name in sorted(runtime_dependencies(NAME)):
        library = metadata.distribution(name)
        files = [
            path for path in library.files or [] if path.name.upper().startswith(('LICENSE', 'LICENCE', 'COPYING'))
        ]
        if not files:
            raise SystemExit(f'No license text found for {name}.')
        content = '\n\n'.join(path.read_text(encoding='utf-8').strip() for path in files)
        texts.append(f'{library.name} {library.version}\n\n{content}')
    return f'\n\n{"=" * 80}\n\n'.join(texts) + '\n'


def python_license():
    for folder in (Path(sys.base_prefix), Path(sys.base_prefix) / 'lib' / f'python3.{sys.version_info.minor}'):
        for name in ('LICENSE.txt', 'LICENSE'):
            if (folder / name).is_file():
                return (folder / name).read_text(encoding='utf-8').strip()
    raise SystemExit('No license text found for Python.')


def runtime_dependencies(name, found=None):
    """Return the names of the installed libraries a package needs, directly or through another one."""
    from packaging.requirements import Requirement

    found = set() if found is None else found
    for line in metadata.requires(name) or []:
        requirement = Requirement(line)
        wanted = not requirement.marker or requirement.marker.evaluate({'extra': ''})
        if wanted and requirement.name.lower() not in found:
            found.add(requirement.name.lower())
            runtime_dependencies(requirement.name, found)
    return found


def pack(folder):
    if IS_WINDOWS:
        archive = DIST / f'{folder.name}.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as output:
            for path in sorted(folder.iterdir()):
                output.write(path, f'{folder.name}/{path.name}')
        return archive

    def mark_programs(entry):
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = ''
        is_program = entry.isdir() or Path(entry.name).name in (NAME, 'install.sh', 'uninstall.sh')
        entry.mode = 0o755 if is_program else 0o644
        return entry

    archive = DIST / f'{folder.name}.tar.gz'
    with tarfile.open(archive, 'w:gz') as output:
        output.add(folder, folder.name, filter=mark_programs)
    return archive


if __name__ == '__main__':
    main()
