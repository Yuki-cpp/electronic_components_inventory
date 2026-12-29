"""Parts, the matrices, dropdown lists and the parts list's columns and categories."""

import io
import sqlite3
import unittest
from contextlib import closing

from helpers import CAPACITOR, RESISTOR, AppTestCase

from component_inventory import __version__
from component_inventory.categories import split_category


def cells(matrix):
    """Return the column names, and the totals of each row. Cells without parts are None."""
    rows = {row['label']: [cell['total'] if cell['parts'] else None for cell in row['cells']] for row in matrix['rows']}
    return matrix['columns'], rows


class PartTests(AppTestCase):
    def add_resistor(self, part_id, **fields):
        return self.add_part(part_id, **{**RESISTOR, **fields})

    def edit(self, part_id, status=None, **fields):
        return self.call('PUT', 'part', status, {'component_type': 'Others', 'description': 'x', **fields}, id=part_id)

    def test_new_inventory_is_empty_and_an_id_is_required(self):
        overview = self.overview()
        self.assertEqual(overview['version'], __version__)
        self.assertEqual(overview['counts'], {'parts': 0, 'low': 0, 'refill': 0, 'library': 0, 'projects': 0})
        reply = self.call('POST', 'parts', 400, {'component_type': 'Others', 'quantity': '2'})
        self.assertEqual(reply['errors'], ['Part ID / MPN is required.', 'Description is required.'])

    def test_duplicate_part_id_is_rejected(self):
        self.add_part('CONN-HEADER-4P')
        self.assertIn('already exists', self.add_part('conn-header-4p', 400)['error'])

    def test_resistor_creation_and_specification_filters(self):
        reply = self.add_resistor(
            'CRCW060310K0FKEA', category='Audio board', custom_fields=[{'name': 'Reel', 'value': 'R-17'}]
        )
        self.assertEqual(reply['message'], 'CRCW060310K0FKEA was added.')
        found = self.get('parts', component_type='Resistors', resistance_ohm='10000', size_code='0603')
        (part,) = found['parts']
        self.assertEqual(dict(part['specs'])['Resistance'], '10 kΩ')
        self.assertEqual(part['custom_fields'], [{'name': 'Reel', 'value': 'R-17'}])
        self.assertEqual(self.listed(category='audio'), ['CRCW060310K0FKEA'])
        self.assertIn(['Resistance (Ω)', '10000'], found['filters'])

    def test_resistance_suffixes_are_normalized_for_creation_and_search(self):
        for part_id, value in (('A', '10.5k'), ('B', '10K'), ('C', '1M'), ('D', '12000')):
            self.add_resistor(part_id, resistance_ohm=value)
        for value, expected in (('10500', 'A'), ('10.5K', 'A'), ('10k', 'B'), ('1000000', 'C')):
            with self.subTest(value=value):
                self.assertEqual(self.listed(component_type='Resistors', resistance_ohm=value), [expected])
        self.assertIn('valid number', self.add_part('BAD', 400, **{**RESISTOR, 'resistance_ohm': '10.5kk'})['error'])
        self.assertIn('valid number', self.get('parts', resistance_ohm='abc')['errors'][0])

    def test_capacitor_search_normalizes_units_and_formats_title(self):
        self.add_part('CAP', **{**CAPACITOR, 'capacitance': '0.1', 'capacitance_unit': 'uF'})
        (part,) = self.get('parts', component_type='Capacitors', capacitance='100', capacitance_unit='nF')['parts']
        self.assertEqual(dict(part['specs'])['Capacitance'], '0.1 μF')
        self.assertEqual(self.listed(capacitance='100000', capacitance_unit='pF'), ['CAP'])

    def test_invalid_component_is_not_saved_and_every_mistake_is_told(self):
        reply = self.add_part('BAD', 400, **{**RESISTOR, 'quantity': '-2', 'resistance_ohm': '-10'})
        self.assertIn('Quantity must be a whole number greater than or equal to zero.', reply['errors'])
        self.assertIn('Resistance must be zero or greater.', reply['errors'])
        self.assertIn('at most', self.add_part('BAD', 400, quantity='99999999999999999999')['error'])
        self.assertIn('valid component type', self.add_part('BAD', 400, component_type='Toys')['error'])
        self.assertIn(
            'needs both a name and a value', self.add_part('BAD', 400, custom_fields=[{'name': 'x'}])['error']
        )
        self.assertEqual(self.listed(), [])

    def test_stock_adjustments_cannot_underflow_and_zero_stock_is_kept(self):
        self.add_part('A', quantity=1)
        self.assertIn('below zero', self.refused('POST', 'part/stock', {'delta': -2}, id='A'))
        self.assertEqual(self.post('part/stock', {'delta': '-1'}, id='A')['quantity'], 0)
        self.assertEqual(self.part('A')['quantity'], 0)
        self.assertEqual(self.post('part/stock', {'delta': 3}, id='A')['quantity'], 3)
        for wrong in (0, '', 'x', 1.5, 10**30, 10**9):
            with self.subTest(delta=wrong):
                self.refused('POST', 'part/stock', {'delta': wrong}, id='A')
        self.assertEqual(self.part('A')['quantity'], 3)

    def test_database_reset_requires_confirmation_and_clears_all_components(self):
        self.add_part('A')
        self.delete('part', id='A')
        self.add_part('B')
        for wrong in ({}, {'confirm': 'yes'}):
            self.assertIn('cancelled', self.refused('POST', 'settings/reset', wrong))
        self.assertEqual(self.listed(), ['B'])
        self.assertIn('has been reset', self.post('settings/reset', {'confirm': 'RESET'})['message'])
        self.assertEqual((self.listed(), self.get('deleted')['parts']), ([], []))

    def test_any_part_id_can_be_restocked_edited_and_deleted(self):
        for part_id in ('MCP2551-I/SN', '/odd//id/', 'a/stock', '50% & #1?', '..', 'Ω µ 日本'):
            with self.subTest(part_id=part_id):
                self.add_part(part_id)
                self.assertEqual(self.post('part/stock', {'delta': 1}, id=part_id)['quantity'], 5)
                self.edit(part_id, id=part_id, quantity=7)
                self.assertEqual(self.part(part_id)['quantity'], 7)
                self.assertIn('was deleted', self.delete('part', id=part_id)['message'])
                self.assertEqual(self.listed(), [])

    def test_zero_ohm_resistor_is_accepted_with_or_without_tolerance(self):
        self.add_resistor('JUMPER-1', resistance_ohm='0', tolerance_percent='')
        self.add_resistor('JUMPER-2', resistance_ohm=0)
        self.assertEqual(self.listed(component_type='Resistors', resistance_ohm='0'), ['JUMPER-1', 'JUMPER-2'])
        for fields in ({'resistance_ohm': '-1'}, {'tolerance_percent': ''}):
            self.add_part('BAD', 400, **{**RESISTOR, **fields})

    def test_edit_is_prefilled_and_saves_every_field_including_the_id(self):
        fields = [{'name': 'Bin', 'value': 'A1'}, {'name': 'Note', 'value': 'old note'}]
        self.add_part('CAP-OLD', **CAPACITOR, custom_fields=fields)
        form = self.get('part', id='CAP-OLD')['form']
        self.assertEqual((form['capacitance'], form['capacitance_unit']), ('0.1', 'uF'))
        self.assertEqual(form['custom_fields'], fields)
        # What the form gets can be sent back as it is.
        self.edit('CAP-OLD', **form)
        self.assertEqual(self.get('part', id='CAP-OLD')['form'], form)

        saved = self.edit(
            'CAP-OLD',
            id='CAP/NEW',
            description='New text',
            component_type='Capacitors',
            quantity='9',
            category='Filters',
            capacitance='4.7',
            capacitance_unit='uF',
            capacitor_type='X5R',
            tolerance_percent='5',
            voltage_v='16',
            size_code='0805',
            custom_fields=[{'name': 'Bin', 'value': 'B2'}],
        )
        self.assertEqual(saved['id'], 'CAP/NEW')
        (part,) = self.get('parts')['parts']
        expected = {
            'id': 'CAP/NEW',
            'description': 'New text',
            'quantity': 9,
            'category': 'Filters',
            'capacitance_pf': '4700000',
            'capacitor_type': 'X5R',
            'tolerance_percent': '5',
            'voltage_v': '16',
            'size_code': '0805',
            'custom_fields': [{'name': 'Bin', 'value': 'B2'}],
        }
        self.assertEqual({key: part[key] for key in expected}, expected)

    def test_edit_rejects_duplicate_ids_and_invalid_values_without_saving(self):
        self.add_part('FIRST')
        self.add_part('SECOND')
        for data in ({'id': 'first', 'quantity': '1'}, {'id': 'SECOND', 'quantity': '-1'}):
            self.edit('SECOND', 400, **data)
        self.assertEqual(self.part('SECOND')['quantity'], 4)
        self.edit('SECOND', id='Second', quantity=4)
        self.edit('NOPE', 404, id='NOPE', quantity=4)
        self.refused('DELETE', 'part', status=404, id='NOPE')
        self.refused('GET', 'part', status=404)

    def test_deleted_part_can_be_restored_once(self):
        self.add_resistor('R/1', location='Drawer A3', datasheet_url='https://example.com/r.pdf')
        self.post('library/items', {'id': 'R/1'})
        self.call('POST', 'part/files', files={'files': [(io.BytesIO(b'%PDF-1.7 x'), 'r.pdf')]}, id='R/1')
        before = self.get('parts')
        undo = {'ids': self.delete('part', id='R/1')['deleted']}
        self.assertEqual([part['component_id'] for part in self.get('deleted')['parts']], ['R/1'])
        self.assertEqual(self.listed(), [])

        self.add_resistor('r/1')
        self.assertIn('exists again', self.refused('POST', 'deleted/restore', undo, 409))
        self.delete('part', id='r/1')
        reply = self.post('deleted/restore', undo)
        self.assertEqual((reply['message'], reply['restored']), ('R/1 was restored.', ['R/1']))
        self.assertEqual(self.get('parts'), before)
        self.assertEqual(self.client.get('/api/part/datasheet?id=R/1').data, b'%PDF-1.7 x')
        self.assertIn('can no longer be restored', self.refused('POST', 'deleted/restore', undo, 409))
        self.assertIn('can no longer be restored', self.refused('POST', 'deleted/restore', {}, 409))

    def test_only_the_latest_deleted_parts_are_kept(self):
        for number in range(22):
            self.add_part(f'OLD-{number}')
            self.delete('part', id=f'OLD-{number}')
        kept = [part['component_id'] for part in self.get('deleted')['parts']]
        self.assertEqual(kept, [f'OLD-{number}' for number in range(21, 1, -1)])

    def test_location_is_saved_searched_and_suggested(self):
        self.add_part('HERE', location=' Drawer A3 ')
        self.add_part('THERE', location='Box 1')
        self.assertEqual(self.listed(location='drawer'), ['HERE'])
        self.assertEqual(self.overview()['suggestions']['locations'], ['Box 1', 'Drawer A3'])

    def test_datasheet_link_must_be_a_web_address(self):
        for link in ('javascript:alert(1)', 'C:\\a.pdf', 'https://a b'):
            self.assertIn('must start with http', self.add_part('X', 400, datasheet_url=link)['error'])

    def test_new_types_check_their_specs_and_can_be_edited(self):
        for data in (
            {'component_type': 'Inductors', 'inductance': '0', 'inductance_unit': 'uH', 'size_code': '1'},
            {'component_type': 'Inductors', 'inductance': '1', 'inductance_unit': 'x', 'size_code': '1'},
            {'component_type': 'LEDs', 'size_code': '0603'},
            {'component_type': 'Diodes', 'diode_type': 'Other', 'voltage_v': '5', 'size_code': 'SMA'},
            {'component_type': 'Diodes', 'diode_type': 'Zener', 'size_code': 'SMA'},
        ):
            with self.subTest(data=data):
                self.add_part('X', 400, **data)
        inductor = {'component_type': 'Inductors', 'inductance': '4.7', 'inductance_unit': 'uH', 'size_code': '1210'}
        self.add_part('L', **inductor, current_a='2')
        self.assertEqual(self.get('part', id='L')['form']['inductance'], '4.7')
        self.edit('L', id='L', component_type='LEDs', quantity=1, led_color='Red', size_code='0402')
        part = self.part('L')
        self.assertEqual((part['led_color'], part['inductance_nh'], part['current_a']), ('Red', None, None))

    def test_old_databases_are_upgraded_without_losing_anything(self):
        database = self.folder / 'old.sqlite3'
        with closing(sqlite3.connect(database)) as db:
            db.executescript("""
                CREATE TABLE components (
                    id TEXT PRIMARY KEY,
                    component_type TEXT NOT NULL CHECK (component_type IN ('Resistors', 'Capacitors', 'Others')),
                    category TEXT, quantity INTEGER NOT NULL CHECK (quantity >= 0), resistance_ohm TEXT,
                    tolerance_percent TEXT, power_w TEXT, capacitance_pf TEXT, capacitor_type TEXT, voltage_v TEXT,
                    size_code TEXT
                );
                CREATE TABLE component_fields (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, value TEXT NOT NULL
                );
                INSERT INTO components (id, component_type, quantity)
                    VALUES ('OLD', 'Others', 3), ('PLAIN', 'Others', 1);
                INSERT INTO component_fields (component_id, name, value)
                    VALUES ('OLD', 'DigiKey Description', 'IC OLD');
            """)
        self.database = database
        for _start in range(2):
            self.restart()
            parts = {part['id']: part for part in self.get('parts')['parts']}
            self.assertEqual((parts['OLD']['description'], parts['OLD']['quantity']), ('IC OLD', 3))
            self.assertEqual(parts['OLD']['custom_fields'], [{'name': 'DigiKey Description', 'value': 'IC OLD'}])
            self.assertEqual(parts['PLAIN']['description'], '')
        self.add_part('NEW', component_type='LEDs', led_color='Red', size_code='1')
        self.delete('part', id='OLD')
        self.assertCountEqual(self.listed(), ['NEW', 'PLAIN'])
        self.assertEqual(self.rows('SELECT * FROM component_fields'), [])
        with closing(sqlite3.connect(database)) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute('UPDATE components SET quantity = -1')

    def test_description_is_required_and_searchable(self):
        self.assertIn('Description is required.', self.add_part('X1', 400, description='  ')['error'])
        self.add_part('X2', description='IC REG LINEAR 3.3V')
        self.add_part('X3', description='CONN RCPT')
        self.assertEqual(self.listed(description='linear'), ['X2'])

    def test_table_columns_follow_the_part_type(self):
        self.add_resistor('R1', resistance_ohm='4.7k')
        self.add_part('MCU', category='Integrated Circuits - Microcontrollers')
        self.add_part('D1', component_type='Diodes', diode_type='Zener', voltage_v='5.1', size_code='SOD-123')
        schottky = {'diode_type': 'Schottky', 'voltage_v': '40', 'current_a': '1', 'size_code': 'SMA'}
        self.add_part('D2', component_type='Diodes', **schottky)

        table = self.get('parts')
        self.assertEqual(table['columns'], ['Type'])
        shown = {part['id']: part['cells'][0][0] for part in table['parts']}
        self.assertEqual(shown, {'R1': 'Resistor', 'MCU': 'Microcontrollers', 'D1': 'Diode', 'D2': 'Diode'})

        table = self.get('parts', component_type='Resistors')
        self.assertEqual(table['columns'], ['Resistance', 'Power', 'Tolerance', 'Size'])
        self.assertEqual(table['parts'][0]['cells'][0], ['4.7 kΩ', '4700'])

        table = self.get('parts', component_type='Diodes')
        self.assertEqual(
            set(table['columns']), {'Diode type', 'Zener voltage', 'Max reverse voltage', 'Current', 'Size'}
        )
        self.assertIn(['', ''], table['parts'][0]['cells'])
        self.assertEqual(self.get('parts', id='MCU')['columns'], ['Type'])

    def test_search_box_matches_every_word_anywhere(self):
        self.add_resistor('R1', description='RES 10K', location='Drawer A3')
        self.add_part('MCU', description='IC', custom_fields=[{'name': 'Manufacturer', 'value': 'Microchip'}])
        for query, expected in (
            ('drawer 10k', ['R1']),
            ('microCHIP', ['MCU']),
            ('r1', ['R1']),
            ('10k microchip', []),
            ('%', []),
            (' ', ['MCU', 'R1']),
        ):
            with self.subTest(query=query):
                self.assertCountEqual(self.listed(q=query), expected)

    def tree(self, **query):
        """Return {label: node} for the whole category tree."""
        found = {}

        def add(nodes):
            for node in nodes:
                found[node['label']] = node
                add(node['children'])

        add(self.get('parts', **query)['tree'])
        return found

    def test_category_tree_counts_and_filters_every_level(self):
        self.add_part('MCU', category='integrated circuits - Microcontrollers')
        self.add_part('LDO', category='Integrated Circuits - Regulators - Linear, LDO')
        self.add_part('LOOSE')
        self.add_resistor('R1', category='Resistors - Chip Resistor')
        self.add_resistor('R2', category='Audio & video')
        self.add_resistor('R3')

        tree = self.tree()
        self.assertEqual(
            {label: node['count'] for label, node in tree.items()},
            {
                'Integrated Circuits': 2,
                'Microcontrollers': 1,
                'Regulators': 1,
                'Linear, LDO': 1,
                'Resistors': 3,
                'Audio & video': 1,
                'Chip Resistor': 1,
                'Uncategorized': 1,
            },
        )
        for label, expected in (
            ('Integrated Circuits', ['LDO', 'MCU']),
            ('Linear, LDO', ['LDO']),
            ('Resistors', ['R1', 'R2', 'R3']),
            ('Audio & video', ['R2']),
            ('Uncategorized', ['LOOSE']),
        ):
            with self.subTest(label=label):
                group = tree[label]['group']
                self.assertCountEqual(self.listed(group=group), expected)
                self.assertTrue(self.tree(group=group)[label]['is_selected'])
        found = self.get('parts', id='R1', group='Resistors')
        self.assertEqual((found['total'], len(found['parts'])), (1, 1))


class MatrixTests(AppTestCase):
    def add(self, part_id, kind, **fields):
        self.add_part(part_id, component_type=kind, **fields)

    def add_resistor(self, part_id, **fields):
        self.add_part(part_id, **{**RESISTOR, **fields})

    def matrix(self, kind='Resistors', columns='size'):
        return self.get('matrix', type=kind, columns=columns)

    def test_inductor_matrix_by_size_and_current(self):
        for part_id, value, unit, size, current in (
            ('L1', '10', 'uH', '0805', '500m'),
            ('L2', '0.01', 'mH', '0805', '1.5'),
            ('L3', '470', 'nH', '0603', ''),
        ):
            specs = {'inductance': value, 'inductance_unit': unit, 'size_code': size, 'current_a': current}
            self.add(part_id, 'Inductors', **specs)
        self.assertEqual(cells(self.matrix('Inductors')), (['0603', '0805'], {'470 nH': [4, None], '10 μH': [None, 8]}))
        matrix = self.matrix('Inductors', 'current')
        self.assertEqual(
            cells(matrix), (['0.5 A', '1.5 A', 'Not set'], {'470 nH': [None, None, 4], '10 μH': [4, 4, None]})
        )
        new_part = matrix['rows'][0]['cells'][0]['new_part']
        expected = {'component_type': 'Inductors', 'inductance': '470', 'inductance_unit': 'nH', 'current_a': '0.5'}
        self.assertEqual(new_part, expected)
        found = self.listed(component_type='Inductors', inductance='10000', inductance_unit='nH', current_a='500m')
        self.assertEqual(found, ['L1'])

    def test_led_matrix_groups_colors_in_any_case(self):
        self.add('D1', 'LEDs', led_color='Red', size_code='0603')
        self.add('D2', 'LEDs', led_color='red', size_code='5 mm')
        self.add('D3', 'LEDs', led_color='Blue', size_code='0603')
        self.assertEqual(cells(self.matrix('LEDs')), (['0603', '5 mm'], {'Blue': [4, None], 'Red': [4, 4]}))

    def test_diode_matrices_keep_the_types_apart(self):
        for part_id, kind, voltage, extra in (
            ('Z1', 'Zener', '5.1', {'power_w': '0.5'}),
            ('Z2', 'Zener', '12', {'power_w': '1'}),
            ('S1', 'Schottky', '40', {'current_a': '1'}),
            ('R1', 'Rectifier', '1000', {'current_a': '1'}),
        ):
            self.add(part_id, 'Diodes', diode_type=kind, voltage_v=voltage, size_code='SMA', **extra)
        self.assertEqual(cells(self.matrix('Zener diodes', 'power'))[1], {'5.1 V': [4, None], '12 V': [None, 4]})
        self.assertEqual(cells(self.matrix('Schottky diodes', 'current')), (['1 A'], {'40 V': [4]}))
        self.assertEqual(cells(self.matrix('Rectifier diodes')), (['SMA'], {'1000 V': [4]}))

    def test_resistor_matrix_totals_stock_by_size_or_power(self):
        self.add_resistor('R-A', quantity='100')
        self.add_resistor('R-B', quantity='50', resistance_ohm='10000', power_w='0.25')
        self.add_resistor('R-C', quantity='0', resistance_ohm='0', size_code='0402')
        self.add_resistor('R-D', quantity='7', resistance_ohm='1M', size_code='1206', power_w='0.25')
        self.add_part('NOT-A-RESISTOR')
        matrix = self.matrix()
        columns, rows = cells(matrix)
        self.assertEqual(columns, ['0402', '0603', '1206'])
        self.assertEqual(rows, {'0 Ω': [0, None, None], '10 kΩ': [None, 150, None], '1 MΩ': [None, None, 7]})
        self.assertEqual(list(rows), ['0 Ω', '10 kΩ', '1 MΩ'])
        self.assertEqual([part['id'] for part in matrix['rows'][1]['cells'][1]['parts']], ['R-A', 'R-B'])
        self.assertEqual(
            cells(self.matrix(columns='power')),
            (['0.1 W', '0.25 W'], {'0 Ω': [0, None], '10 kΩ': [100, 50], '1 MΩ': [None, 7]}),
        )

    def test_capacitor_matrix_sorts_values_and_voltages_numerically(self):
        for part_id, value, unit, voltage in (
            ('C1', '100', 'nF', '100'),
            ('C2', '0.1', 'uF', '16'),
            ('C3', '22', 'pF', '6.3'),
        ):
            specs = {'capacitance': value, 'capacitance_unit': unit, 'voltage_v': voltage}
            self.add_part(part_id, **{**CAPACITOR, **specs})
        columns, rows = cells(self.matrix('Capacitors', 'voltage'))
        self.assertEqual(columns, ['6.3 V', '16 V', '100 V'])
        self.assertEqual(list(rows), ['22 pF', '0.1 μF'])
        self.assertEqual(rows['0.1 μF'], [None, 4, 4])
        self.assertEqual(cells(self.matrix('Capacitors'))[1]['0.1 μF'], [8])

    def test_only_sizes_in_use_have_a_column_in_their_usual_order(self):
        self.add_part('C1', **{**CAPACITOR, 'size_code': '0805'})
        self.post('choices/sizes', {'value': '01005'})
        sizes = ['0603', '6 x 6 mm', '10 x 10 mm', 'SOT-23']
        for size in reversed(sizes):
            self.add_resistor(f'R-{size}', size_code=size, quantity='5')
        matrix = self.matrix()
        self.assertEqual(cells(matrix), (sizes, {'10 kΩ': [5, 5, 5, 5]}))
        self.assertEqual(self.matrix('Capacitors')['columns'], ['0805'])

    def test_cells_with_a_part_below_its_minimum_are_marked(self):
        self.add_resistor('R-A', quantity='5', minimum_quantity='6')
        self.add_resistor('R-B', quantity='50')
        self.add_resistor('R-C', quantity='5', size_code='0805')
        self.assertEqual([cell['is_low'] for cell in self.matrix()['rows'][0]['cells']], [True, False])

    def test_empty_matrix_and_unknown_options_fall_back(self):
        matrix = self.matrix('Bogus', 'voltage')
        self.assertEqual((matrix['type'], matrix['columns_by'], matrix['rows']), ('Resistors', 'size', []))

    def test_new_part_from_an_empty_cell_is_filled_in(self):
        self.add_part('C1', **{**CAPACITOR, 'capacitance': '4.7', 'voltage_v': '16'})
        self.add_part('C2', **{**CAPACITOR, 'capacitance': '1', 'capacitance_unit': 'uF'})
        new_part = self.matrix('Capacitors', 'voltage')['rows'][0]['cells'][1]['new_part']
        expected = {'component_type': 'Capacitors', 'capacitance': '4.7', 'capacitance_unit': 'nF', 'voltage_v': '50'}
        self.assertEqual(new_part, expected)


class ChoiceTests(AppTestCase):
    def add_choice(self, name, value, status=None):
        return self.post(f'choices/{name}', {'value': value}, status)

    def remove(self, name, value, status=None, **query):
        return self.delete(f'choices/{name}', status, value=value, **query)

    def suggestions(self):
        return self.overview()['suggestions']

    def column(self, name, *ids):
        return [self.part(part_id)[name] for part_id in ids]

    def test_dropdown_values_are_added_without_a_part(self):
        for name, value in (
            ('categories', 'Connectors'),
            ('sizes', '1206'),
            ('locations', 'Drawer <9>'),
            ('custom_field_names', 'Supplier'),
            ('led_colors', 'Pink'),
        ):
            with self.subTest(list=name):
                self.assertIn(f'“{value}”.', self.add_choice(name, f'  {value} ')['message'])
                self.assertIn('is already in the list', self.add_choice(name, value.upper(), 400)['error'])
                self.assertIn(value, self.suggestions()[name])
                self.assertIn(f'Removed “{value}”.', self.remove(name, value.lower())['message'])
                self.assertNotIn(value, self.suggestions()[name])
                self.assertIn('is not in the list any more', self.remove(name, value, 404)['error'])
        self.assertIn('Enter a size.', self.add_choice('sizes', ' ', 400)['error'])
        self.assertIn('at most 200 characters', self.add_choice('sizes', 'x' * 201, 400)['error'])
        self.get('choices/x', 404)
        self.add_choice('other', 'x', 404)

    def test_removed_led_color_stays_removed_after_a_restart(self):
        self.remove('led_colors', 'Amber')
        self.restart()
        colors = self.suggestions()['led_colors']
        self.assertNotIn('Amber', colors)
        self.assertIn('Red', colors)

    def test_required_values_in_use_cannot_be_removed(self):
        self.add_part('R1', **RESISTOR)
        self.add_part('D1', component_type='LEDs', led_color='Red', size_code='0603')
        error = self.remove('sizes', '0603', 400, confirmed='2+0')['error']
        self.assertIn('“0603” cannot be removed', error)
        self.assertIn('2 parts use it: D1, R1.', error)
        self.assertIn('1 part uses it: D1.', self.remove('led_colors', 'red', 400)['error'])
        self.assertIn('0603', self.suggestions()['sizes'])
        self.assertEqual(self.column('size_code', 'R1'), ['0603'])

    def test_optional_values_are_cleared_from_parts_after_confirming(self):
        fields = [{'name': 'Supplier', 'value': 'DigiKey'}, {'name': 'Note', 'value': 'Keep'}]
        self.add_part('R1', category='Chips', location='A1', custom_fields=fields)
        self.add_part('R2', category='chips', location='A2')
        self.add_part('R3', category='Other', location='A1')

        confirm = self.remove('categories', 'Chips', 409)['confirm']
        self.assertEqual((confirm['title'], confirm['confirmed']), ('Remove “Chips”?', '2+0'))
        self.assertIn('This category will be cleared from 2 parts: R1, R2.', confirm['effects'])
        self.remove('categories', 'Chips', 409, confirmed='1+0')
        self.assertEqual(self.column('category', 'R1'), ['Chips'])
        self.assertIn('cleared it from 2 parts', self.remove('categories', 'Chips', confirmed='2+0')['message'])
        self.assertEqual(self.column('category', 'R1', 'R2', 'R3'), [None, None, 'Other'])

        self.remove('locations', 'A1', confirmed='2+0')
        self.assertEqual(self.column('location', 'R1', 'R2', 'R3'), [None, 'A2', None])

        confirm = self.remove('custom_field_names', 'Supplier', 409)['confirm']
        self.assertIn('This field and its value will be deleted from 1 part: R1.', confirm['effects'])
        self.remove('custom_field_names', 'Supplier', confirmed='1+0')
        self.assertEqual(self.part('R1')['custom_fields'], [{'name': 'Note', 'value': 'Keep'}])
        self.assertEqual(self.part('R1')['quantity'], 4)

    def test_category_levels_are_split_at_separate_dashes_and_slashes(self):
        for text, levels in (
            ('Integrated Circuits - Drivers, Receivers', ['Integrated Circuits', 'Drivers, Receivers']),
            ('A / B › C – D', ['A', 'B', 'C', 'D']),
            ('Interface - I/O Expanders', ['Interface', 'I/O Expanders']),
            ('D-Sub, D-Shaped Connectors', ['D-Sub, D-Shaped Connectors']),
            ('Isolators - Isolators - Gate Drivers', ['Isolators', 'Gate Drivers']),
            (' - A -  - B  b / ', ['A', 'B b']),
            (' - ', []),
            (None, []),
        ):
            with self.subTest(text=text):
                self.assertEqual(split_category(text), levels)

    def test_typed_and_searched_categories_have_levels(self):
        self.add_part('A', category='Chips / Drivers, Receivers')
        self.add_part('B', category='Chips › Drivers, Receivers › Fast')
        stored = ['Chips - Drivers, Receivers', 'Chips - Drivers, Receivers - Fast']
        self.assertEqual(self.column('category', 'A', 'B'), stored)
        self.assertEqual(
            self.suggestions()['categories'],
            ['Chips', 'Chips › Drivers, Receivers', 'Chips › Drivers, Receivers › Fast'],
        )
        for query in ('Chips › Drivers', 'chips - drivers', 'Chips / Drivers, Receivers'):
            self.assertCountEqual(self.listed(category=query), ['A', 'B'])
        self.assertEqual(self.get('part', id='A')['form']['category'], 'Chips › Drivers, Receivers')

    def test_older_categories_are_converted_at_the_start(self):
        self.add_part('A', category='x')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE components SET category = 'Chips / Drivers'")
            db.execute("INSERT INTO choices VALUES ('categories', 'Chips / Memory')")
            db.execute("INSERT INTO choices VALUES ('sizes', '1 / 4')")
        self.restart()
        self.assertEqual(self.column('category', 'A'), ['Chips - Drivers'])
        saved = [row['value'] for row in self.rows("SELECT value FROM choices WHERE list != 'led_colors'")]
        self.assertCountEqual(saved, ['Chips - Memory', '1 / 4'])

    def test_removing_a_subcategory_moves_its_parts_up(self):
        self.add_part('A', category='Chips - Logic - Gates')
        self.add_part('B', category='chips - logic')
        self.add_part('C', category='Chips - Memory')
        self.add_choice('categories', 'Chips / Logic / Empty')
        (chips,) = self.get('choices/categories')['tree']
        self.assertEqual((chips['label'], chips['parts']), ('Chips', 3))
        self.assertEqual([child['label'] for child in chips['children']], ['Logic', 'Memory'])
        confirm = self.remove('categories', 'Chips - Logic', 409)['confirm']
        self.assertEqual(confirm['title'], 'Remove “Chips › Logic”?')
        self.assertIn('2 subcategories below it will be removed too.', confirm['effects'])
        self.assertIn('2 parts will move up to “Chips”: A, B.', confirm['effects'])
        message = self.remove('categories', 'Chips - Logic', confirmed='2+2')['message']
        self.assertEqual(message, 'Removed “Chips › Logic” and moved 2 parts to “Chips”.')
        categories = [category.casefold() for category in self.column('category', *'ABC')]
        self.assertEqual(categories, ['chips', 'chips', 'chips - memory'])
        self.assertEqual(self.suggestions()['categories'], ['Chips', 'Chips › Memory'])
        self.remove('categories', 'Chips', confirmed='3+1')
        self.assertEqual(self.column('category', *'ABC'), [None] * 3)
        self.assertEqual(self.suggestions()['categories'], [])

        # The category above stays when its only, unused subcategory goes.
        self.add_choice('categories', 'New - Below')
        self.remove('categories', 'New - Below')
        self.assertEqual(self.suggestions()['categories'], ['New'])

    def test_long_lists_are_sorted_and_grouped(self):
        for size in ('SOT-23', '1206', '6 x 6 mm', '0402', '10 mm', '5 mm', 'DO-41'):
            self.add_choice('sizes', size)
        reply = self.get('choices/sizes')
        self.assertEqual(
            [(group['title'], [choice['value'] for choice in group['choices']]) for group in reply['groups']],
            [
                ('Chip sizes', ['0402', '1206']),
                ('Dimensions', ['5 mm', '6 x 6 mm', '10 mm']),
                ('Packages', ['DO-41', 'SOT-23']),
            ],
        )
        self.assertEqual({entry['name']: entry['count'] for entry in reply['lists']}['sizes'], 7)
        for name in ('categories', 'locations', 'custom_field_names', 'led_colors'):
            self.assertEqual(self.get(f'choices/{name}')['name'], name)


if __name__ == '__main__':
    unittest.main()
