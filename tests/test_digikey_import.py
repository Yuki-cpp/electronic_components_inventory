"""Importing DigiKey orders, and reading what DigiKey says about parts."""

import io
import re
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from helpers import RESISTOR, AppTestCase

from component_inventory import digikey, part_specs, web
from component_inventory.orders import (
    enrich_order_item,
    enrich_order_items,
    parse_sales_order_pdf,
    parse_sales_order_text,
)
from component_inventory.parts import insert_component

SAMPLE_ORDER_TEXT = """\
PO Acknowledgement 100000000
1 50 50 0 PART: 541-60.4HCT-ND
MFG : VISHAY DALE (VA) / CRCW060360R4FKEA
DESC: RES SMD 60.4 OHM 1% 1/8W 0603 1.76200 881
ECCN: EAR99 HTSUS: 8533.21.0030
2 1500 1500 0 PART: 490-13342-1-ND
MFG : MURATA ELECTRONICS (VA) / GRM155R71H104KE14J
DESC: CAP CER 0.1UF 50V X7R 0402 1.65800 2487
ECCN: EAR99 HTSUS: 8532.24.0020
"""


CAPACITOR = {
    'manufacturer': 'Example Inc.',
    'description': 'CAP CER 4700PF 25V X7R 0402',
    'component_type': 'Capacitors',
    'category': 'Capacitors - Ceramic Capacitors',
    'datasheet_url': 'https://example.com/c.pdf',
    'url': '',
    'attributes': {
        'Capacitance': '4700 pF',
        'Voltage - Rated': '25V',
        'Temperature Coefficient': 'X7R',
        'Package / Case': '0402 (1005 Metric)',
    },
}


def make_pdf(lines, pages=1):
    """Write a small PDF with one text line below the other."""
    escaped = [re.sub(r'([\\()])', r'\\\1', line) for line in lines]
    text = 'BT /F1 9 Tf 12 TL 40 800 Td ' + ' '.join(f'({line}) Tj T*' for line in escaped) + ' ET'
    page_numbers = range(4, 4 + pages)
    objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        f'<< /Type /Pages /Count {pages} /Kids [{" ".join(f"{number} 0 R" for number in page_numbers)}] >>',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        *[
            f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4 + pages} 0 R '
            '/Resources << /Font << /F1 3 0 R >> >> >>'
        ]
        * pages,
        f'<< /Length {len(text)} >>\nstream\n{text}\nendstream',
    ]
    output = b'%PDF-1.4\n'
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f'{number} 0 obj\n{content}\nendobj\n'.encode()
    table = ''.join(f'{offset:010} 00000 n \n' for offset in offsets)
    trailer = f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(output)}\n%%EOF\n'
    return output + f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}{trailer}'.encode()


class DigiKeyParserTests(unittest.TestCase):
    def test_parser_extracts_ordered_quantity_across_lines(self):
        items = parse_sales_order_text(SAMPLE_ORDER_TEXT)

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['ordered_quantity'], 50)
        self.assertEqual(items[0]['supplier_part_number'], '541-60.4HCT-ND')
        self.assertEqual(items[0]['manufacturer_part_number'], 'CRCW060360R4FKEA')
        self.assertEqual(items[0]['description'], 'RES SMD 60.4 OHM 1% 1/8W 0603')
        self.assertEqual(items[1]['ordered_quantity'], 1500)

    def test_parser_rejects_incomplete_or_unrecognized_order_lines(self):
        with self.assertRaises(ValueError):
            parse_sales_order_text('1 10 10 0 PART: BROKEN-ND\nMFG: Example / PART-1\n')

        with self.assertRaises(ValueError):
            parse_sales_order_text('1 10 10 PART: BROKEN-ND\nMFG: Example / PART-1\nDESC: part')

    def test_product_attributes_map_to_inventory_fields(self):
        item = parse_sales_order_text(SAMPLE_ORDER_TEXT)[1]
        enriched = enrich_order_item(
            item, {**CAPACITOR, 'attributes': {**CAPACITOR['attributes'], 'Tolerance': '±10%'}}
        )
        expected = {
            'component_type': 'Capacitors',
            'capacitance': '4700',
            'capacitance_unit': 'pF',
            'capacitor_type': 'X7R',
            'tolerance_percent': '10',
            'voltage_v': '25',
            'size_code': '0402',
            'manufacturer': 'Example Inc.',
            'attribute_source': 'Details from DigiKey',
        }
        self.assertEqual({key: enriched[key] for key in expected}, expected)
        self.assertTrue(enriched['product_url'].startswith('https://www.digikey.com/'))

    def test_order_is_read_from_a_real_pdf(self):
        items = parse_sales_order_pdf(make_pdf(SAMPLE_ORDER_TEXT.splitlines()))
        self.assertEqual(items, parse_sales_order_text(SAMPLE_ORDER_TEXT))
        with self.assertRaisesRegex(ValueError, 'too many pages'):
            parse_sales_order_pdf(make_pdf(SAMPLE_ORDER_TEXT.splitlines(), pages=11))
        with self.assertRaisesRegex(ValueError, 'No DigiKey order lines'):
            parse_sales_order_pdf(make_pdf(['Invoice']))

    def test_unknown_part_uses_pdf_defaults_and_bounded_live_attributes(self):
        item = {
            'line_number': 1,
            'ordered_quantity': 3,
            'available_quantity': 3,
            'backordered_quantity': 0,
            'supplier_part_number': 'EXAMPLE-ND',
            'manufacturer': 'Example Inc.',
            'manufacturer_part_number': 'EXAMPLE-CAP',
            'description': 'CAP CER 4700PF 25V X7R 0402',
        }
        pdf_only = enrich_order_item(item)
        self.assertEqual(pdf_only['capacitance_unit'], 'pF')
        self.assertEqual(pdf_only['capacitance'], '4700')
        self.assertEqual(pdf_only['size_code'], '0402')

        calls = []

        def find_product(line):
            calls.append(line['supplier_part_number'])
            return {**CAPACITOR, 'attributes': {**CAPACITOR['attributes'], 'Tolerance': '±10%'}}

        other = {**item, 'supplier_part_number': 'OTHER-ND'}
        enriched, error = enrich_order_items([item, item, other], find_product)
        self.assertIsNone(error)
        self.assertEqual(sorted(calls), ['EXAMPLE-ND', 'OTHER-ND'])
        self.assertEqual(enriched[0]['tolerance_percent'], '10')
        self.assertIn(('Voltage - Rated', '25V'), enriched[0]['custom_fields'])
        self.assertEqual(enriched[1]['size_code'], '0402')
        self.assertEqual(enriched[1]['datasheet_url'], 'https://example.com/c.pdf')

    def test_failed_lookup_keeps_the_pdf_details_and_stops_asking(self):
        items = [
            {
                'line_number': number,
                'ordered_quantity': 1,
                'available_quantity': 1,
                'backordered_quantity': 0,
                'supplier_part_number': f'DK-{number}',
                'manufacturer': 'Maker',
                'manufacturer_part_number': f'P-{number}',
                'description': 'RES 10K OHM 1% 1/10W 0603',
            }
            for number in range(100)
        ]
        calls = []

        def find_product(line):
            calls.append(line)
            raise web.SupplierError('Could not reach DigiKey.')

        enriched, error = enrich_order_items(items, find_product)
        self.assertEqual(str(error), 'Could not reach DigiKey.')
        self.assertLessEqual(len(calls), 5)
        self.assertEqual({line['resistance_ohm'] for line in enriched}, {'10k'})

    def test_diverse_descriptions_and_live_category_derive_type_and_values(self):
        res_item = {
            'line_number': 1,
            'ordered_quantity': 25,
            'available_quantity': 25,
            'backordered_quantity': 0,
            'supplier_part_number': 'DK-RES',
            'manufacturer': 'Yageo',
            'manufacturer_part_number': 'RC0603FR-0710KL',
            'description': 'RES 10K OHM 1% 1/10W 0603',
        }
        enriched_res = enrich_order_item(res_item)
        self.assertEqual(enriched_res['component_type'], 'Resistors')
        self.assertEqual(enriched_res['resistance_ohm'], '10k')
        self.assertEqual(enriched_res['tolerance_percent'], '1')
        self.assertEqual(enriched_res['power_w'], '0.1')
        self.assertEqual(enriched_res['size_code'], '0603')

        alum_item = {
            'line_number': 2,
            'ordered_quantity': 12,
            'available_quantity': 12,
            'backordered_quantity': 0,
            'supplier_part_number': 'DK-CAP',
            'manufacturer': 'Nichicon',
            'manufacturer_part_number': 'UWT1E101MCL1GB',
            'description': 'CAP ALUM 100UF 20% 25V RADIAL',
        }
        enriched_alum = enrich_order_item(alum_item)
        self.assertEqual(enriched_alum['component_type'], 'Capacitors')
        self.assertEqual(enriched_alum['capacitance'], '100')
        self.assertEqual(enriched_alum['capacitance_unit'], 'uF')
        self.assertEqual(enriched_alum['tolerance_percent'], '20')
        self.assertEqual(enriched_alum['voltage_v'], '25')
        self.assertEqual(enriched_alum['capacitor_type'], 'Aluminum Electrolytic')
        self.assertEqual(enriched_alum['size_code'], 'Radial')

        ambiguous_item = {
            'line_number': 3,
            'ordered_quantity': 10,
            'available_quantity': 10,
            'backordered_quantity': 0,
            'supplier_part_number': 'DK-LIVE-RES',
            'manufacturer': 'Vishay',
            'manufacturer_part_number': 'LIVE-RES-10K',
            'description': 'PART 10K',
        }
        live_enriched = enrich_order_items(
            [ambiguous_item],
            lambda line: {
                'manufacturer': 'Vishay',
                'description': '',
                'component_type': 'Resistors',
                'category': 'Resistors - Through Hole Resistors',
                'datasheet_url': '',
                'url': '',
                'attributes': {
                    'Resistance': '10 kOhms',
                    'Tolerance': '±5%',
                    'Power (Watts)': '1/4W',
                    'Package / Case': 'Axial',
                },
            },
        )[0][0]
        self.assertEqual(live_enriched['description'], 'PART 10K')
        self.assertEqual(live_enriched['component_type'], 'Resistors')
        self.assertEqual(live_enriched['resistance_ohm'], '10k')
        self.assertEqual(live_enriched['tolerance_percent'], '5')
        self.assertEqual(live_enriched['power_w'], '0.25')
        self.assertEqual(live_enriched['size_code'], 'Axial')


class DigiKeyImportRouteTests(AppTestCase):
    def post_pdfs(self, *files, status=None):
        """Upload (name, order text or raw bytes) as PDFs. Return the reply, or the review of the order."""
        pdfs = [
            (io.BytesIO(content if isinstance(content, bytes) else make_pdf(content.splitlines())), name)
            for name, content in files
        ]
        reply = self.call('POST', 'orders/pdf', status, files={'pdf': pdfs})
        return self.review(reply['token']) if 'token' in reply else reply

    def post_order(self, items, status=None):
        items = [{'supplier': 'digikey', **item} for item in items]
        with patch('component_inventory.api.orders.parse_sales_order_pdf', return_value=items):
            return self.post_pdfs(('sales-order.pdf', b'%PDF-1.4 test'), status=status)

    def review(self, token):
        self.token = token
        return self.get('orders/review', token=token)

    def commit(self, *lines, status=None):
        return self.post('orders/commit', {'token': self.token, 'lines': list(lines)}, status)

    def test_several_pdfs_are_reviewed_together(self):
        second = SAMPLE_ORDER_TEXT.replace('100000000', '100000001').replace('PART: 541-60.4HCT-ND', 'PART: OTHER-ND')
        second = second.replace('CRCW060360R4FKEA', 'OTHER').replace('2 1500 1500', '2 500 500')
        review = self.post_pdfs(('a.pdf', SAMPLE_ORDER_TEXT), ('bad.pdf', b'%PDF- broken'), ('b.pdf', second))
        self.assertEqual([file['name'] for file in review['files'] if not file['error']], ['a.pdf', 'b.pdf'])
        self.assertIn('Could not read DigiKey order lines', review['files'][1]['error'])
        rows = review['rows']
        self.assertEqual([row['form']['id'] for row in rows], ['CRCW060360R4FKEA', 'GRM155R71H104KE14J', 'OTHER'])
        # The part that is in both orders is one line with the total.
        self.assertEqual(rows[1]['form']['quantity'], '2000')
        self.assertEqual(
            [tuple(source.values()) for source in rows[1]['line']['sources']], [('a.pdf', 2, 1500), ('b.pdf', 2, 500)]
        )
        new = {'action': 'new', 'quantity': 2000, 'id': 'CAP', 'description': 'x', 'component_type': 'Others'}
        reply = self.commit({'action': 'skip'}, new, {'action': 'skip'})
        self.assertEqual(reply['message'], 'Imported 1 DigiKey order line.')

    def test_same_order_is_imported_once(self):
        again = SAMPLE_ORDER_TEXT + 'Printed again\n'
        review = self.post_pdfs(('a.pdf', SAMPLE_ORDER_TEXT), ('a (1).pdf', again))
        self.assertEqual(review['files'][1]['error'], 'Left out, because it is the same order as a.pdf.')
        self.assertEqual(review['rows'][1]['form']['quantity'], '1500')
        # Without an order number, only a copy of the file is known to be the same order.
        unnumbered = SAMPLE_ORDER_TEXT.replace('PO Acknowledgement 100000000\n', '')
        review = self.post_pdfs(('a.pdf', unnumbered), ('b.pdf', unnumbered), ('c.pdf', unnumbered + 'x\n'))
        self.assertEqual([bool(file['error']) for file in review['files']], [False, True, False])
        self.assertEqual(review['rows'][1]['form']['quantity'], '3000')

    def test_unusable_and_too_many_pdfs_are_refused(self):
        error = self.post_pdfs(('a.pdf', b'x'), ('b.pdf', b'%PDF- broken'), status=400)['error']
        self.assertIn('a.pdf: This is not a valid PDF file.', error)
        self.assertIn('b.pdf: Could not read', error)
        self.post_pdfs(*[(f'{number}.pdf', b'x') for number in range(21)], status=400)
        line = '{0} 5 5 0 PART: N{1}-ND\nMFG : X / N{1}\nDESC: IC 1.0 1\n'
        orders = [(f'{order}.pdf', b'%PDF-' + bytes([order])) for order in range(3)]
        texts = iter(''.join(line.format(n + 1, f'{order}-{n}') for n in range(90)) for order in range(3))
        with patch(
            'component_inventory.api.orders.parse_sales_order_pdf', lambda _data: parse_sales_order_text(next(texts))
        ):
            review = self.post_pdfs(*orders)
        self.assertEqual(len(review['rows']), 180)
        self.assertIn('because one import can have 200 lines.', review['files'][2]['error'])
        # The review of so many lines can be sent back.
        reply = self.commit(*({**row['form'], 'action': 'skip'} for row in review['rows']), status=400)
        self.assertIn('Choose at least one order line', reply['error'])

    def test_review_can_restock_one_part_and_create_another(self):
        self.add_part(
            'CRCW060360R4FKEA',
            quantity=2,
            **{**RESISTOR, 'resistance_ohm': '60.4', 'power_w': '0.125'},
            custom_fields=[{'name': 'Manufacturer Part Number', 'value': 'CRCW060360R4FKEA'}],
        )
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("INSERT INTO order_marks VALUES ('CRCW060360R4FKEA', 50, 'digikey', '2026-01-01T00:00:00Z')")
            db.commit()
        restock, new = self.post_order(parse_sales_order_text(SAMPLE_ORDER_TEXT))['rows']
        self.assertEqual((restock['action'], restock['target_id']), ('update', 'CRCW060360R4FKEA'))
        self.assertEqual((new['action'], new['form']['id']), ('new', 'GRM155R71H104KE14J'))
        self.assertTrue(new['form']['description'].startswith('CAP CER'))
        self.assertEqual(new['form']['size_code'], '0402')
        reply = self.commit(
            {'action': 'update', 'target_id': 'CRCW060360R4FKEA', 'quantity': 50},
            {**new['form'], 'action': 'new', 'tolerance_percent': '10'},
        )
        self.assertEqual(reply['message'], 'Imported 2 DigiKey order lines.')
        parts = {part['id']: part for part in self.get('parts')['parts']}
        self.assertEqual(
            {name: part['quantity'] for name, part in parts.items()},
            {restock['target_id']: 52, new['form']['id']: 1500},
        )
        histories = [self.get('part', id=part_id)['changes'][0] for part_id in parts]
        self.assertCountEqual(
            [(change['reason'], change['delta'], change['quantity']) for change in histories],
            [('order', 50, 52), ('added', 1500, 1500)],
        )
        self.assertIsNone(parts[restock['target_id']]['on_order'])
        self.assertIn(
            {'name': 'DigiKey Part Number', 'value': '490-13342-1-ND'}, parts[new['form']['id']]['custom_fields']
        )

    def test_mistakes_in_the_review_are_explained_and_nothing_is_saved(self):
        self.add_part('TAKEN')
        self.post_order(parse_sales_order_text(SAMPLE_ORDER_TEXT))
        part = {'id': 'NEW', 'description': 'x', 'component_type': 'Others', 'quantity': '5', 'action': 'new'}
        skip = {'action': 'skip'}
        for lines, message in (
            ((skip, skip), 'Choose at least one order line'),
            (({}, skip), 'choose add, restock, or skip'),
            (({**part, 'quantity': '0'}, skip), 'greater than zero'),
            (({'action': 'update', 'target_id': 'GONE', 'quantity': '1'}, skip), 'existing component to restock'),
            ((part, {**part, 'id': 'new'}), 'Duplicate Part ID'),
            (({**part, 'id': 'taken'}, skip), 'already exists'),
            ((part, {**part, 'id': 'OTHER', 'description': ''}), 'Description is required'),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.commit(*lines, status=400)['error'])
                self.assertEqual(self.listed(), ['TAKEN'])
        # The review is still there, and can be saved after all.
        self.commit(part, skip)
        self.assertCountEqual(self.listed(), ['NEW', 'TAKEN'])

    def test_order_cannot_be_saved_twice_or_before_its_review(self):
        pdf = {'pdf': (io.BytesIO(make_pdf(SAMPLE_ORDER_TEXT.splitlines())), 'order.pdf')}
        self.token = self.call('POST', 'orders/pdf', files=pdf)['token']
        part = {'id': 'NEW', 'description': 'x', 'component_type': 'Others', 'quantity': '5', 'action': 'new'}
        self.assertIn('Review the order first', self.commit(part, status=409)['error'])
        self.review(self.token)
        self.commit(part, {'action': 'skip'})
        self.assertIn('has expired', self.commit(part, {'action': 'skip'}, status=410)['error'])
        self.get('orders/review', 410, token=self.token)
        self.assertEqual(self.part('NEW')['quantity'], 5)

    def test_expired_review_unreadable_and_oversized_orders_are_refused(self):
        self.assertIn('has expired', self.refused('POST', 'orders/commit', {}, 410))
        self.assertIn('Choose a DigiKey', self.refused('POST', 'orders/pdf'))
        for content, status, message in (
            (b'not a PDF', 400, 'not a valid PDF'),
            (b'%PDF-1.4 broken', 400, 'Could not read'),
            (b'%PDF-' + b' ' * 6_000_000, 400, 'smaller than 5 MB'),
            (b'%PDF-' + b' ' * 53_000_000, 413, 'smaller than 50 MB'),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.post_pdfs(('a.pdf', content), status=status)['error'])
        line = parse_sales_order_text(SAMPLE_ORDER_TEXT)[0]
        self.assertIn('more than 100 lines', self.post_order([line] * 101, 400)['error'])

    def test_batch_insert_failure_rolls_back_earlier_lines(self):
        review = self.post_order(parse_sales_order_text(SAMPLE_ORDER_TEXT))
        original_insert = insert_component
        calls = 0

        def fail_second_insert(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise sqlite3.IntegrityError('simulated batch failure')
            return original_insert(*args, **kwargs)

        lines = [{**row['form'], 'component_type': 'Others', 'action': 'new'} for row in review['rows']]
        with patch('component_inventory.api.orders.insert_component', side_effect=fail_second_insert):
            self.assertIn('was not changed', self.commit(*lines, status=400)['error'])
        self.assertEqual((calls, self.listed()), (2, []))

    def test_inductors_leds_and_diodes_are_imported_into_their_matrices(self):
        descriptions = ('FIXED IND 10UH 1.2A 20% 0805', 'LED RED CLEAR 0603 SMD', 'DIODE ZENER 5.1V 500MW SOD123')
        review = self.post_order(
            [
                {
                    'line_number': number,
                    'supplier_part_number': f'DK-{number}',
                    'ordered_quantity': 5,
                    'available_quantity': 5,
                    'backordered_quantity': 0,
                    'manufacturer': 'Maker',
                    'manufacturer_part_number': f'PART-{number}',
                    'description': description,
                }
                for number, description in enumerate(descriptions, start=1)
            ]
        )
        # The review can be saved as it is.
        self.commit(*({**row['form'], 'action': row['action']} for row in review['rows']))
        for kind, value, size in (
            ('Inductors', '10 μH', '0805'),
            ('LEDs', 'Red', '0603'),
            ('Zener diodes', '5.1 V', 'SOD-123'),
        ):
            matrix = self.get('matrix', type=kind)
            (row,) = matrix['rows']
            cell = row['cells'][matrix['columns'].index(size)]
            self.assertEqual((row['label'], cell['total']), (value, 5))


def product_reply(levels, parameters, **fields):
    category = None
    for name in reversed(levels):
        category = {'Name': name, 'ChildCategories': [category] if category else []}
    return {
        'Product': {
            'Category': category,
            'Parameters': [{'ParameterText': k, 'ValueText': v} for k, v in parameters.items()],
            **fields,
        }
    }


class ProductDetailsTests(unittest.TestCase):
    """The categories and specifications are copied from real DigiKey replies."""

    def details(self, levels, parameters):
        with patch('component_inventory.digikey.call_api', return_value=product_reply(levels, parameters)):
            product = digikey.find_product('X', 'ID', 'TOKEN', 'US')
        return enrich_order_item(
            {
                'manufacturer_part_number': 'X',
                'supplier_part_number': 'X-ND',
                'description': 'SOMETHING',
            },
            product,
        )

    def test_specs_of_every_type_are_read(self):
        discrete = ['Discrete Semiconductor Products', 'Diodes']
        for levels, parameters, category, expected in (
            (
                ['Resistors', 'Chip Resistor - Surface Mount'],
                {
                    'Resistance': '60.4 Ohms',
                    'Tolerance': '±1%',
                    'Power (Watts)': '0.125W, 1/8W',
                    'Package / Case': '0603 (1608 Metric)',
                },
                'Resistors - Chip Resistor - Surface Mount',
                {
                    'component_type': 'Resistors',
                    'resistance_ohm': '60.4',
                    'power_w': '0.125',
                    'size_code': '0603',
                },
            ),
            (
                ['Inductors, Coils, Chokes', 'Fixed Inductors'],
                {
                    'Inductance': '10 µH',
                    'Tolerance': '±20%',
                    'Current Rating (Amps)': '2.5 A',
                    'Package / Case': 'Nonstandard',
                    'Supplier Device Package': '-',
                    'Size / Dimension': '0.236" L x 0.236" W (6.00mm x 6.00mm)',
                },
                'Inductors - Fixed Inductors',
                {
                    'component_type': 'Inductors',
                    'inductance': '10',
                    'inductance_unit': 'uH',
                    'current_a': '2.5',
                    'tolerance_percent': '20',
                    'size_code': '6 x 6 mm',
                },
            ),
            (
                ['Optoelectronics', 'LED Indication - Discrete'],
                {
                    'Color': 'Red',
                    'Package / Case': 'Radial',
                    'Supplier Device Package': '5mm Round',
                },
                'LEDs - LED Indication - Discrete',
                {'component_type': 'LEDs', 'led_color': 'Red', 'size_code': '5 mm'},
            ),
            (
                ['Optoelectronics', 'LED Indication - Discrete'],
                {
                    'Color': 'White, Warm',
                    'Package / Case': '0603 (1608 Metric)',
                },
                'LEDs - LED Indication - Discrete',
                {'led_color': 'Warm White', 'size_code': '0603'},
            ),
            (
                discrete + ['Zener', 'Single Zener Diodes'],
                {
                    'Voltage - Zener (Nom) (Vz)': '5.1 V',
                    'Power - Max': '500 mW',
                    'Supplier Device Package': 'SOD-123',
                },
                'Diodes - Zener - Single Zener Diodes',
                {
                    'component_type': 'Diodes',
                    'diode_type': 'Zener',
                    'voltage_v': '5.1',
                    'power_w': '0.5',
                    'size_code': 'SOD-123',
                },
            ),
            (
                discrete + ['Rectifiers', 'Single Diodes'],
                {
                    'Technology': 'Schottky',
                    'Voltage - DC Reverse (Vr) (Max)': '40 V',
                    'Current - Average Rectified (Io)': '5A',
                    'Package / Case': 'DO-214AB, SMC',
                    'Supplier Device Package': 'SMC',
                },
                'Diodes - Rectifiers - Single Diodes',
                {
                    'diode_type': 'Schottky',
                    'voltage_v': '40',
                    'current_a': '5',
                    'size_code': 'SMC',
                },
            ),
            (
                discrete + ['Rectifiers', 'Single Diodes'],
                {
                    'Technology': 'Standard',
                    'Voltage - DC Reverse (Vr) (Max)': '1 kV',
                    'Current - Average Rectified (Io)': '300mA',
                },
                'Diodes - Rectifiers - Single Diodes',
                {'diode_type': 'Rectifier', 'voltage_v': '1000', 'current_a': '300m'},
            ),
            (
                ['Integrated Circuits (ICs)', 'Embedded', 'Microcontrollers'],
                {'Speed': '-'},
                'Integrated Circuits - Microcontrollers',
                {'component_type': 'Others', 'attributes': {}},
            ),
            (
                ['Potentiometers, Variable Resistors', 'Rotary Potentiometers'],
                {},
                'Potentiometers, Variable Resistors - Rotary Potentiometers',
                {'component_type': 'Others'},
            ),
        ):
            with self.subTest(category=category):
                details = self.details(levels, parameters)
                self.assertEqual(details['category'], category)
                self.assertEqual({key: details[key] for key in expected}, expected)

    def test_unknown_parts_and_odd_replies(self):
        for reply in ({}, {'Product': None}):
            with patch('component_inventory.digikey.call_api', return_value=reply):
                self.assertIsNone(digikey.find_product('X', 'ID', 'TOKEN', 'US'))
        for reply in ([], {'Product': 'text'}, {'Product': {'Parameters': [{'ValueText': '1'}]}}):
            with (
                patch('component_inventory.digikey.call_api', return_value=reply),
                self.assertRaises(web.SupplierError),
            ):
                digikey.find_product('X', 'ID', 'TOKEN', 'US')


class DescriptionTests(unittest.TestCase):
    def test_inductor_led_and_diode_descriptions_are_understood(self):
        for description, kind, expected in (
            (
                'FIXED IND 10UH 1.2A 150MOHM SMD',
                'Inductors',
                {'inductance': '10', 'inductance_unit': 'uH', 'current_a': '1.2'},
            ),
            (
                'FIXED IND 2.2µH 500MA 20% 0805',
                'Inductors',
                {'inductance_unit': 'uH', 'current_a': '500m', 'size_code': '0805'},
            ),
            ('LED RED CLEAR 0603 SMD', 'LEDs', {'led_color': 'Red', 'size_code': '0603'}),
            ('LED WARM WHITE T-1 3/4 T/H', 'LEDs', {'led_color': 'Warm White', 'size_code': '5 mm'}),
            (
                'DIODE ZENER 5.1V 500MW SOD123',
                'Diodes',
                {
                    'diode_type': 'Zener',
                    'voltage_v': '5.1',
                    'power_w': '0.5',
                    'size_code': 'SOD-123',
                    'current_a': '',
                },
            ),
            ('DIODE SCHOTTKY 40V 1A SMA', 'Diodes', {'diode_type': 'Schottky', 'current_a': '1', 'size_code': 'SMA'}),
            (
                'DIODE GEN PURP 1000V 1A DO41',
                'Diodes',
                {'diode_type': 'Rectifier', 'voltage_v': '1000', 'size_code': 'DO-41'},
            ),
        ):
            with self.subTest(description=description):
                self.assertEqual(part_specs.infer_component_type(description), kind)
                specs = part_specs.parse_description(description, kind)
                self.assertEqual({key: specs[key] for key in expected}, expected)

    def test_similar_descriptions_stay_others(self):
        for description in ('IC LED DRIVER 6 SEG', 'TVS DIODE 5VWM 9.2VC SOD323', 'LED DRIVER MODULE'):
            self.assertEqual(part_specs.infer_component_type(description), 'Others')


if __name__ == '__main__':
    unittest.main()
