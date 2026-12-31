"""Comparing two versions of a project."""

from decimal import Decimal
from unittest.mock import patch

from helpers import RESISTOR, AppTestCase

from component_inventory.project_compare import designators, stem


class CompareTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.add_part('R10K', quantity=10, **RESISTOR)
        self.add_part('R4K7', quantity=10, **{**RESISTOR, 'resistance_ohm': '4.7k'})
        for part in ('LDO', 'BUCK', 'MCU', 'USB'):
            self.add_part(part, quantity=5)
        self.old = self.post('projects', {'name': 'Board'})['id']
        self.lines = self.add(self.old, [('LDO', 1, 'U1'), ('MCU', 1, 'U2'), ('R10K', 4, 'R1–R4'), ('USB', 1, '')])
        self.battery = self.rail(self.old, 'Battery', 'source', '5', battery_mah='1000', usable_percent='100')
        self.logic = self.rail(self.old, '3.3 V', 'linear', '3.3', fed_by=str(self.battery))
        self.draw(self.old, self.lines[1], self.logic, '100 mA', '0', '50')
        self.new = self.post(f'projects/{self.old}/copy', {'name': 'Board v2'})['id']

    def add(self, project, parts):
        rows = [{'component_id': part, 'quantity': quantity, 'note': note} for part, quantity, note in parts]
        return self.post(f'projects/{project}/parts', {'parts': rows})['ids']

    def rail(self, project, name, kind, voltage, **more):
        data = {'name': name, 'kind': kind, 'voltage_v': voltage, **more}
        return self.post(f'projects/{project}/power/rails', data)['id']

    def draw(self, project, line, rail, active, asleep, percent):
        data = {'rail_id': rail, 'current_a': active, 'sleep_current_a': asleep, 'active_percent': percent}
        self.call('PATCH', f'projects/{project}/power/loads/{line}', None, data)

    def line(self, project, part):
        lines = self.get(f'projects/{project}')['lines']
        return next(line['id'] for line in lines if line['part_number'] == part)

    def remove(self, project, part):
        self.delete(f'projects/{project}/parts/{self.line(project, part)}')

    def compare(self, first=None, second=None):
        return self.get('projects/compare', first=first or self.old, second=second or self.new)

    def changes(self, found, rows='parts'):
        return {
            (row['change'], *(row[side] and row[side]['part_number'] for side in ('first', 'second')))
            for row in found[rows]
            if row['change'] != 'same'
        }

    def test_a_fresh_copy_is_the_same_in_everything(self):
        found = self.compare()
        self.assertEqual({row['change'] for row in found['parts']}, {'same'})
        self.assertTrue(all(row['is_same'] for row in found['rails'] + found['draws']))
        names = ('pieces', 'different_parts', 'missing', 'power_w', 'average_w', 'heat_w', 'battery_hours')
        for name in names:
            self.assertEqual(found['first'][name], found['second'][name], name)
        self.assertEqual(found['first']['pieces'], 7)

    def test_parts_are_replaced_added_removed_and_changed(self):
        self.remove(self.new, 'LDO')
        self.remove(self.new, 'USB')
        self.add(self.new, [('BUCK', 1, 'U1'), ('R4K7', 2, 'R5, R6')])
        self.call('PATCH', f'projects/{self.new}/parts/{self.line(self.new, "R10K")}', None, {'quantity': 3})
        self.assertEqual(
            self.changes(self.compare()),
            {
                ('replaced', 'LDO', 'BUCK'),
                ('removed', 'USB', None),
                ('added', None, 'R4K7'),
                ('quantity', 'R10K', 'R10K'),
            },
        )

    def test_the_only_new_part_of_a_type_replaces_the_only_removed_one(self):
        self.remove(self.new, 'R10K')
        self.add(self.new, [('R4K7', 4, '')])
        self.assertEqual(self.changes(self.compare()), {('replaced', 'R10K', 'R4K7')})
        # Parts of no known type can be anything.
        self.remove(self.new, 'USB')
        self.add(self.new, [('BUCK', 1, '')])
        self.assertIn(('removed', 'USB', None), self.changes(self.compare()))
        # Other designators are other places on the board.
        self.remove(self.new, 'R4K7')
        self.add(self.new, [('R4K7', 4, 'R7')])
        self.assertIn(('added', None, 'R4K7'), self.changes(self.compare()))

    def test_heat_and_battery_life_differ(self):
        rail = next(rail for rail in self.get(f'projects/{self.new}/power')['rails'] if rail['name'] == '3.3 V')
        self.draw(self.new, self.line(self.new, 'MCU'), rail['id'], '100 mA', '0', '10')
        found = self.compare()
        # 100 mA half of the time from 1000 mAh, and then a tenth of it.
        self.assertAlmostEqual(found['first']['battery_hours'], 20)
        self.assertAlmostEqual(found['second']['battery_hours'], 100)
        self.assertAlmostEqual(found['first']['heat_w'], 0.17)
        self.assertAlmostEqual(found['first']['power_w'], 0.5)
        self.assertAlmostEqual(found['second']['average_w'], 0.05)
        [draw] = found['draws']
        self.assertFalse(draw['is_same'])
        self.assertAlmostEqual(draw['first']['average_a'], 0.05)
        self.assertAlmostEqual(draw['second']['average_a'], 0.01)

    def test_a_part_that_replaces_another_is_beside_it_in_what_they_draw(self):
        rail = next(rail for rail in self.get(f'projects/{self.new}/power')['rails'] if rail['name'] == '3.3 V')
        self.remove(self.new, 'MCU')
        [line] = self.add(self.new, [('BUCK', 1, 'U2')])
        self.draw(self.new, line, rail['id'], '20 mA', '0', '100')
        [draw] = self.compare()['draws']
        self.assertEqual((draw['first']['part_number'], draw['second']['part_number']), ('MCU', 'BUCK'))

    def test_rails_are_matched_by_name_and_then_by_voltage(self):
        rails = {rail['name']: rail for rail in self.get(f'projects/{self.new}/power')['rails']}
        path = f'projects/{self.new}/power/rails'
        # The source becomes another one, the 3.3 V rail gets another name, and a new one has the old name's voltage.
        self.call('PUT', f'{path}/{rails["Battery"]["id"]}', None, {'name': 'USB', 'kind': 'source', 'voltage_v': '9'})
        data = {'name': 'Logic', 'kind': 'linear', 'voltage_v': '3.3', 'fed_by': str(rails['Battery']['id'])}
        self.call('PUT', f'{path}/{rails["3.3 V"]["id"]}', None, data)
        self.rail(self.new, '1.8 V', 'linear', '1.8', fed_by=str(rails['3.3 V']['id']))
        pairs = [
            tuple(row[side] and row[side]['name'] for side in ('first', 'second')) for row in self.compare()['rails']
        ]
        self.assertEqual(pairs, [('Battery', 'USB'), ('3.3 V', 'Logic'), (None, '1.8 V')])
        self.assertIsNone(self.compare()['second']['battery_hours'])

    def test_projects_without_power_have_no_figures(self):
        empty = self.post('projects', {'name': 'Empty'})['id']
        found = self.compare(self.old, empty)['second']
        self.assertEqual([found[name] for name in ('power_w', 'heat_w', 'battery_hours', 'pieces')], [None] * 3 + [0])

    def test_the_parts_of_projects_inside_count_and_these_are_compared_too(self):
        modules = [self.post('projects', {'name': f'Supply {index}'})['id'] for index in (1, 2)]
        for module, project, part in zip(modules, (self.old, self.new), ('R4K7', 'BUCK'), strict=True):
            self.add(module, [(part, 2, '')])
            self.post(f'projects/{project}/parts', {'parts': [{'module_id': module, 'quantity': 3}]})
        found = self.compare()
        self.assertEqual(self.changes(found, 'modules'), {('replaced', 'Supply 1', 'Supply 2')})
        added = next(row['second'] for row in found['parts'] if row['change'] == 'added')
        self.assertEqual((added['part_number'], added['quantity'], added['missing']), ('BUCK', 6, 1))

    def test_wrong_choices_are_refused(self):
        self.assertIn('two different', self.refused('GET', 'projects/compare', first=self.old, second=self.old))
        self.assertIn('Choose two', self.refused('GET', 'projects/compare', first=self.old))
        self.refused('GET', 'projects/compare', status=404, first=self.old, second=999)
        self.refused('GET', 'projects/compare/prices', first=self.old, second=self.new, units=0)

    def test_the_other_version_is_found(self):
        path = 'projects/{}/other-version'
        for project in (self.old, self.new):
            self.assertEqual(self.get(path.format(project)), {'first': self.old, 'second': self.new})
        # With another name, the parts tell.
        self.call('PUT', f'projects/{self.new}', None, {'name': 'Thermostat'})
        self.assertEqual(self.get(path.format(self.old))['second'], self.new)
        lonely = self.post('projects', {'name': 'Clock'})['id']
        self.assertEqual(self.get(path.format(lonely)), {'first': lonely, 'second': None})
        self.get(path.format(999), status=404)

    def test_names_and_designators_are_read(self):
        for name in ('Lamp', 'Lamp v2', 'lamp V1.3', 'Lamp (copy)', 'Lamp (copy) (copy)', 'Lamp rev B', 'Lamp 2'):
            self.assertEqual(stem(name), 'lamp', name)
        self.assertEqual([stem('ESP32'), stem('2')], ['esp32', '2'])
        self.assertEqual(designators('R1–R3, C4; U10'), {'R1', 'R2', 'R3', 'C4', 'U10'})
        self.assertEqual(designators('R1-3'), {'R1', 'R2', 'R3'})
        self.assertEqual(designators('Beside each chip, 100nF'), set())

    def prices(self, currencies=('USD',), without=()):
        """Return a stand-in for the suppliers, each with one price of a piece: 1.50 for LDO and BUCK, else 0.10."""

        def look_up(items):
            def row(item, factor):
                if item['part_number'] in without:
                    return {'item': item, 'offer': None, 'note': 'Unknown', 'product': None, 'is_short': False}
                unit = Decimal('1.50' if item['part_number'] in ('LDO', 'BUCK') else '0.10') * factor
                offer = {'unit': unit, 'total': unit * item['quantity'], 'quantity': item['quantity']}
                return {'item': item, 'offer': offer, 'note': '', 'product': None, 'is_short': False}

            keys = zip(('digikey', 'mouser'), currencies, (1, 2), strict=False)
            return {
                key: {'supplier': None, 'currency': currency, 'rows': [row(item, factor) for item in items]}
                for key, currency, factor in keys
            }, []

        return patch('component_inventory.api.project_compare.look_up_prices', side_effect=look_up)

    def test_the_cost_of_both_and_their_difference(self):
        self.add(self.new, [('BUCK', 1, '')])
        query = {'first': self.old, 'second': self.new}
        with self.prices():
            found = self.get('projects/compare/prices', units=2, **query)
        # LDO 1.50 and six others at 0.10, for two units, and the same with a BUCK.
        self.assertEqual((found['first']['total'], found['second']['total']), ('$4.20', '$7.20'))
        self.assertEqual(found['difference'], {'text': '$3.00', 'amount': 3.0})
        self.assertEqual(found['second']['parts']['BUCK']['total'], '$3.00')
        with self.prices(without=['BUCK']):
            found = self.get('projects/compare/prices', **query)
        self.assertEqual((found['second']['unpriced'], found['difference']['amount']), (['BUCK'], 0))
        with self.prices(('USD', 'USD')):
            self.assertEqual(self.get('projects/compare/prices', **query)['first']['total'], '$2.10')
        empty = self.post('projects', {'name': 'Empty'})['id']
        with self.prices():
            found = self.get('projects/compare/prices', first=self.old, second=empty)
        self.assertEqual((found['second']['total'], found['difference']), ('', None))

    def test_prices_without_a_supplier_say_what_to_do(self):
        reply = self.get('projects/compare/prices', status=400, first=self.old, second=self.new)
        self.assertIn('Settings', reply['error'])
