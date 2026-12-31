"""Read KiCad symbol, footprint and STEP files and merge them into one library."""

import base64
import hashlib
import io
import math
import re
import zipfile
import zlib
from pathlib import PurePosixPath

import zstandard

KINDS = ('symbol', 'footprint', 'model')
KIND_LABELS = {'symbol': 'Symbol', 'footprint': 'Footprint', 'model': '3D model'}
KINDS_BY_SUFFIX = {'.kicad_sym': 'symbol', '.kicad_mod': 'footprint', '.step': 'model', '.stp': 'model'}
MAX_DEPTH = 100
MAX_UNZIPPED = 200 * 1024 * 1024

# Embedded files are written as |base64 text|, which may span lines.
TOKEN_RE = re.compile(r'\s+|(\(|\)|"(?:[^"\\]|\\.)*"|\|[^|]*\||[^\s()"|]+)', re.DOTALL)


NUMBER = rb'\s*([-+\d.Ee]+)\s*'
STEP_POINT_RE = re.compile(
    rb"#(\d+)\s*=\s*CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(" + NUMBER + b',' + NUMBER + b',' + NUMBER + rb'\)'
)
STEP_CORNER_RE = re.compile(rb"VERTEX_POINT\s*\(\s*'[^']*'\s*,\s*#(\d+)")


class KicadError(ValueError):
    """A file that cannot be used, with a message meant for the user."""


class ChoiceNeeded(KicadError):
    """Several files or symbols fit, so the user has to pick one of the options for a form field."""

    def __init__(self, field, message, options):
        super().__init__(message)
        self.field = field
        self.options = options


# --- S-expressions: lists are Python lists, everything else stays as its original text. ---


def parse(data):
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise KicadError('it is not a text file.') from None
    root = None
    stack = []
    position = 0
    while position < len(text):
        match = TOKEN_RE.match(text, position)
        if not match:
            raise KicadError('its contents are damaged.')
        position = match.end()
        token = match.group(1)
        if token is None:
            continue
        if token == '(':
            node = []
            if stack:
                stack[-1].append(node)
            elif root is None:
                root = node
            else:
                raise KicadError('its contents are damaged.')
            stack.append(node)
            if len(stack) > MAX_DEPTH:
                raise KicadError('its contents are damaged.')
        elif not stack:
            raise KicadError('its contents are damaged.')
        elif token == ')':
            stack.pop()
        else:
            stack[-1].append(token)
    if root is None or stack:
        raise KicadError('it is empty or cut short.')
    return root


def dump(node, depth=0):
    indent = '\t' * depth
    parts = [indent, '(']
    has_children = False
    for index, item in enumerate(node):
        if isinstance(item, list):
            has_children = True
            parts.append('\n' + dump(item, depth + 1))
        else:
            parts.append(item if index == 0 else f' {item}')
    parts.append(f'\n{indent})' if has_children else ')')
    return ''.join(parts)


def quote(text):
    escaped = text.replace('\\', '\\\\').replace('"', '\\"').replace('\r', '').replace('\n', '\\n')
    return f'"{escaped}"'


def unquote(token):
    if token.startswith('"'):
        return re.sub(r'\\(.)', lambda match: '\n' if match.group(1) == 'n' else match.group(1), token[1:-1])
    return token


def children(node, tag):
    return [item for item in node if isinstance(item, list) and item and item[0] == tag]


def name_of(node):
    if len(node) < 2 or isinstance(node[1], list):
        raise KicadError('its contents are damaged.')
    return unquote(node[1])


def safe_name(text):
    """Return text without characters KiCad or Windows reject in library and file names."""
    return re.sub(r'[\\/:"<>|?*{}$%\s]+', '_', text).strip('_.') or 'part'


# --- Reading uploads ---


def read_symbol(data, wanted=''):
    """Return a library holding only the wanted symbol, with anything it inherits filled in."""
    root = parse(data)
    if root[:1] != ['kicad_symbol_lib']:
        raise KicadError('it is not a KiCad symbol library (KiCad 6 or newer).')
    symbols = {name_of(symbol): symbol for symbol in children(root, 'symbol')}
    if not symbols:
        raise KicadError('it holds no symbols.')
    matches = [name for name in symbols if name.casefold() == wanted.casefold()]
    if len(symbols) > 1 and not matches:
        raise ChoiceNeeded(
            'symbol_name',
            f'That library holds {len(symbols)} symbols. Choose the one for this part.',
            sorted(symbols, key=str.casefold),
        )
    name = matches[0] if matches else next(iter(symbols))
    header = [item for item in root[1:] if not (isinstance(item, list) and item[:1] == ['symbol'])]
    return dump(['kicad_symbol_lib', *header, flatten_symbol(symbols, name)]).encode() + b'\n'


def symbol_datasheet(data):
    """Return the datasheet link in a stored symbol, or '' if it holds none."""
    for symbol in children(parse(data), 'symbol'):
        for item in children(symbol, 'property'):
            if len(item) > 2 and name_of(item) == 'Datasheet' and re.match(r'https?://', unquote(item[2])):
                return unquote(item[2])
    return ''


def suffix_of(filename):
    return PurePosixPath(filename).suffix.lower()


def unzip(filename, data):
    """Return the KiCad and STEP files in a zip. Vendors add files for other tools, which are skipped."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [
                entry
                for entry in archive.infolist()
                if suffix_of(entry.filename) in KINDS_BY_SUFFIX and '__MACOSX' not in entry.filename
            ]
            if sum(entry.file_size for entry in entries) > MAX_UNZIPPED:
                raise KicadError('it is too large once unzipped.')
            files = [(entry.filename, archive.read(entry)) for entry in entries]
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error):
        raise KicadError('the zip is damaged, or protected by a password.') from None
    if not files:
        raise KicadError('it holds no KiCad (.kicad_sym, .kicad_mod) or STEP files.')
    return files


def zip_names(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return archive.namelist()
    except zipfile.BadZipFile:
        return []


def select_files(uploads, choices):
    """Pick one file of each kind from [(filename, data)], looking inside zips.

    Return {kind: (filename, data)}. choices holds the user's answers to earlier ChoiceNeeded errors.
    """
    found = {kind: {} for kind in KINDS}
    for filename, data in uploads:
        if suffix_of(filename) == '.zip':
            try:
                files = unzip(filename, data)
            except KicadError as error:
                raise KicadError(f'{filename}: {error}') from None
        elif suffix_of(filename) in KINDS_BY_SUFFIX:
            files = [(filename, data)]
        else:
            raise KicadError(f'{filename}: use a .kicad_sym, .kicad_mod, .step, .stp, .zip or .pdf file.')
        # Sorted, so that a newer KiCADv6 folder wins over KiCADv5 when both hold the same file.
        for path, content in sorted(files):
            found[KINDS_BY_SUFFIX[suffix_of(path)]][PurePosixPath(path).name] = content

    # Ultra Librarian adds -L and -M density variants next to the standard footprint.
    footprints = found['footprint']
    stems = {PurePosixPath(name).stem for name in footprints}
    standard = [
        name
        for name in footprints
        if not (re.search(r'-[LM]$', PurePosixPath(name).stem) and PurePosixPath(name).stem[:-2] in stems)
    ]
    found['footprint'] = {name: footprints[name] for name in standard}

    selected = {}
    for kind in ('footprint', 'model', 'symbol'):
        options = found[kind]
        name = choices.get(f'{kind}_file', '')
        if name not in options:
            name = next(iter(options), None)
            if len(options) > 1:
                twins = [
                    option
                    for option in options
                    if 'footprint' in selected
                    and kind == 'model'
                    and PurePosixPath(option).stem == PurePosixPath(selected['footprint'][0]).stem
                ]
                if len(twins) != 1:
                    label = KIND_LABELS[kind][0].lower() + KIND_LABELS[kind][1:]
                    raise ChoiceNeeded(
                        f'{kind}_file',
                        f'There are {len(options)} {label} files. Choose the one for this part.',
                        sorted(options, key=str.casefold),
                    )
                name = twins[0]
        if name:
            selected[kind] = (name, options[name])
    return selected


def flatten_symbol(symbols, name, seen=()):
    """Merge a derived symbol with its parent so that it can live in another library."""
    symbol = symbols.get(name)
    if symbol is None or name in seen:
        raise KicadError(f'the symbol it is based on, "{name}", is missing.')
    extends = children(symbol, 'extends')
    if not extends:
        return symbol
    merged = list(flatten_symbol(symbols, name_of(extends[0]), (*seen, name)))
    for item in symbol[2:]:
        if item is extends[0]:
            continue
        is_property = item[:1] == ['property']
        for index, existing in enumerate(merged[2:], start=2):
            if existing[0] == item[0] and (not is_property or existing[1] == item[1]):
                merged[index] = item
                break
        else:
            merged.insert(2, item)
    return rename_symbol(merged, name)


def rename_symbol(symbol, name):
    renamed = [symbol[0], quote(name)]
    for item in symbol[2:]:
        if item[:1] == ['symbol']:
            # Units are named after their symbol: NAME_<unit>_<style>.
            unit = re.search(r'_\d+_\d+$', name_of(item))
            if not unit:
                raise KicadError('its contents are damaged.')
            item = [item[0], quote(name + unit.group(0)), *item[2:]]
        renamed.append(item)
    return renamed


def read_footprint(data):
    root = parse(data)
    if root[:1] not in (['footprint'], ['module']):
        raise KicadError('it is not a KiCad footprint.')
    name_of(root)
    return data


def read_model(data):
    if not data[:200].lstrip().startswith(b'ISO-10303-21'):
        raise KicadError('it is not a STEP file.')
    return data


def read_file(kind, data, wanted=''):
    if kind == 'symbol':
        return read_symbol(data, wanted)
    return read_footprint(data) if kind == 'footprint' else read_model(data)


# --- Merging ---


def build_library(name, parts):
    """Return a zip with NAME.kicad_sym and NAME.pretty made from the parts' files.

    Each part is {'id', 'description', 'files': {kind: (filename, data)}}, and has a 'placement' if the user chose one.
    """
    footprints = {}
    symbols = []
    symbol_names = set()
    versions = []
    for part in parts:
        files = part['files']
        try:
            footprint_name = None
            if 'footprint' in files:
                footprint_name = add_footprint(footprints, part, files['footprint'][1], files.get('model'))
            if 'symbol' in files:
                root = parse(files['symbol'][1])
                versions += [name_of(version) for version in children(root, 'version')]
                symbol_name = unique_name(safe_name(part['id']), symbol_names)
                link = f'{name}:{footprint_name}' if footprint_name else None
                symbols.append(finish_symbol(children(root, 'symbol')[0], symbol_name, link, part))
        except KicadError as error:
            raise KicadError(f'{part["id"]}: {error}') from error

    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        if symbols:
            # KiCad reads older syntax by the file's version, so the oldest one is safe for all of them.
            version = min(versions, key=int, default='20211014')
            library = ['kicad_symbol_lib', ['version', version], ['generator', '"component_inventory"'], *symbols]
            archive.writestr(f'{name}.kicad_sym', dump(library) + '\n')
        for footprint_name, text in footprints.items():
            archive.writestr(f'{name}.pretty/{footprint_name}.kicad_mod', text)
    return output.getvalue()


def unique_name(base, taken):
    """Return base, numbered if needed. Names differing only in case clash on Windows."""
    name = base
    number = 2
    while name.casefold() in taken:
        name = f'{base}_{number}'
        number += 1
    taken.add(name.casefold())
    return name


def finish_symbol(symbol, name, footprint_link, part):
    old_name = name_of(symbol)
    symbol = [list(item) if item[:1] == ['property'] else item for item in rename_symbol(symbol, name)[2:]]
    properties = {name_of(item): item for item in symbol if item[:1] == ['property']}

    def set_property(key, value):
        if key in properties:
            properties[key][2] = quote(value)
            return
        last = max((index for index, item in enumerate(symbol) if item[:1] == ['property']), default=-1)
        symbol.insert(
            last + 1,
            [
                'property',
                quote(key),
                quote(value),
                ['at', '0', '0', '0'],
                ['effects', ['font', ['size', '1.27', '1.27']], ['hide', 'yes']],
            ],
        )

    if 'Value' in properties and unquote(properties['Value'][2]) == old_name:
        set_property('Value', part['id'])
    if footprint_link:
        set_property('Footprint', footprint_link)
    if part.get('datasheet_url'):
        set_property('Datasheet', part['datasheet_url'])
    if part['description']:
        set_property('ki_description' if 'ki_description' in properties else 'Description', part['description'])
    return ['symbol', quote(name), *symbol]


def add_footprint(footprints, part, data, model):
    """Add a part's footprint, sharing it with parts that use the very same one. Return its name."""
    root = parse(data)
    base = safe_name(name_of(root).rsplit(':', 1)[-1])
    if model:
        root = embed_model(root, *model, part.get('placement'))

    def render(name):
        return dump([root[0], quote(name), *root[2:]]) + '\n'

    taken = {name.casefold(): name for name in footprints}
    for candidate in (base, f'{base}_{safe_name(part["id"])}'):
        existing = taken.get(candidate.casefold())
        if existing is None:
            footprints[candidate] = render(candidate)
            return candidate
        if footprints[existing] == render(existing):
            return existing
    name = unique_name(candidate, set(taken))
    footprints[name] = render(name)
    return name


def step_corners(step):
    """Return the corners of a STEP model as (x, y, z)."""
    points = {match[1]: match.groups()[1:] for match in STEP_POINT_RE.finditer(step)}
    try:
        return [tuple(map(float, points[key])) for key in STEP_CORNER_RE.findall(step) if key in points]
    except ValueError:
        return []


def stands_on_y(step):
    """Tell whether a STEP model uses Y as "up", as many SnapMagic models do. KiCad uses Z.

    Such a model rests on Y = 0 and is centred on both X and Z. A Z-up one rests on Z = 0 instead.
    """
    corners = step_corners(step)
    if not corners:
        return False
    axes = zip(*corners, strict=True)
    (x_low, x_high), (y_low, y_high), (z_low, z_high) = [(min(axis), max(axis)) for axis in axes]

    def is_centred(low, high):
        return high > low and abs(low + high) <= 0.05 * (high - low)

    return (
        y_high > 0 and abs(y_low) <= 0.02 * (y_high - y_low) and is_centred(x_low, x_high) and is_centred(z_low, z_high)
    )


def find_model(footprint, filename):
    """Return the index of the model that belongs to a file, or None if the footprint has no model."""
    models = [index for index, item in enumerate(footprint) if isinstance(item, list) and item[:1] == ['model']]

    def points_to_file(index):
        return re.split(r'[\\/]', name_of(footprint[index]))[-1].casefold() == filename.casefold()

    return next((index for index in models if points_to_file(index)), models[0] if models else None)


def read_placement(footprint, filename, data):
    """Return where a model belongs on a footprint: {'offset', 'scale', 'rotate'}, each for X, Y and Z.

    Offsets are in millimeters. Without a footprint, or if it does not say, the model stands upright in the middle.
    """
    index = find_model(footprint, filename) if footprint else None
    if index is None:
        rotate = [-90.0 if stands_on_y(data) else 0.0, 0.0, 0.0]
        return {'offset': [0.0, 0.0, 0.0], 'scale': [1.0, 1.0, 1.0], 'rotate': rotate}

    def read(tag, default):
        for item in children(footprint[index], tag):
            for xyz in children(item, 'xyz'):
                try:
                    values = [float(value) for value in xyz[1:4]]
                except (TypeError, ValueError):
                    continue
                if len(values) == 3 and all(map(math.isfinite, values)):
                    return values
        return default

    # Before KiCad 5, offsets were in inches and had another name.
    old = [value * 25.4 for value in read('at', [0.0, 0.0, 0.0])]
    return {'offset': read('offset', old), 'scale': read('scale', [1.0] * 3), 'rotate': read('rotate', [0.0] * 3)}


def check_placement(form):
    """Return a placement that the user or a file gives as numbers, or raise KicadError."""
    placement = {}
    for tag, low, high, problem in (
        ('offset', -1000, 1000, 'The position must be between -1000 and 1000 mm.'),
        ('scale', 0.0001, 10_000, 'The scale must be between 0.0001 and 10,000.'),
        ('rotate', -360, 360, 'The rotation must be between -360 and 360 degrees.'),
    ):
        values = form.get(tag) if isinstance(form, dict) else None
        is_valid = isinstance(values, list) and len(values) == 3
        # Python counts True as a number.
        if not is_valid or not all(
            type(value) in (int, float) and math.isfinite(value) and low <= value <= high for value in values
        ):
            raise KicadError(problem)
        placement[tag] = [float(value) for value in values]
    return placement


def write_placement(placement):
    return [
        [tag, ['xyz', *(f'{round(value, 6) + 0:.10g}' for value in placement[tag])]]
        for tag in ('offset', 'scale', 'rotate')
    ]


def embed_model(footprint, filename, data, placement=None):
    """Store the STEP file inside the footprint (KiCad 9 and newer), so no file path can break.

    The model goes where the footprint has it, unless the user chose a placement.
    """
    index = find_model(footprint, filename)
    placement = placement or (read_placement(footprint, filename, data) if index is None else None)
    model = ['model', quote(f'kicad-embed://{safe_name(filename)}')]
    if index is not None:
        kept = footprint[index][2:]
        if placement:
            kept = [item for item in kept if item[:1] not in (['at'], ['offset'], ['scale'], ['rotate'])]
        model += kept
    if placement:
        model += write_placement(placement)
    filename = safe_name(filename)
    packed = base64.b64encode(zstandard.ZstdCompressor(level=10).compress(data)).decode()
    entry = [
        'file',
        ['name', quote(filename)],
        ['type', 'model'],
        ['data', f'|{packed}|'],
        # KiCad checks SHA-256 when the checksum is 64 lowercase hex digits.
        ['checksum', quote(hashlib.sha256(data).hexdigest())],
    ]
    others = [
        file
        for group in children(footprint, 'embedded_files')
        for file in children(group, 'file')
        if [name_of(name) for name in children(file, 'name')] != [filename]
    ]
    result = list(footprint)
    if index is None:
        result.append(model)
    else:
        result[index] = model
    result = [item for item in result if not (isinstance(item, list) and item[:1] == ['embedded_files'])]
    result.append(['embedded_files', *others, entry])
    return result
