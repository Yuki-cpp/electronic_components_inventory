"""EasyEDA's library, which has drawings for most parts that LCSC sells.

EasyEDA has no documented way to ask for them, so this uses what its own editor uses, and can stop working. It finds
parts by LCSC's numbers. JLCSearch, by tscircuit, knows which number a part has: https://jlcsearch.tscircuit.com/
"""

import re
from contextlib import suppress
from urllib.parse import urlencode

from . import easyeda_convert, kicad
from .web import SupplierError, fetch, fetch_json

NAME = 'EasyEDA'
SEARCH_NAME = 'JLCSearch'
SEARCH_URL = 'https://jlcsearch.tscircuit.com/api/search?'
COMPONENT_URL = 'https://easyeda.com/api/products/{}/components?version=6.4.19.5'
MODEL_URL = 'https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{}'
PAGE_URL = 'https://www.lcsc.com/product-detail/{}.html'
MAX_MODEL = 40 * 1024 * 1024
# Several companies can sell a part under the same number.
MAX_CANDIDATES = 3


def find_files(part_number, lcsc_number='', manufacturer=''):
    """Return EasyEDA's files for exactly this part number as a list with one source, or an empty list."""
    numbers = [lcsc_number] if re.fullmatch(r'C\d+', lcsc_number) else find_lcsc_numbers(part_number)
    found = [
        (number, component) for number in numbers for component in [load_component(number)] if component is not None
    ]
    if not found:
        return []
    if manufacturer:
        # The first word, because each website writes the rest of the name in its own way.
        maker = manufacturer.split()[0].casefold()
        found.sort(key=lambda item: maker not in details_of(item[1]).get('Manufacturer', '').casefold())
    number, component = found[0]
    return [convert(number, component, part_number)]


def find_lcsc_numbers(part_number):
    """Return LCSC's numbers for exactly this part number, those with the most in stock first."""
    reply = fetch_json(SEARCH_URL + urlencode({'q': part_number, 'limit': 100}), SEARCH_NAME)
    parts = reply.get('components') if reply else None
    if not isinstance(parts, list):
        raise SupplierError(f'{SEARCH_NAME} sent an unexpected reply.')
    matches = [
        part
        for part in parts
        if isinstance(part, dict)
        and str(part.get('mfr', '')).strip().casefold() == part_number.casefold()
        and re.fullmatch(r'\d+', str(part.get('lcsc', '')))
    ]
    matches.sort(key=lambda part: part['stock'] if isinstance(part.get('stock'), int) else 0, reverse=True)
    return list(dict.fromkeys(f'C{part["lcsc"]}' for part in matches))[:MAX_CANDIDATES]


def load_component(number):
    reply = fetch_json(COMPONENT_URL.format(number), NAME)
    component = reply.get('result') if reply and reply.get('success') else None
    return component if isinstance(component, dict) and component.get('packageDetail') else None


def details_of(component):
    try:
        return easyeda_convert.about(component['dataStr'])
    except (KeyError, TypeError, AttributeError):
        return {}


def maker_of(component):
    # The name in Chinese follows in brackets.
    return re.sub(r'\s*\([^()]*\)$', '', details_of(component).get('Manufacturer', ''))


def convert(number, component, part_number):
    files = {}
    try:
        units, package = easyeda_convert.read_component(component)
        step, model = load_model(package)
        files['footprint'] = easyeda_convert.convert_footprint(package, model)
    except kicad.KicadError as error:
        raise SupplierError(f'The files from {NAME} cannot be used: {error}') from None
    if step:
        files['model'] = step
    # A few parts have no symbol. The footprint is still of use.
    with suppress(kicad.KicadError):
        files['symbol'] = easyeda_convert.convert_symbol(part_number, units)
    name = kicad.safe_name(part_number)
    suffixes = {'symbol': '.kicad_sym', 'footprint': '.kicad_mod', 'model': '.step'}
    details = details_of(component)
    maker = maker_of(component)
    return {
        'source': NAME,
        'files': {kind: (name + suffixes[kind], content) for kind, content in files.items()},
        'details': ', '.join(text for text in (maker, details.get('package', ''), f'LCSC {number}') if text),
        'license': '',
        'url': PAGE_URL.format(number),
    }


def load_model(package):
    """Return the STEP file, and its name and placement for the footprint, or nothing twice."""
    where = easyeda_convert.find_model(package)
    if where is None:
        return None, None
    step = fetch(MODEL_URL.format(where['id']), NAME, MAX_MODEL, timeout=60)
    if step is None:
        return None, None
    try:
        kicad.read_model(step)
    except kicad.KicadError:
        return None, None
    corners = kicad.step_corners(step)
    if not corners:
        return step, None
    low, high = (tuple(pick(axis) for axis in zip(*corners, strict=True)) for pick in (min, max))
    return step, ('model.step', easyeda_convert.place_model(where, low, high))
