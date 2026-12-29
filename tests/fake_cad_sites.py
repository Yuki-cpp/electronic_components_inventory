"""Stand-ins for the websites with KiCad files. Their parts are made up, in the format that the websites use."""

import gzip
import io
import json
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from made_up_cad import chip_footprint, chip_model, chip_symbol

MODEL_ID = '0123456789abcdef0123456789abcdef'
HOSTS = ('partreel.com', 'assets.partreel.com', 'jlcsearch.tscircuit.com', 'easyeda.com', 'modules.easyeda.com')


class Reply(io.BytesIO):
    def __init__(self, data, is_packed=False):
        super().__init__(gzip.compress(data) if is_packed else data)
        self.headers = Message()
        if is_packed:
            self.headers['Content-Encoding'] = 'gzip'


def easyeda_component(number='C1234', part_number='CHIP-8', maker='Example(例子)', pins=8):
    """Return a chip with legs on the left and right."""
    rows = pins // 2
    symbol = ['R~360~270~2~2~80~70~#880000~1~0~none~gge1~0~', 'E~365~275~1.5~1.5~#880000~1~0~#880000~gge2~0']
    footprint = [
        'TRACK~0.6~3~~3990 2990 4010 2990~gge3~0',
        'ARC~0.6~3~~M 3990 2997 A 3 3 0 0 1 3990 3003~~gge4~0',
        'CIRCLE~3985~3012~0.5~1~3~gge5~0~~',
        'SOLIDREGION~99~~M 3992 2990 L 4008 2990 L 4008 3010 L 3992 3010 Z~solid~gge6~~~~0',
        'SOLIDREGION~100~~M 1 1 L 2 1 L 2 2 Z~solid~gge7~~~~0',
        'HOLE~4000~3000~2~gge8~0',
    ]
    for index in range(pins):
        is_left = index < rows
        row = index if is_left else pins - 1 - index
        x, y = (350, 280 + row * 10) if is_left else (450, 280 + row * 10)
        path, turn = (f'M {x} {y} h 10', 180) if is_left else (f'M {x} {y} h -10', 0)
        symbol.append(
            f'P~show~{index % 5}~{index + 1}~{x}~{y}~{turn}~gge{index}~0^^{x}~{y}^^{path}~#880000'
            f'^^1~{x}~{y}~0~IO{index + 1}~start~~~#0000FF^^1~{x}~{y}~0~{index + 1}~end~~~#0000FF'
            f'^^0~{x}~{y}^^0~M 1 1 L 2 2'
        )
        px, py = (3988 if is_left else 4012), 2992.5 + row * 5
        footprint.append(f'PAD~OVAL~{px}~{py}~6~2~1~~{index + 1}~0~~0~pad{index}~0~~Y~0~0~0.2~{px},{py}')
    outline = {'nodeName': 'polyline', 'attrs': {'points': '3986 2990 4014 2990 4014 3010 3986 3010'}}
    attributes = {'uuid': MODEL_ID, 'c_rotation': '0,0,90', 'z': '0', 'c_origin': '4000,3000'}
    footprint.append(f'SVGNODE~{json.dumps({"attrs": attributes, "childNodes": [outline]})}')
    details = {'pre': 'U?', 'Manufacturer': maker, 'Manufacturer Part': part_number, 'package': 'SOP-8'}
    return {
        'title': part_number,
        'lcsc': {'number': number},
        'dataStr': {'head': {'x': 400, 'y': 300, 'c_para': details}, 'shape': symbol},
        'packageDetail': {
            'dataStr': {'head': {'x': 4000, 'y': 3000, 'c_para': {'package': 'SOP-8'}}, 'shape': footprint}
        },
    }


class FakeCadSites:
    """PartReel, JLCSearch and EasyEDA. Without changes, they know the part CHIP-8."""

    def __init__(self, part_number='CHIP-8', pins=8):
        names = [f'IO{number}' for number in range(1, 49)]
        cad = {
            'footprint': ('kicad_mod', chip_footprint('LQFP48')),
            'symbol': ('kicad_sym', chip_symbol('cern_chip', names)),
            'model_3d': ('step', chip_model()),
        }
        self.pages = {}
        self.parts = []
        self.asked = []
        self.failing = {}
        for part_id, name, number, kinds in (
            ('cern_chip', f'{part_number} (CERN library)', part_number, ('footprint', 'symbol', 'model_3d')),
            ('cern_chip_alt', f'{part_number} (CERN library)', part_number, ('footprint',)),
            ('antmicro_chip', part_number, part_number, ('footprint', 'symbol')),
            # Its simplified name is the same, but it is another part.
            ('other_chip', part_number.replace('-', ''), f'{part_number}-X', ('footprint',)),
        ):
            self.add_part(part_id, name, number, {kind: cad[kind] for kind in kinds})
        self.numbers = [
            {'lcsc': 1234, 'mfr': part_number, 'stock': 5},
            {'lcsc': 99, 'mfr': f'{part_number}TR', 'stock': 900},
        ]
        self.components = {'C1234': easyeda_component(part_number=part_number, pins=pins)}
        self.pages[f'modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/{MODEL_ID}'] = chip_model()

    def add_part(self, part_id, name, part_number, files):
        api = f'https://partreel.com/api/v1/parts/{part_id}.json'
        self.parts.append({'id': part_id, 'name': name, 'api': api})
        addresses = {}
        for kind, (suffix, content) in files.items():
            host = 'assets.partreel.com' if kind == 'model_3d' else 'partreel.com'
            addresses[kind] = f'https://{host}/library/{part_id}.{suffix}'
            self.pages[f'{host}/library/{part_id}.{suffix}'] = content
        part = {'id': part_id, 'mpn_pattern': part_number, 'manufacturer': 'Example', 'files': addresses}
        part |= {'license': 'CC-BY-4.0', 'verified': True, 'page': f'https://partreel.com/p/{part_id}/'}
        self.pages[f'partreel.com/api/v1/parts/{part_id}.json'] = json.dumps(part).encode()

    def __call__(self, request, timeout):
        address = urlsplit(request.full_url)
        self.asked.append(request.full_url)
        if address.hostname in self.failing:
            raise self.failing[address.hostname]
        if address.path == '/api/v1/parts.json':
            return Reply(json.dumps({'parts': self.parts}).encode(), is_packed=True)
        if address.hostname == 'jlcsearch.tscircuit.com':
            query = parse_qs(address.query)
            if address.path == '/components/list.json':
                wanted = query['search'][0]
                found = [p for p in self.numbers if wanted in p['mfr'] or wanted.upper() == f'C{p["lcsc"]}']
                return Reply(json.dumps({'components': found}).encode())
            wanted = query['q'][0]
            return Reply(json.dumps({'components': [p for p in self.numbers if wanted in p['mfr']]}).encode())
        if address.hostname == 'easyeda.com':
            component = self.components.get(address.path.split('/')[3])
            reply = {'success': True, 'result': component} if component else {'success': False, 'code': 404}
            return Reply(json.dumps(reply).encode())
        if address.hostname + address.path in self.pages:
            return Reply(self.pages[address.hostname + address.path])
        raise HTTPError(request.full_url, 404, 'Not Found', Message(), None)
