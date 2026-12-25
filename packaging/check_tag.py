"""Stop with an error if a release's tag does not match the version of the app.

Run it with: python packaging/check_tag.py v1.0.0
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from component_inventory import __version__  # noqa: E402


def main():
    tag = sys.argv[1]
    if tag != f'v{__version__}':
        raise SystemExit(f'The release has the tag {tag}, but the app has version {__version__}. Use v{__version__}.')


if __name__ == '__main__':
    main()
