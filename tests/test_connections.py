"""The connections of a project: I2C addresses, voltages and pull-up resistors, and what the app suggests."""

import json
import unittest

from helpers import RESISTOR, AppTestCase

from component_inventory.i2c import multiplexer_channels, read_addresses, usual_addresses


class AddressTests(unittest.TestCase):
    def test_addresses_are_read_as_they_are_written(self):
        for text, wanted in (
            ('0x68, 0x69', ['0x68', '0x69']),
            ('68 69', ['0x68', '0x69']),
            ('76h or 77h', ['0x76', '0x77']),
            ('0x20 - 0x22', ['0x20', '0x21', '0x22']),
            ('0x3c/0x3C', ['0x3C']),
        ):
            self.assertEqual(read_addresses(text), wanted, text)

    def test_what_is_no_address_is_refused(self):
        for text in ('', 'zz', '0x22-0x20', '1-2-3'):
            with self.assertRaises(ValueError, msg=text):
                read_addresses(text)

    def test_an_address_with_the_read_bit_is_explained(self):
        with self.assertRaisesRegex(ValueError, '0x68'):
            read_addresses('0xD0')

    def test_well_known_chips(self):
        self.assertEqual(usual_addresses('MPU-6050'), ['0x68', '0x69'])
        self.assertEqual(usual_addresses('GY-521', 'Module with MPU6050'), ['0x68', '0x69'])
        self.assertEqual(usual_addresses('PCF8574AT')[0], '0x38')
        self.assertEqual(usual_addresses('STM32F103C8T6', 'IC MCU 32BIT'), [])

    def test_multiplexers(self):
        names = ('TCA9548APWR', 'PCA9545ADR', 'TCA9543APWR', 'BME280')
        self.assertEqual([multiplexer_channels(name) for name in names], [8, 4, 2, 0])


class ConnectionTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.project = self.post('projects', {'name': 'Weather station'})['id']
        self.add_part('STM32F103', description='IC MCU 32BIT 64KB FLASH')
        self.add_part('BME280', description='SENSOR PRESSURE HUMIDITY')
        self.add_part('MPU-6050', description='IMU ACCEL/GYRO I2C')
        self.add_part('DS3231', description='IC RTC I2C')
        self.lines = {}

    def add(self, part, quantity=1):
        rows = [{'component_id': part, 'quantity': quantity}]
        self.lines[part] = self.post(f'projects/{self.project}/parts', {'parts': rows})['ids'][0]
        return self.lines[part]

    def path(self, rest=''):
        return f'projects/{self.project}/connections{rest}'

    def chip(self, part, voltage='3.3', piece=1, **fields):
        if part not in self.lines:
            self.add(part)
        return {'line_id': self.lines[part], 'piece': piece, 'voltage_v': voltage, **fields}

    def connect(self, *parts, kind='i2c', **fields):
        return self.post(self.path(), {'name': 'Bus', 'kind': kind, 'parts': list(parts), **fields})['id']

    def bus(self, *parts, **fields):
        return self.connect(self.chip('STM32F103', role='controller'), *parts, **fields)

    def shown(self):
        return self.get(self.path())['connections'][0]

    def texts(self, *levels):
        return [row['text'] for row in self.shown()['checks'] if not levels or row['level'] in levels]

    def fix_of(self, kind):
        return next(row['fix'] for row in self.shown()['checks'] if row.get('fix') and row['fix']['kind'] == kind)

    def values(self, part, **values):
        self.call('PUT', 'part/values', data={'kind': 'chip', 'values': values}, id=part)

    def pull_up(self, connection):
        self.add_part('R4K7', **{**RESISTOR, 'resistance_ohm': '4.7k'}, quantity=100)
        self.post(self.path(f'/{connection}/fix'), {'kind': 'pull-ups', 'component_id': 'R4K7'})

    # Addresses

    def test_a_clash_is_solved_with_another_address(self):
        connection = self.bus(self.chip('MPU-6050'), self.chip('DS3231'))
        self.assertIn('MPU-6050 and DS3231 both have the address 0x68.', self.texts('problem'))
        # The clock has only one address, so the other one changes.
        [change] = self.fix_of('addresses')['changes']
        self.assertEqual((change['line_id'], change['address']), (self.lines['MPU-6050'], '0x69'))
        self.post(self.path(f'/{connection}/fix'), {'kind': 'addresses'})
        self.assertNotIn('0x68', ' '.join(self.texts('problem')))
        # Nothing is left to solve.
        self.refused('POST', self.path(f'/{connection}/fix'), {'kind': 'addresses'}, 409)

    def test_two_pieces_of_a_part_need_two_addresses(self):
        self.add('BME280', 2)
        self.bus(self.chip('BME280'), self.chip('BME280', piece=2))
        self.assertIn('BME280 #1 and BME280 #2 both have the address 0x76.', self.texts('problem'))
        self.assertEqual([row['address'] for row in self.fix_of('addresses')['changes']], ['0x77'])

    def test_every_clash_is_solved_together(self):
        self.add('BME280', 2)
        self.bus(
            self.chip('BME280'), self.chip('BME280', piece=2), self.chip('MPU-6050'), self.chip('DS3231')
        )  # fmt: skip
        fixes = [row for row in self.shown()['checks'] if row.get('fix') and row['fix']['kind'] == 'addresses']
        self.assertEqual(len(fixes), 1)
        self.assertEqual(sorted(row['address'] for row in fixes[0]['fix']['changes']), ['0x69', '0x77'])

    def test_a_multiplexer_keeps_the_same_addresses_apart(self):
        self.add('DS3231', 2)
        connection = self.bus(self.chip('DS3231'), self.chip('DS3231', piece=2))
        self.assertEqual(self.fix_of('multiplexer')['choices'], [])
        self.add_part('TCA9548APWR', description='IC I2C SWITCH 8CH 24TSSOP')
        self.assertEqual([row['component_id'] for row in self.fix_of('multiplexer')['choices']], ['TCA9548APWR'])
        self.post(self.path(f'/{connection}/fix'), {'kind': 'multiplexer', 'component_id': 'TCA9548APWR'})
        shown = self.shown()
        self.assertFalse(any('have the address' in row['text'] for row in shown['checks']))
        self.assertEqual(
            {(part['part_number'], part['piece']): part['channel'] for part in shown['parts'] if part['through_id']},
            {('DS3231', 1): 0, ('DS3231', 2): 1},
        )
        # It has an address too, and each channel needs its own resistors.
        self.assertIn('0x70', [part['uses_address'] for part in shown['parts']])
        self.assertEqual(sum('pull-up' in row['text'] for row in shown['checks']), 3)
        # Without it, they are back on the bus and clash again.
        line = next(part['through_id'] for part in shown['parts'] if part['through_id'])
        self.delete(f'projects/{self.project}/parts/{line}')
        self.assertTrue(any('have the address' in text for text in self.texts('problem')))

    def test_a_channel_does_not_help_against_a_chip_on_the_bus_itself(self):
        self.add_part('TCA9548APWR', description='IC I2C SWITCH 8CH 24TSSOP')
        self.add('TCA9548APWR')
        self.bus(self.chip('DS3231', through_id=self.lines['TCA9548APWR'], channel=1), self.chip('MPU-6050'))
        self.assertIn('DS3231 and MPU-6050 both have the address 0x68.', self.texts('problem'))

    def test_the_datasheet_values_win_over_the_usual_addresses(self):
        self.values('BME280', i2c_addresses='0x10-0x12')
        self.bus(self.chip('BME280', address='0x76'))
        self.assertIn('BME280 can only have 0x10-0x12, not 0x76.', self.texts('problem'))

    def test_an_unknown_address_is_asked_for(self):
        self.add_part('MYSTERY')
        self.bus(self.chip('MYSTERY'))
        self.assertIn('MYSTERY has no I²C address yet.', self.texts('unknown'))
        self.refused('PUT', self.path(f'/{self.shown()["id"]}/parts/{self.lines["MYSTERY"]}/1'), {'address': '0xD0'})

    # Voltages

    def test_a_chip_that_cannot_take_the_voltage(self):
        self.bus(self.chip('BME280', '3.3'), kind='spi')
        self.assertEqual(self.shown()['checks'], [])
        connection = self.shown()['id']
        self.call('PUT', self.path(f'/{connection}/parts/{self.lines["STM32F103"]}/1'), data={'voltage_v': '5 V'})
        self.assertIn('STM32F103 sends 5 V, but the pins of BME280 take at most 3.6 V.', self.texts('problem'))
        # And back, 3.3 V may not be enough for a 5 V chip.
        self.assertIn('BME280 sends 3.3 V, but STM32F103 only reads 3.5 V and more as high.', self.texts('warning'))
        self.values('BME280', signal_max_v='5.5')
        self.values('STM32F103', high_min_v='2')
        self.assertEqual(self.texts(), [])

    def test_a_chip_that_only_listens_sends_nothing_back(self):
        self.connect(
            self.chip('STM32F103', '3.3', role='listens'), self.chip('BME280', '5', role='listens'), kind='uart'
        )
        self.assertEqual(self.texts(), [])

    def test_the_voltage_comes_from_the_rail(self):
        self.values('BME280', supply_min_v='1.7', supply_max_v='3.6')
        self.connect(self.chip('STM32F103', '', role='controller'), self.chip('BME280', ''))
        self.assertTrue(any('no voltage yet' in text for text in self.texts('unknown')))
        rail = self.post(
            f'projects/{self.project}/power/rails', {'name': '3V', 'kind': 'source', 'voltage_v': '3'}
        )['id']  # fmt: skip
        for part in ('STM32F103', 'BME280'):
            self.call('PATCH', f'projects/{self.project}/power/loads/{self.lines[part]}', data={'rail_id': rail})
        self.assertEqual([(part['signal_v'], part['signal_from']) for part in self.shown()['parts']], [(3, '3V')] * 2)
        # A board can have signals at another voltage than its supply.
        self.values('STM32F103', signal_v='1.8')
        self.assertEqual(self.shown()['parts'][0]['signal_v'], 1.8)

    def test_a_level_shifter_from_the_stock(self):
        self.add_part('TXB0104PWR', description='IC LEVEL TRANSLATOR BIDIR', quantity=50)
        self.add_part('PCA9306DCTR', description='IC VOLTAGE LEVEL TRANSLATOR I2C', quantity=5)
        connection = self.connect(self.chip('STM32F103', '5', role='controller'), self.chip('BME280', '3.3'))
        fix = self.fix_of('shifter')
        # The TXB0104 does not work with I2C.
        self.assertEqual([row['component_id'] for row in fix['choices']], ['PCA9306DCTR'])
        self.post(self.path(f'/{connection}/fix'), {'kind': 'shifter', 'component_id': 'PCA9306DCTR'})
        shown = self.shown()
        self.assertEqual([segment['signal_v'] for segment in shown['segments']], [5, 3.3])
        # Each side needs resistors of its own.
        self.assertEqual([row['level'] for row in shown['checks']], ['problem', 'problem'])
        self.assertTrue(all('pull-up' in row['text'] for row in shown['checks']))

    def test_a_shifter_to_buy(self):
        connection = self.connect(self.chip('STM32F103', '5', role='controller'), self.chip('BME280', '3.3'))
        self.post(self.path(f'/{connection}/fix'), {'kind': 'shifter'})
        lines = self.get(f'projects/{self.project}')['lines']
        self.assertEqual([line['part_number'] for line in lines if not line['component']], ['PCA9306'])

    # Pull-up resistors

    def test_pull_ups_from_the_stock(self):
        self.add_part('R100', **{**RESISTOR, 'resistance_ohm': '100'}, quantity=500)
        self.add_part('R4K7', **{**RESISTOR, 'resistance_ohm': '4.7k'}, quantity=100)
        self.add_part('R10K', **RESISTOR, quantity=100)
        connection = self.bus(self.chip('BME280'))
        self.assertEqual(self.texts('problem'), ['SDA and SCL each need a pull-up resistor.'])
        self.assertEqual([row['component_id'] for row in self.fix_of('pull-ups')['choices']], ['R4K7', 'R10K'])
        self.post(self.path(f'/{connection}/fix'), {'kind': 'pull-ups', 'component_id': 'R10K'})
        self.assertEqual(self.texts(), [])
        line = next(line for line in self.get(f'projects/{self.project}')['lines'] if line['part_number'] == 'R10K')
        self.assertEqual(line['quantity'], 2)
        # They are too weak for a faster bus.
        self.call('PATCH', self.path(f'/{connection}'), data={'speed_khz': '400'})
        self.assertIn('too weak for 400 kHz', self.texts('warning')[0])

    def test_pull_ups_that_the_project_has_already(self):
        self.add_part('R4K7', **{**RESISTOR, 'resistance_ohm': '4.7k'}, quantity=100)
        line = self.add('R4K7', 2)
        connection = self.bus(self.chip('BME280'))
        self.assertEqual([row['line_id'] for row in self.fix_of('pull-ups')['listed']], [line])
        self.post(self.path(f'/{connection}/fix'), {'kind': 'pull-ups', 'line_id': line})
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.rows('SELECT quantity FROM project_parts WHERE id = ?', line), [{'quantity': 2}])
        [resistors] = self.shown()['segments'][0]['resistors']
        self.delete(self.path(f'/{connection}/pull-ups/{resistors["id"]}'))
        self.assertEqual(self.texts('problem'), ['SDA and SCL each need a pull-up resistor.'])

    def test_the_resistors_on_boards_count(self):
        self.values('BME280', pullup_ohm='10k')
        self.bus(self.chip('BME280'))
        self.assertEqual(self.texts(), [])
        # Several boards together can be too strong.
        self.values('BME280', pullup_ohm='1k')
        self.values('MPU-6050', pullup_ohm='1k')
        connection = self.shown()['id']
        self.call(
            'PUT', self.path(f'/{connection}/parts/{self.chip("MPU-6050")["line_id"]}/1'), data={'voltage_v': '3.3'}
        )
        self.assertIn('make 500 Ω together', self.texts('warning')[0])

    # Changing them

    def test_a_kind_change_resets_the_roles(self):
        connection = self.bus(self.chip('BME280'))
        self.call('PATCH', self.path(f'/{connection}'), data={'kind': 'uart'})
        self.assertEqual({part['role'] for part in self.shown()['parts']}, {'both'})
        self.assertIsNone(self.shown()['speed_khz'])
        self.refused('PATCH', self.path(f'/{connection}'), {'kind': 'pigeon'})

    def test_taking_away_a_chip_or_a_connection(self):
        connection = self.bus(self.chip('BME280'))
        self.delete(self.path(f'/{connection}/parts/{self.lines["BME280"]}/1'))
        self.assertEqual([part['part_number'] for part in self.shown()['parts']], ['STM32F103'])
        self.delete(self.path(f'/{connection}'))
        self.assertEqual(self.get(self.path())['connections'], [])
        self.refused('DELETE', self.path(f'/{connection}'), status=404)

    def test_only_the_parts_of_the_project_can_be_on_it(self):
        connection = self.bus()
        other = self.post('projects', {'name': 'Other'})['id']
        line = self.post(f'projects/{other}/parts', {'parts': [{'component_id': 'DS3231', 'quantity': 1}]})['ids'][0]
        self.refused('PUT', self.path(f'/{connection}/parts/{line}/1'), {}, 404)
        self.refused('PUT', self.path(f'/{connection}/parts/{self.lines["STM32F103"]}/2'), {})
        self.refused('GET', f'projects/{other}/connections/{connection}', status=404)
        self.refused('DELETE', f'projects/{other}/connections/{connection}', status=404)

    def test_undo_brings_a_part_back_on_its_connection(self):
        connection = self.bus(self.chip('BME280', address='0x77'))
        self.pull_up(connection)
        before = self.shown()
        for part in ('BME280', 'R4K7'):
            line = next(row for row in self.get(f'projects/{self.project}')['lines'] if row['part_number'] == part)
            restore = self.delete(f'projects/{self.project}/parts/{line["id"]}')['restore']
            row = {'component_id': part, 'quantity': line['quantity'], 'restore': restore}
            self.post(f'projects/{self.project}/parts', {'parts': [row]})
        after = self.shown()
        self.assertEqual(after['parts'][1]['address'], '0x77')
        self.assertEqual(len(after['segments'][0]['resistors']), 1)
        self.assertEqual(after['checks'], before['checks'])

    def test_undo_puts_chips_back_behind_a_shifter(self):
        connection = self.connect(self.chip('STM32F103', '5', role='controller'), self.chip('BME280', '3.3'))
        self.post(self.path(f'/{connection}/fix'), {'kind': 'shifter'})
        line = self.shown()['parts'][1]['through_id']
        restore = self.delete(f'projects/{self.project}/parts/{line}')['restore']
        self.assertIsNone(self.shown()['parts'][1]['through_id'])
        new = self.post(
            f'projects/{self.project}/parts', {'parts': [{'part_number': 'PCA9306', 'quantity': 1, 'restore': restore}]}
        )['ids'][0]  # fmt: skip
        self.assertEqual(self.shown()['parts'][1]['through_id'], new)

    def test_an_undo_with_nonsense_changes_nothing(self):
        connection = self.bus()
        row = {'connection_id': connection, 'line_id': 'x', 'piece': 1, 'address': [1], 'voltage_v': {}}
        for saved in ([], {'parts': 3}, {'parts': [row, 5], 'pullups': [row], 'behind': [row]}):
            part = {'component_id': 'DS3231', 'quantity': 1, 'restore': {'connections': saved}}
            self.post(f'projects/{self.project}/parts', {'parts': [part]})
        self.assertEqual(len(self.shown()['parts']), 1)

    def test_a_copy_has_its_own_connections(self):
        connection = self.connect(self.chip('STM32F103', '5', role='controller'), self.chip('BME280', '3.3'))
        self.post(self.path(f'/{connection}/fix'), {'kind': 'shifter'})
        self.pull_up(connection)
        copy = self.post(f'projects/{self.project}/copy')['id']
        [mine], [theirs] = (
            self.get(f'projects/{number}/connections')['connections'] for number in (self.project, copy)
        )
        self.assertEqual([row['text'] for row in theirs['checks']], [row['text'] for row in mine['checks']])
        lines = {line['id'] for line in self.get(f'projects/{copy}')['lines']}
        self.assertTrue({part['line_id'] for part in theirs['parts']} <= lines)
        self.assertIn(theirs['parts'][1]['through_id'], lines)

    def test_the_new_values_travel_in_a_file(self):
        self.values('BME280', i2c_addresses='0x76, 0x77', signal_v='3.3')
        file = self.post('exchange/export', {'ids': ['BME280']})
        self.assertIn('0x76, 0x77', json.dumps(file))


if __name__ == '__main__':
    unittest.main()
