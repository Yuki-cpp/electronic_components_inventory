"""LCSC, which works without its API."""

import io
import unittest
from unittest.mock import patch

from fake_cad_sites import FakeCadSites, easyeda_component
from helpers import CAPACITOR, AppTestCase

from component_inventory import lcsc, web

MLCC = 'Multilayer Ceramic Capacitors MLCC - SMD/SMT'
CHIP = 'Chip Resistor - Surface Mount'


def found(number, name, package, description, category='', subcategory='', stock=1):
    """Return a part in the form of JLCSearch's replies."""
    part = {'lcsc': number, 'mfr': name, 'package': package, 'description': description, 'stock': stock}
    return {**part, 'category': category, 'subcategory': subcategory, 'price': '1-:0.01', 'is_basic': False}


# These are real descriptions.
RESISTOR = '-55℃~+155℃ 100mW 10kΩ 75V Thick Film Resistor ±1% ±100ppm/℃ 0603 Chip Resistor - Surface Mount ROHS'
PARTS = [
    found(25804, '0603WAF1002T5E', '0603', RESISTOR, 'Resistors', CHIP),
    found(1525, 'CL05B104KO5NNNC', '0402', f'100nF 16V X7R ±10% 0402 {MLCC} ROHS', 'Capacitors', MLCC),
]


class PartTests(unittest.TestCase):
    def check(self, package, description, component_type, **expected):
        product = lcsc.read_part(found(1, 'X', package, description))
        self.assertEqual(product['component_type'], component_type)
        attributes = {name: value for name, value in product['attributes'].items() if name != 'Characteristics'}
        self.assertEqual(attributes, {'Package / Case': attributes['Package / Case'], **expected})
        return product

    def test_resistors(self):
        specs = {'Resistance': '10 kOhms', 'Tolerance': '±1%', 'Power (Watts)': '100mW'}
        product = self.check('0603', RESISTOR, 'Resistors', **specs)
        self.assertEqual(product['description'], f'10kΩ ±1% 100mW 0603 {CHIP}')
        self.assertIn('75V', product['attributes']['Characteristics'])
        text = '1kΩ 250V 250mW Metal Film Resistor ±1% 插件,D2.7xL6.2mm Through Hole Resistors ROHS'
        specs = {'Resistance': '1 kOhms', 'Tolerance': '±1%', 'Power (Watts)': '250mW'}
        product = self.check('插件,D2.7xL6.2mm', text, 'Resistors', **specs)
        self.assertEqual(product['attributes']['Package / Case'], 'Axial,D2.7xL6.2mm')
        self.check('0603x4', '10kΩ 4 62.5mW 8 ±5% 0603x4 Resistor Networks, Arrays ROHS', 'Others')

    def test_capacitors(self):
        text = '-55℃~+125℃ 10uF 16V 3Ω@100kHz ±10% CASE-A-3216-18(mm) Tantalum Capacitors ROHS'
        specs = {'Capacitance': '10uF', 'Tolerance': '±10%', 'Voltage - Rated': '16V', 'Dielectric': 'Tantalum'}
        self.check('CASE-A-3216-18(mm)', text, 'Capacitors', **specs)

    def test_inductors(self):
        specs = {'Inductance': '10uH', 'Tolerance': '±20%', 'Size / Dimension': '7mm x 6.6mm'}
        specs['Current Rating (Amps)'] = '4.5A'
        text = '10uH 4.5A 5.5A 68mΩ Molded Inductor ±20% SMD,7x6.6mm Power Inductors ROHS'
        self.check('SMD,7x6.6mm', text, 'Inductors', **specs)

    def test_leds(self):
        text = '120° 20mA 2.7V 70mW Discrete Diode Top-mount White Yellow Lens 0603 LED Indication - Discrete ROHS'
        self.check('0603', text, 'LEDs', Color='White', **{'Supplier Device Package': '0603'})
        # With two colors, the user decides.
        text = '20mA Green Red Water Clear 0603 LED Indication - Discrete ROHS'
        self.check('0603', text, 'LEDs', **{'Supplier Device Package': '0603'})

    def test_diodes(self):
        specs = {
            'Technology': 'Schottky',
            'Voltage - DC Reverse (Vr) (Max)': '40V',
            'Supplier Device Package': 'SOD-123',
        }
        specs['Current - Average Rectified (Io)'] = '1A'
        text = '1A 40V 600mV@1A 9A Independent SOD-123 Schottky Diodes ROHS'
        self.check('SOD-123', text, 'Diodes', **specs)
        # Two voltages could be anything, so neither is used.
        del specs['Voltage - DC Reverse (Vr) (Max)']
        self.check('SOD-123', text.replace('40V', '40V 1.1V'), 'Diodes', **specs)
        specs = {'Voltage - Zener (Nom) (Vz)': '5.1V', 'Power - Max': '500mW', 'Supplier Device Package': 'SOD-123'}
        text = '1 Independent 2uA@2V 4.8V~5.4V 480Ω 5.1V 500mW 60Ω SOD-123 Zener Diodes ROHS'
        self.check('SOD-123', text, 'Diodes', **specs)

    def test_long_and_missing_descriptions(self):
        product = self.check('QFN', f'-40℃~+85℃ {"SPI、I2C " * 60}QFN WiFi Modules ROHS', 'Others')
        self.assertLessEqual(len(product['description']), 200)
        self.assertTrue(product['description'].endswith('QFN WiFi Modules'))
        self.assertTrue(product['description'].startswith('SPI'))
        self.assertEqual(self.check('SOD-123', '', 'Others')['description'], 'SOD-123')


class OrderFileTests(unittest.TestCase):
    def check(self, text, *expected):
        lines = lcsc.parse_order_file(text if isinstance(text, bytes) else text.encode())
        keys = ('supplier_part_number', 'manufacturer_part_number', 'ordered_quantity')
        self.assertEqual([tuple(line[key] for key in keys) for line in lines], list(expected))
        return lines

    def test_files_of_the_website(self):
        order = (
            '\ufeff"Type","LCSC Part Number","Manufacture Part Number","Manufacturer","Package","Customer #",'
            '"Description","RoHS","Order Qty.","Min\\Mult Order Qty.","Unit Price","Order Price","Product Link"\r\n'
            '"Reel","C25804","0603WAF1002T5E","UNI-ROYAL","0603","",'
            '"10kΩ, 1%","YES","1,000","100\\100","0.001","1.0",""\r\n'
            '"","","","","","","","","","","Total","1.0",""\r\n'
        )
        (line,) = self.check(order, ('C25804', '0603WAF1002T5E', 1000))
        self.assertEqual((line['manufacturer'], line['description']), ('UNI-ROYAL', '10kΩ, 1%'))
        bom = 'Quantity,LCSC Part Number,Manufacturer Part Number,Manufacturer\n5,c1,A,X\n7,C2,,\n'
        self.check(bom, ('C1', 'A', 5), ('C2', 'C2', 7))
        self.check('Order,SO1\n\nLCSC Part Number,Order Qty.\nC1,5\n', ('C1', 'C1', 5))
        self.check('LCSC Part Number,Description,Qty\nC1,插件,5\n'.encode('gb18030'), ('C1', 'C1', 5))

    def test_other_files_say_why(self):
        for data, reason in (
            (b'', 'not an LCSC order'),
            (b'Part,Qty\nC1,5\n', 'not an LCSC order'),
            (b'LCSC Part Number,Qty\n', 'No LCSC order lines'),
            (b'LCSC Part Number,Qty\nC1,some\n', 'quantity of C1'),
            (b'LCSC Part Number,Qty\nC1,0\n', 'quantity of C1'),
            (b'PK\x03\x04...', 'Save it as CSV'),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                lcsc.parse_order_file(data)


class LcscTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.sites = FakeCadSites()
        self.sites.numbers = PARTS
        self.sites.components = {'C25804': easyeda_component('C25804', '0603WAF1002T5E', 'UNI-ROYAL(厚声)')}
        patcher = patch.object(web, 'urlopen', self.sites)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.turn(True)

    def turn(self, is_on, supplier='lcsc'):
        self.call('PUT', 'settings/suppliers', data={'supplier': supplier, 'is_on': is_on})

    def look_up(self, number, status=None):
        return self.get('lookup', status, part_number=number, supplier='lcsc')

    def bags(self, *codes):
        token = self.post('orders/bags', {'codes': codes})['token']
        return token, self.get('orders/review', token=token)

    def send_file(self, text, status=None, **fields):
        return self.call(
            'POST', 'orders/file', status, files={'file': (io.BytesIO(text.encode()), 'order.csv'), **fields}
        )

    def test_it_is_off_at_first(self):
        self.turn(False)
        self.assertFalse(next(one for one in self.overview()['suppliers'] if one['key'] == 'lcsc')['is_ready'])
        self.assertIn('turned off', self.look_up('C25804', 400)['error'])
        self.assertIn('Turn on LCSC', self.send_file('LCSC Part Number,Qty\nC1,5\n', 400)['error'])
        self.assertIn('Turn on LCSC', self.refused('POST', 'orders/bags', {'codes': ['{pc:C1}']}))
        self.assertEqual(self.sites.asked, [])

    def test_a_part_is_filled_in_from_either_number(self):
        for number in ('C25804', 'c25804', '0603waf1002t5e'.upper()):
            form = self.look_up(number)['form']
            self.assertEqual((form['id'], form['resistance_ohm'], form['size_code']), ('0603WAF1002T5E', '10k', '0603'))
            fields = {field['name']: field['value'] for field in form['custom_fields']}
            self.assertEqual((fields['LCSC Part Number'], fields['Manufacturer']), ('C25804', 'UNI-ROYAL'))
        self.assertIn('does not know', self.look_up('0603WAF1002', 404)['error'])

    def test_a_part_without_its_manufacturer_is_better_than_none(self):
        self.sites.failing = {'easyeda.com': OSError('no route')}
        self.assertEqual(self.look_up('C25804')['form']['resistance_ohm'], '10k')
        self.sites.failing = {'jlcsearch.tscircuit.com': OSError('no route')}
        self.assertIn('JLCSearch could not be reached', self.look_up('C25804', 400)['error'])

    def test_bags_are_imported(self):
        self.add_part('CL05B104KO5NNNC', **CAPACITOR, quantity=5)
        # The older label has only LCSC's number, but the part gets its real name.
        token, review = self.bags('{on:SO1,pc:C25804}', '{on:SO1,pc:C1525,pm:CL05B104KO5NNNC,qty:20}')
        self.assertEqual(review['lookup_error'], '')
        new, known = review['rows']
        self.assertEqual((new['form']['id'], new['action']), ('0603WAF1002T5E', 'new'))
        self.assertEqual(new['line']['product_url'], 'https://www.lcsc.com/product-detail/C25804.html')
        self.assertEqual((known['action'], known['form']['quantity']), ('update', '20'))
        lines = [
            {**new['form'], 'quantity': '100', 'action': 'new'},
            {**known['form'], 'action': 'update', 'target_id': known['target_id']},
        ]
        # Nothing has a datasheet, so there is nothing to download either.
        self.post('orders/commit', {'token': token, 'lines': lines, 'download_datasheets': True})
        self.assertFalse(self.overview()['datasheet_job']['running'])
        self.assertEqual(self.overview()['datasheet_job']['total'], 0)
        part = self.part('0603WAF1002T5E')
        self.assertEqual((part['quantity'], self.part('CL05B104KO5NNNC')['quantity']), (100, 25))
        self.assertEqual(part['search_urls']['lcsc'], 'https://www.lcsc.com/product-detail/C25804.html')

    def test_an_order_file_is_imported(self):
        text = 'LCSC Part Number,Manufacture Part Number,Order Qty.\nC25804,0603WAF1002T5E,100\nC77,UNKNOWN-1,3\n'
        review = self.get('orders/review', token=self.send_file(text, order_number='so12')['token'])
        self.assertEqual([row['form']['quantity'] for row in review['rows']], ['100', '3'])
        self.assertEqual(review['rows'][0]['form']['component_type'], 'Resistors')
        # A part that JLCSearch does not know still has what the file says.
        self.assertEqual(review['rows'][1]['form']['id'], 'UNKNOWN-1')
        self.assertIn('order number', self.send_file(text, 400, order_number='SO 1/2')['error'])
        self.assertIn('Choose the CSV file', self.call('POST', 'orders/file', 400, files={})['error'])
        many = 'LCSC Part Number,Qty\n' + ''.join(f'C{number},1\n' for number in range(1, 102))
        self.assertIn('too many', self.send_file(many, 400)['error'])

    def test_it_is_not_used_where_it_has_nothing_to_offer(self):
        self.assertIn(
            'cannot open LCSC orders', self.refused('POST', 'orders/number', {'supplier': 'lcsc', 'order_number': '1'})
        )
        self.post('refill/items', {'part_number': 'ABC'})
        # With only LCSC on, there is no one to ask for prices.
        self.turn(False, 'digikey')
        self.assertIn('Turn on DigiKey or Mouser', self.get('refill/prices', 400)['error'])
        self.refused('GET', 'catalog', status=404, supplier='lcsc', component_type='Resistors')
        self.refused('PATCH', 'refill/items', {'supplier': 'lcsc'})


if __name__ == '__main__':
    unittest.main()
