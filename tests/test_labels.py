"""Importing orders from the barcodes on the suppliers' labels."""

import unittest

from fake_digikey import FakeDigiKey, product
from fake_mouser import FakeMouser, part
from test_mouser import MouserTestCase

from component_inventory.labels import read_label


def code(*fields, start='[)>\x1e06\x1d', end=''):
    return start + '\x1d'.join(fields) + end


DIGIKEY = ('P296-LM358BIDDFRCT-ND', '1PLM358BIDDFR', 'K', '1K72991337', '10K85781337', '11K1', '4LPH', 'Q10')
DIGIKEY += ('11ZPICK', '12Z15221337', '13Z361337', '20Z000000')
MOUSER = ('K21421337', '14K033', '1PLDK320ADU33R', 'Q32', '11K060931337', '4LCN', '1VSTMicro')


class LabelTests(unittest.TestCase):
    def check(self, text, **expected):
        label = read_label(text)
        self.assertEqual({key: label[key] for key in expected}, expected)

    def test_digikey_labels(self):
        self.check(
            code(*DIGIKEY),
            supplier='digikey',
            order_number='72991337',
            supplier_part_number='296-LM358BIDDFRCT-ND',
            manufacturer_part_number='LM358BIDDFR',
            quantity=10,
        )
        # Newer ones can have the customer's own reference, and DigiKey's number in a field of its own.
        newer = code('PC1,C3', '1P860010672008', '30P732-8660-1-ND', 'KMY PO', '1K85732873', 'Q3', end='\x1e\x04')
        self.check(newer, supplier_part_number='732-8660-1-ND', manufacturer_part_number='860010672008', quantity=3)
        self.check(code('PMY-REF', '1PABC', '1K1', 'Q1'), supplier_part_number='')

    def test_mouser_labels(self):
        expected = {'supplier': 'mouser', 'order_number': '21421337', 'manufacturer': 'STMicro', 'quantity': 32}
        self.check(code(*MOUSER, end='\x1e\x04'), manufacturer_part_number='LDK320ADU33R', **expected)
        self.check(code(*MOUSER, start='>[)>06\x1d'), **expected)
        # The customer's own number is of no use to find the order.
        self.check(code('KP0-1337', *MOUSER[1:]), order_number='', manufacturer_part_number='LDK320ADU33R')

    def test_lcsc_labels(self):
        self.check(
            '{pbn:PICK211019100003,on:SO2110190475,pc:C393099,pm:RLM10JTSMR010,qty:100,mc:,cc:1,pdi:48666438,hp:0}',
            supplier='lcsc',
            order_number='SO2110190475',
            supplier_part_number='C393099',
            manufacturer_part_number='RLM10JTSMR010',
            quantity=100,
        )
        # Older ones only have LCSC's number, and a value can have a comma or a colon.
        self.check('{pbn:PICK1,on:SO1,pc:C312270}', manufacturer_part_number='C312270', quantity=0)
        self.check(
            '{pc:c1,pm:A,B:1/4W,qty:5}', supplier_part_number='C1', manufacturer_part_number='A,B:1/4W', quantity=5
        )

    def test_a_label_without_a_part_still_has_the_order(self):
        self.check(code('1K72991337', '10K85781337'), order_number='72991337', manufacturer_part_number='', quantity=0)

    def test_other_barcodes_are_left_out(self):
        others = ('', 'https://www.digikey.com', '{pbn:PICK1,on:SO1,qty:2}', '{"pc": "C1"}', 'PWBP-302 1PWBP-302 Q1')
        for text in (*others, code('1PABC', 'Q5', '1TLOT'), code('11ZPICK'), code('?', '1K')):
            with self.subTest(text=text):
                self.assertIsNone(read_label(text))
        self.check(code('1K72991337', '1PABC', 'Q1x'), quantity=0)


class ScanTests(MouserTestCase):
    def bags(self, *codes):
        token = self.post('orders/bags', {'codes': codes})['token']
        return token, self.get('orders/review', token=token)

    def test_labels_are_read_in_order(self):
        labels = self.post('orders/labels', {'codes': [code(*MOUSER), 'x', code(*DIGIKEY)]})['labels']
        self.assertEqual([label and label['supplier'] for label in labels], ['mouser', None, 'digikey'])
        for codes in (None, 'x', [1], ['x'] * 101):
            self.refused('POST', 'orders/labels', {'codes': codes})

    def test_mouser_bags_are_imported_without_the_key_for_orders(self):
        self.online(mouser=FakeMouser(part('RC-10K'), part('RC-22K')))
        self.connect(order_key='')
        self.assertFalse(self.suppliers()['mouser']['can_read_orders'])
        self.add_part('RC-22K', quantity=5)
        first = code('K1', '14K1', '1PRC-10K', 'Q25', '1VExample Inc.')
        second = code('K1', '14K2', '1PRC-22K', 'Q7', '1VExample Inc.')
        # The same photo twice is one bag. Another bag of a part adds to it.
        more = code('K2', '14K1', '1PRC-10K', 'Q5', '1VExample Inc.')
        token, review = self.bags(first, second, first, more)
        self.assertEqual(review['lookup_error'], '')
        one, two = review['rows']
        self.assertEqual((one['form']['quantity'], one['form']['size_code'], one['action']), ('30', '0603', 'new'))
        self.assertEqual([source['order'] for source in one['line']['sources']], ['order 1', 'order 2'])
        self.assertEqual((two['form']['quantity'], two['action'], two['target_id']), ('7', 'update', 'RC-22K'))
        lines = [{**row['form'], 'action': row['action'], 'target_id': row['target_id']} for row in (one, two)]
        self.post('orders/commit', {'token': token, 'lines': lines})
        self.assertEqual([self.part(name)['quantity'] for name in ('RC-10K', 'RC-22K')], [30, 12])

    def test_digikey_bags_are_imported_with_and_without_a_connection(self):
        text = code('PRC-10K-CUT-ND', '1PRC-10K', '1K5', 'Q10', '11ZPICK')
        _token, review = self.bags(text)
        form = review['rows'][0]['form']
        self.assertEqual((form['id'], form['description'], form['quantity']), ('RC-10K', 'RC-10K', '10'))
        self.online(digikey=FakeDigiKey(product('RC-10K')))
        self.call('PUT', 'settings/digikey', data={'client_id': 'ID', 'client_secret': 'very-secret'})
        _token, review = self.bags(text)
        self.assertEqual(review['rows'][0]['form']['description'], 'DESCRIPTION OF RC-10K')

    def test_bags_that_cannot_be_imported(self):
        self.assertIn('at least one bag', self.refused('POST', 'orders/bags', {'codes': ['x', code('1K5')]}))
        self.assertIn('Turn on Mouser', self.refused('POST', 'orders/bags', {'codes': [code(*MOUSER)]}))
        both = [code(*MOUSER), code(*DIGIKEY)]
        self.assertIn('separately', self.refused('POST', 'orders/bags', {'codes': both}))


if __name__ == '__main__':
    unittest.main()
