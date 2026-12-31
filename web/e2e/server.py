"""The real app with made-up parts, and with stand-ins instead of DigiKey, Mouser and JLCSearch.

It is for the browser tests, for screenshots and for working on the interface. It never contacts a website, and its
inventory is a new temporary one each time. Run it with: uv run python web/e2e/server.py [port]
"""

import io
import json
import sys
import tempfile
import threading
import zipfile
from ipaddress import IPv4Network
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))

from fake_cad_sites import HOSTS, FakeCadSites  # noqa: E402
from fake_digikey import FakeDigiKey, product  # noqa: E402
from fake_mouser import ORDER_KEY, SEARCH_KEY, FakeMouser, part  # noqa: E402
from made_up_cad import chip_footprint, chip_model, chip_symbol  # noqa: E402
from test_digikey_import import SAMPLE_ORDER_TEXT, make_pdf  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from component_inventory import auth, network, web  # noqa: E402
from component_inventory.app import HEADER, create_app  # noqa: E402
from component_inventory.database import get_db, save_settings  # noqa: E402
from component_inventory.part_data import read_companion, replace_agent_companions, save_agent_values  # noqa: E402
from component_inventory.parts import get_component  # noqa: E402
from component_inventory.server import WebServer  # noqa: E402

PASSWORD = 'made-up password'
# A computer with two connections. Both addresses lead back to this computer.
OWN_NETWORKS = [
    network.OwnNetwork('127.0.0.2', IPv4Network('192.168.1.0/24'), 'Wi-Fi'),
    network.OwnNetwork('127.0.0.3', IPv4Network('172.30.128.0/20'), 'vEthernet (WSL)'),
]
R = {'component_type': 'Resistors', 'tolerance_percent': '1', 'power_w': '0.1', 'size_code': '0603'}
C = {'component_type': 'Capacitors', 'capacitance_unit': 'nF', 'capacitor_type': 'X7R', 'tolerance_percent': '10'}
L = {'component_type': 'Inductors', 'inductance_unit': 'uH', 'tolerance_percent': '20'}
D = {'component_type': 'Diodes'}
CHIP = 'Resistors - Chip Resistor - Surface Mount'
CERAMIC = 'Capacitors - Ceramic Capacitors'
ICS = 'Integrated Circuits'
PARTS = [
    dict(R, id='RC0603FR-0710KL', description='RES 10K OHM 1% 1/10W 0603', resistance_ohm='10k', quantity=480),
    dict(R, id='RC0603FR-071KL', description='RES 1K OHM 1% 1/10W 0603', resistance_ohm='1k', quantity=36),
    dict(R, id='RC0603FR-074K7L', description='RES 4.7K OHM 1% 1/10W 0603', resistance_ohm='4.7k', quantity=212),
    dict(R, id='RC0402FR-07100RL', description='RES 100 OHM 1% 1/16W 0402', resistance_ohm='100', quantity=0),
    dict(R, id='RC0805FR-07220RL', description='RES 220 OHM 1% 1/8W 0805', resistance_ohm='220', quantity=95),
    dict(R, id='RC0402FR-0710KL', description='RES 10K OHM 1% 1/16W 0402', resistance_ohm='10k', quantity=100),
    dict(C, id='GRM155R71H104KE14D', description='CAP CER 0.1UF 50V X7R 0402', capacitance='100', voltage_v='50'),
    dict(C, id='CL10B105KA8NNNC', description='CAP CER 1UF 25V X7R 0603', capacitance='1000', voltage_v='25'),
    dict(C, id='CL21A106KAYNNNE', description='CAP CER 10UF 25V X5R 0805', capacitance='10000', voltage_v='25'),
    dict(L, id='NRS5020T100MMGJ', description='FIXED IND 10UH 1.2A 0805', inductance='10', current_a='1.2'),
    {'component_type': 'LEDs', 'id': 'LTST-C191KRKT', 'description': 'LED RED CLEAR 0603 SMD', 'led_color': 'Red'},
    {'component_type': 'LEDs', 'id': 'LTST-C191KGKT', 'description': 'LED GREEN CLEAR 0603 SMD', 'led_color': 'Green'},
    dict(D, id='SS14', description='DIODE SCHOTTKY 40V 1A SMA', diode_type='Schottky', voltage_v='40', current_a='1'),
    dict(D, id='1N4007', description='DIODE GEN PURP 1000V 1A DO41', diode_type='Rectifier', voltage_v='1000'),
    dict(D, id='BZT52C5V1', description='DIODE ZENER 5.1V 500MW SOD123', diode_type='Zener', voltage_v='5.1'),
    {'id': 'STM32F103C8T6', 'description': 'IC MCU 32BIT 64KB FLASH 48LQFP', 'category': f'{ICS} - Microcontrollers'},
    {'id': 'ATMEGA328P-AU', 'description': 'IC MCU 8BIT 32KB FLASH 32TQFP', 'category': f'{ICS} - Microcontrollers'},
    {'id': 'MCP2551-I/SN', 'description': 'IC TRANSCEIVER HALF 1/1 8SOIC', 'category': f'{ICS} - Drivers, Receivers'},
    {'id': 'AMS1117-3.3', 'description': 'IC REG LINEAR 3.3V 1A SOT223', 'category': f'{ICS} - Regulators - Linear'},
    {'id': 'USB4105-GF-A', 'description': 'CONN RCPT USB2.0 TYPE-C 24POS', 'category': 'Connectors - USB'},
]
SIZES = {'CAP CER 0.1UF': '0402', 'CAP CER 1UF': '0603', 'CAP CER 10UF': '0805', 'FIXED IND': '0805', 'LED': '0603'}
SIZES |= {
    'RES 100 ': '0402',
    'RES 220 ': '0805',
    'RES 10K OHM 1% 1/16W': '0402',
    'DIODE SCHOTTKY': 'SMA',
    'DIODE GEN': 'DO-41',
    'DIODE ZENER': 'SOD-123',
}
STOCK = {'STM32F103C8T6': 3}
MINIMUMS = {'RC0603FR-071KL': 50, 'RC0402FR-07100RL': 100, 'STM32F103C8T6': 5}
# The name and details of each project, and its parts: number, quantity, note, and whether it is in the inventory.
PROJECTS = [
    (
        'Desk lamp',
        {'description': 'A dimmable lamp with a knob', 'status': 'done'},
        [('LTST-C191KGKT', 2, '', True), ('RC0805FR-07220RL', 2, '', True)],
    ),
    (
        'CAN bus logger',
        {
            'description': 'Records the messages of a car on an SD card',
            'status': 'building',
            'notes': 'Runs from the 12 V socket.\nLeave room for a second connector.',
            'links': [{'title': 'How CAN works', 'url': 'https://example.com/can'}],
        },
        [
            ('STM32F103C8T6', 1, 'U1', True),
            ('MCP2551-I/SN', 1, 'U2', True),
            ('AMS1117-3.3', 1, 'U3', True),
            ('RC0402FR-0710KL', 4, 'R1–R4', True),
            ('RC0603FR-071KL', 20, 'R5–R24', True),
            ('GRM155R71H104KE14D', 8, 'Beside each chip', True),
            ('SD card socket', 1, 'J2', False),
        ],
    ),
]
# What an agent and the user filled in from datasheets.
AGENT = 'Claude Code'
LED_VALUES = [
    {'name': 'forward_v', 'value': '2 V', 'source': 'Electrical characteristics, typical', 'page': '4'},
    {'name': 'current_a', 'value': '20 mA', 'source': 'Electrical characteristics', 'page': '4'},
    {'name': 'max_current_a', 'value': '30 mA', 'source': 'Absolute maximum ratings', 'page': '3'},
]
CHIP_COMPANIONS = [
    ('Capacitors', '100nF', '', 5, 'Decoupling, one at each VDD pin and at VBAT', 'Power supply scheme'),
    ('Capacitors', '4.7uF', '10uF', 1, 'Shared by the VDD pins', 'Power supply scheme'),
    ('Capacitors', '1uF', '', 1, 'At VDDA', 'Power supply scheme'),
    ('Resistors', '10k', '', 1, 'Holds BOOT0 low', 'Boot configuration'),
    ('Others', '', '8 MHz crystal', 1, 'Main clock, between OSC_IN and OSC_OUT', 'High-speed external clock'),
]
FOOTPRINT = b'(footprint "Demo" (version 20241229) (layer "F.Cu") (pad "1" smd rect (at 0 0) (size 1 1)))'
FONT = '(effects (font (size 1.27 1.27)))'
SYMBOL = (
    f'(kicad_symbol_lib (version 20241209) (generator "demo") (symbol "Demo"'
    f' (property "Reference" "U" (at 0 0 0) {FONT})'
    f' (property "Value" "Demo" (at 0 0 0) {FONT}) (symbol "Demo_1_1" (pin passive line (at 0 0 0) (length 2.54)'
    f' (name "~" {FONT}) (number "1" {FONT})))))'
).encode()
STEP = b'ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;\n'
PORTS = [f'P{port}{number}' for port in 'ABC' for number in range(16)]
CHIP_NAMES = ['VBAT', 'PC13', 'PC14', 'PC15', 'OSC_IN', 'OSC_OUT', '~{RESET}', 'VSSA', 'VDDA', *PORTS][:48]
CHIP_ALTERNATES = {
    'PA2': ['USART2_TX', 'ADC1_IN2', 'TIM2_CH3'],
    'PA3': ['USART2_RX', 'ADC1_IN3', 'TIM2_CH4'],
    'PA5': ['SPI1_SCK', 'ADC1_IN5'],
    'PA6': ['SPI1_MISO', 'ADC1_IN6', 'TIM3_CH1'],
    'PA7': ['SPI1_MOSI', 'ADC1_IN7', 'TIM3_CH2'],
    'PA9': ['USART1_TX', 'TIM1_CH2'],
    'PA10': ['USART1_RX', 'TIM1_CH3'],
    'PA11': ['CAN_RX', 'USB_DM', 'TIM1_CH4'],
    'PA12': ['CAN_TX', 'USB_DP'],
    'PB6': ['I2C1_SCL', 'USART1_TX', 'TIM4_CH1'],
    'PB7': ['I2C1_SDA', 'USART1_RX', 'TIM4_CH2'],
    'PB8': ['I2C1_SCL', 'CAN_RX', 'TIM4_CH3'],
    'PB9': ['I2C1_SDA', 'CAN_TX', 'TIM4_CH4'],
}
CHIP_FILES = [
    ('LQFP48.kicad_sym', chip_symbol('STM32F103C8T6', CHIP_NAMES, CHIP_ALTERNATES)),
    ('LQFP48.kicad_mod', chip_footprint('LQFP48')),
    ('LQFP48.step', chip_model()),
]
# It starts like a STEP file, but breaks off.
BROKEN_STEP = chip_model()[:3000]
PDF = (
    b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Count 1/Kids[3 0 R]>>endobj '
    b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF'
)


def details(item, cheap=0.012):
    """Return the part as DigiKey would describe it."""
    parameters = {'Resistance': '10 kOhms', 'Tolerance': '±1%', 'Power (Watts)': '0.1W, 1/10W'}
    parameters['Package / Case'] = '0603 (1608 Metric)'
    return product(
        item['id'],
        prices=((1, round(cheap * 8, 4)), (100, cheap)),
        Manufacturer={'Name': 'Example Inc.'},
        Description={'ProductDescription': item['description']},
        DatasheetUrl=f'https://example.com/{item["id"].replace("/", "_")}.pdf',
        Parameters=[{'ParameterText': name, 'ValueText': value} for name, value in parameters.items()],
    )


class FakeInternet:
    """Answers for DigiKey, Mouser, the websites with KiCad files and every datasheet link."""

    def __init__(self):
        self.urlopen = web.urlopen
        self.cad_sites = FakeCadSites('ATMEGA328P-AU', pins=32)
        described = {'package': '0603', 'category': 'Resistors', 'subcategory': 'Chip Resistor - Surface Mount'}
        described['description'] = (
            '-55℃~+155℃ 10kΩ 100mW 75V Thick Film Resistor ±1% 0603 Chip Resistor - Surface Mount ROHS'
        )
        self.cad_sites.numbers += [
            {'lcsc': 25804, 'mfr': 'NEW-10K-0603', 'stock': 7, **described},
            {'lcsc': 2480, 'mfr': 'SS14', 'stock': 7},
        ]
        new = {'id': 'NEW-10K-0603', 'description': 'RES 10K OHM 1% 1/10W 0603'}
        items = [*PARTS, new]
        self.digikey = FakeDigiKey(
            *(details(item, 0.01 + index / 500) for index, item in enumerate(items)),
            search={
                'Products': [details(new), details(PARTS[0])],
                'ProductsCount': 2,
                'FilterOptions': {
                    'ParametricFilters': [
                        {
                            'ParameterName': name,
                            'ParameterId': number,
                            'FilterValues': [{'ValueId': text, 'ValueName': text} for text in texts],
                        }
                        for name, number, texts in (
                            ('Resistance', 1, ('10 kOhms', '100 Ohms', '1 kOhms', '4.7 kOhms', '220 Ohms')),
                            ('Package / Case', 2, ('0402 (1005 Metric)', '0603 (1608 Metric)', '0805 (2012 Metric)')),
                        )
                    ]
                },
            },
        )
        # Like DigiKey, it knows a part by either number.
        self.digikey.products = {
            name.replace('/', '%2F'): item
            for number, item in self.digikey.products.items()
            for name in (number, f'{number}-CUT-ND')
        }
        line = {'MouserPartNumber': '999-NEW-10K-0603', 'ManufacturerName': 'Example Inc.'}
        line |= {'ManufacturerPartNumber': new['id'], 'PartDescription': new['description']}
        known = {'MouserPartNumber': '999-SS14', 'ManufacturerName': 'Example Inc.', 'ManufacturerPartNumber': 'SS14'}
        known |= {'PartDescription': 'DIODE SCHOTTKY 40V 1A SMA'}
        orders = {'271000001': [{'Quantity': 100, 'ProductInfo': line}, {'Quantity': 25, 'ProductInfo': known}]}
        self.mouser = FakeMouser(
            *(
                part(item['id'], prices=((1, '$0.10'), (100, f'${0.02 - index / 1500:.4f}')))
                for index, item in enumerate(items)
            ),
            orders=orders,
        )

    def __call__(self, request, timeout):
        host = urlsplit(request.full_url).hostname
        if host == 'example.com':
            return io.BytesIO(PDF)
        if host in HOSTS:
            return self.cad_sites(request, timeout)
        if host == '127.0.0.1':
            # A device that a browser test plays, for the Find button.
            return self.urlopen(request, timeout=timeout)
        return {'api.digikey.com': self.digikey, 'api.mouser.com': self.mouser}[host](request, timeout)


def fill(app):
    """Add the parts through the API, like the interface does."""
    client = app.test_client()
    with app.app_context():
        # Not signed in with the real password, because checking one is slow on purpose.
        now = auth.time()
        db = auth.get_db()
        db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (auth.hash_token('fill'), now, now + 600))
        db.commit()
        client.set_cookie(auth.cookie_name(), 'fill', domain='localhost')

    def call(method, path, **options):
        reply = client.open(f'/api/{path}', method=method, headers={HEADER: '1'}, **options)
        assert reply.status_code < 300, reply.get_data(as_text=True)
        return reply.get_json()

    for index, item in enumerate(PARTS):
        size = next((size for start, size in SIZES.items() if item['description'].startswith(start)), None)
        data = {
            'component_type': 'Others',
            'quantity': STOCK.get(item['id'], 12 + index * 7),
            'location': f'Drawer {"ABC"[index % 3]}{index}',
        }
        data['category'] = {'Resistors': CHIP, 'Capacitors': CERAMIC}.get(item.get('component_type'), '')
        data['custom_fields'] = [{'name': 'Manufacturer', 'value': 'Example Inc.'}]
        data['minimum_quantity'] = MINIMUMS.get(item['id'], '')
        call('POST', 'parts', json={**data, **item, **({'size_code': size} if size else {})})
    for name in ('STM32F103C8T6', 'MCP2551-I/SN', 'AMS1117-3.3'):
        files = [('demo.kicad_sym', SYMBOL), ('demo.kicad_mod', FOOTPRINT), ('datasheet.pdf', PDF)]
        files = files[: 1 if name.startswith('AMS') else 3]
        if name.startswith('STM'):
            files = [*CHIP_FILES, files[2]]
        elif name.startswith('MCP'):
            files.append(('broken.step', BROKEN_STEP))
        data = {'files': [(io.BytesIO(content), filename) for filename, content in files]}
        call('POST', 'part/files', query_string={'id': name}, data=data)
    for name in ('STM32F103C8T6', 'MCP2551-I/SN', 'AMS1117-3.3'):
        call('POST', 'library/items', json={'id': name})
    for name in ('RC0603FR-071KL', 'RC0402FR-07100RL', 'STM32F103C8T6', 'LTST-C191KRKT'):
        call('POST', 'refill/items', json={'component_id': name})
    for name, details, parts in PROJECTS:
        reply = call('POST', 'projects', json={'name': name, 'description': details.pop('description')})
        if details:
            call('PUT', f'projects/{reply["id"]}', json=details)
        lines = [
            {'component_id' if owned else 'part_number': part, 'quantity': quantity, 'note': note}
            for part, quantity, note, owned in parts
        ]
        call('POST', f'projects/{reply["id"]}/parts', json={'parts': lines})
    values = {'output_v': '3.3', 'input_max_v': '12', 'output_max_a': '1 A'}
    call('PUT', 'part/values', query_string={'id': 'AMS1117-3.3'}, json={'kind': 'regulator', 'values': values})
    call('DELETE', 'session')
    with app.app_context():
        db = get_db()
        save_agent_values(db, get_component('LTST-C191KRKT'), LED_VALUES, AGENT)
        found = []
        for kind, value, other, quantity, purpose, source in CHIP_COMPANIONS:
            form = {'type': kind, 'value': value, 'quantity': str(quantity), 'purpose': purpose, 'source': source}
            found.append(read_companion({**form, 'highest' if value else 'name': other}))
        replace_agent_companions(db, 'STM32F103C8T6', found, AGENT)
        db.commit()


def write_samples(folder):
    """Write the files that the browser tests choose in file fields."""
    folder.mkdir()
    (folder / 'order.pdf').write_bytes(make_pdf(SAMPLE_ORDER_TEXT.splitlines()))
    (folder / 'datasheet.pdf').write_bytes(PDF)
    (folder / 'demo.kicad_sym').write_bytes(SYMBOL)
    other = FOOTPRINT.replace(b'"Demo"', b'"Other"')
    for name, footprints in (('one.zip', [FOOTPRINT]), ('two.zip', [FOOTPRINT, other])):
        with zipfile.ZipFile(folder / name, 'w') as archive:
            archive.writestr('demo.kicad_sym', SYMBOL)
            archive.writestr('demo.step', STEP)
            for number, content in enumerate(footprints):
                archive.writestr(f'footprint{number}.kicad_mod', content)


def stop_with_input(server):
    """Stop when the browser tests end, however they end."""
    sys.stdin.read()
    server.stop()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    is_new = '--new' in sys.argv
    with (
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
        patch.object(web, 'urlopen', FakeInternet()),
        patch.object(network, 'own_networks', return_value=OWN_NETWORKS),
    ):
        downloads = Path(folder) / 'downloads'
        downloads.mkdir()
        write_samples(Path(folder) / 'samples')
        app = create_app(
            {
                'DATABASE': str(Path(folder) / 'demo.sqlite3'),
                'DOWNLOADS': str(downloads),
                # The browser tests must not open the computer to the network.
                'NETWORK_HOST': '127.0.0.1',
                'NETWORK_PORT': 0,
                'IS_SERVER': '--server' in sys.argv,
            }
        )
        if not is_new:
            with app.app_context():
                save_settings(
                    password_hash=generate_password_hash(PASSWORD),
                    digikey_client_id='made-up',
                    digikey_client_secret='made-up',
                    digikey_refresh_token='made-up',
                    use_mouser='yes',
                    mouser_search_key=SEARCH_KEY,
                    mouser_order_key=ORDER_KEY,
                    use_lcsc='yes',
                )
            fill(app)
        with app.app_context():
            code = auth.get_setup_code() if is_new else ''
        server = WebServer('127.0.0.1', port, app)
        server.listen()
        # The browser tests read this line.
        print(json.dumps({'port': server.port, 'folder': folder, 'password': PASSWORD, 'code': code}), flush=True)
        print(f'The demo runs at http://127.0.0.1:{server.port}/ with the password “{PASSWORD}”.', flush=True)
        if '--until-closed' in sys.argv:
            threading.Thread(target=stop_with_input, args=(server,), daemon=True).start()
        server.serve()
        # A test may end while other devices are still let in.
        app.extensions['network'].close()


if __name__ == '__main__':
    main()
