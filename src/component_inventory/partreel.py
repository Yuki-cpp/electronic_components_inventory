"""PartReel, an open registry of KiCad files: https://partreel.com/api/

Much of it comes from the libraries of others, such as CERN and Antmicro. Those differ in style, so each is a source.
"""

import re
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from . import kicad
from .web import SupplierError, fetch, fetch_json

NAME = 'PartReel'
LIST_URL = 'https://partreel.com/api/v1/parts.json'
# The list takes a while to load, and rarely changes.
LIST_AGE = 24 * 60 * 60
MAX_LIST = 60 * 1024 * 1024
MAX_FILE = 30 * 1024 * 1024
MAX_CANDIDATES = 8
MAX_SHARED = 30
# The libraries whose parts PartReel includes, by how the IDs of these parts start.
COLLECTIONS = {'cern': 'CERN', 'antmicro': 'Antmicro', 'sparkfun': 'SparkFun', 'ai03': 'ai03'}
FILES = {'symbol': ('symbol', '.kicad_sym'), 'footprint': ('footprint', '.kicad_mod'), 'model': ('model_3d', '.step')}


def new_list():
    return {'lock': Lock(), 'loaded': None, 'parts': {}}


def find_files(part_number, known):
    """Return the KiCad files that PartReel has for exactly this part number, one source for each library.

    known keeps PartReel's list of parts between searches.
    """
    found = {}
    for address in find_candidates(part_number, known):
        part = fetch_json(address, NAME)
        # The list does not say for which part number the files are.
        if part is None or str(part.get('mpn_pattern', '')).strip().casefold() != part_number.casefold():
            continue
        collection = COLLECTIONS.get(str(part.get('id', '')).partition('_')[0])
        source = f'{NAME}: {collection}' if collection else NAME
        if source in found:
            continue
        files = download_files(part)
        if files:
            found[source] = {
                'source': source,
                'files': files,
                'details': ', '.join(
                    [str(part[key]) for key in ('manufacturer',) if part.get(key)]
                    + ['not checked by PartReel'] * (part.get('verified') is not True)
                ),
                'license': str(part.get('license') or ''),
                'url': own_address(part.get('page')) or 'https://partreel.com/',
            }
    return list(found.values())


def find_candidates(part_number, known):
    """Return the addresses of the parts whose name could mean this part number."""
    with known['lock']:
        if known['loaded'] is None or monotonic() - known['loaded'] > LIST_AGE:
            reply = fetch_json(LIST_URL, NAME, MAX_LIST)
            known.update(parts=read_list(reply), loaded=monotonic())
        return known['parts'].get(simplify(part_number), [])[:MAX_CANDIDATES]


def read_list(reply):
    """Return {simplified name: [address]}."""
    entries = reply.get('parts') if reply else None
    if not isinstance(entries, list) or not entries:
        raise SupplierError(f'{NAME} sent an unexpected reply.')
    parts = {}
    for entry in entries:
        address = own_address(entry.get('api')) if isinstance(entry, dict) else ''
        if not address:
            continue
        name, part_id = str(entry.get('name', '')), str(entry.get('id', ''))
        # The number is the whole name, or in brackets after or before something else, as in "JST XH 4-pin (B4B-XH-A)".
        # Or the first word, as in "HLK-LD2410C 24GHz mmWave Presence Radar".
        names = [name, *name.split()[:1], re.sub(r'\s*\([^()]*\)$', '', name), part_id, part_id.partition('_')[2]]
        for group in re.findall(r'\(([^()]*)\)', name):
            names += [group, *group.split(',')]
        for key in {simplify(name) for name in names} - {''}:
            parts.setdefault(key, []).append(address)
    # A key of many parts is a general word, and no part number.
    parts = {key: addresses for key, addresses in parts.items() if len(addresses) <= MAX_SHARED}
    # The plain ID comes before variants of the same part, such as "..._alt".
    return {key: sorted(addresses, key=len) for key, addresses in parts.items()}


def simplify(name):
    return re.sub(r'[^a-z0-9]', '', name.casefold())


def own_address(value):
    """Return an address if it is on PartReel's own website, or ''."""
    try:
        address = urlsplit(value if isinstance(value, str) else '')
    except ValueError:
        return ''
    host = address.hostname or ''
    return value if address.scheme == 'https' and (host == 'partreel.com' or host.endswith('.partreel.com')) else ''


def download_files(part):
    addresses = part.get('files')
    files = {}
    for kind, (key, suffix) in FILES.items():
        address = own_address(addresses.get(key)) if isinstance(addresses, dict) else ''
        data = fetch(address, NAME, MAX_FILE, timeout=60) if address else None
        if data is None:
            continue
        try:
            content = kicad.read_file(kind, data, str(part.get('id', '')))
        except kicad.KicadError as error:
            raise SupplierError(f'{NAME} has a {kicad.KIND_LABELS[kind]} that cannot be used: {error}') from None
        files[kind] = (kicad.safe_name(str(part.get('mpn_pattern'))) + suffix, content)
    # A 3D model alone has nothing to stand on.
    return files if files.keys() - {'model'} else {}
