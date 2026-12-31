"""I2C addresses: reading them, and those of well-known chips."""

import re

MAX_ADDRESSES = 128
NUMBER = re.compile(r'(?:0x)?([0-9a-f]{1,2})h?')


def read_address(text):
    """Return a 7-bit address such as 0x68 from what the user typed, or raise ValueError. Addresses are always hex."""
    match = NUMBER.fullmatch(text.strip().casefold())
    if not match:
        raise ValueError(f'"{text.strip()[:20]}" is not an address such as 0x68.')
    value = int(match[1], 16)
    if value > 0x7F:
        raise ValueError(
            f'0x{value:02X} is above 0x7F. Some datasheets count the read/write bit too: '
            f'the 7-bit address is then 0x{value >> 1:02X}.'
        )
    return f'0x{value:02X}'


def read_addresses(text):
    """Return the addresses in a text such as "0x68, 0x69" or "0x20-0x27", without repeating any."""
    found = []
    for piece in re.split(r'[,;/\s]+', re.sub(r'\s*[-–]\s*', '-', text.strip())):
        if not piece or piece.casefold() in ('or', 'and'):
            continue
        ends = [read_address(end) for end in piece.split('-')]
        if len(ends) > 2 or (len(ends) == 2 and int(ends[0], 16) > int(ends[1], 16)):
            raise ValueError(f'"{piece[:20]}" is not a range such as 0x20-0x27.')
        first, last = int(ends[0], 16), int(ends[-1], 16)
        found += [f'0x{value:02X}' for value in range(first, last + 1)]
    if not found:
        raise ValueError('enter an address such as 0x68.')
    return list(dict.fromkeys(found))


def is_reserved(address):
    """Tell whether the I2C specification keeps an address for something else."""
    return not 0x08 <= int(address, 16) <= 0x77


# The usual addresses of chips that many projects use, by the start of their number without its dashes. They only help
# until the datasheet values of the part have them, and the app says so.
KNOWN = (
    (r'bme[26]80|bme688|bmp[235]80|bmp388|bmp390', '0x76 0x77'),
    (r'bmp180|bmp085', '0x77'),
    (r'mpu60[05]0|mpu6500|mpu92[56][05]|icm20948|icm20[67]\d\d|icm426\d\d', '0x68 0x69'),
    (r'lsm6ds\w*|ism330\w*', '0x6A 0x6B'),
    (r'lis3dh\w*|lis2dh\w*|lis2dw\w*', '0x18 0x19'),
    (r'adxl34[35]', '0x53 0x1D'),
    (r'bno055', '0x28 0x29'),
    (r'bno08\d', '0x4A 0x4B'),
    (r'hmc5883l?', '0x1E'),
    (r'qmc5883l?', '0x0D'),
    (r'ds3231\w*|ds1307\w*|pcf8523\w*', '0x68'),
    (r'pcf8563\w*|pcf85063\w*', '0x51'),
    (r'ssd130[69]|sh1106', '0x3C 0x3D'),
    (r'(at|m|cat|br)?24(c|lc|aa|fc|cw)(32|64|128|256|512)\w*', '0x50-0x57'),
    (r'mcp230(08|17)\w*|(tca|pca)9555\w*|(tca|pca)9535\w*', '0x20-0x27'),
    (r'pcf8574a\w*', '0x38-0x3F'),
    (r'pcf8574\w*', '0x20-0x27'),
    (r'pca9685\w*', '0x40-0x6F'),
    (r'ads1[01]1[345]\w*', '0x48-0x4B'),
    (r'pcf8591\w*|lm75\w*|tmp75\w*|tmp175\w*', '0x48-0x4F'),
    (r'tmp1(02|17)\w*', '0x48-0x4B'),
    (r'mcp9808\w*', '0x18-0x1F'),
    (r'ina2(19|26)\w*', '0x40-0x4F'),
    (r'ina3221\w*', '0x40-0x43'),
    (r'sht[34]\d\w*', '0x44 0x45'),
    (r'shtc[13]\w*', '0x70'),
    (r'(si70[0-2][0-9]|htu21|sht2\d|hdc1080)\w*', '0x40'),
    (r'aht[12]\d\w*', '0x38'),
    (r'vl53l\w*|tsl2591\w*', '0x29'),
    (r'tsl2561\w*', '0x39 0x29 0x49'),
    (r'bh1750\w*', '0x23 0x5C'),
    (r'veml(7700|6075)\w*', '0x10'),
    (r'apds9960\w*', '0x39'),
    (r'ccs811\w*', '0x5A 0x5B'),
    (r'sgp30\w*', '0x58'),
    (r'sgp4[01]\w*', '0x59'),
    (r'scd30\w*', '0x61'),
    (r'scd4[01]\w*', '0x62'),
    (r'mlx90614\w*', '0x5A'),
    (r'mlx90640\w*', '0x33'),
    (r'mpr121\w*', '0x5A-0x5D'),
    (r'mcp4725\w*', '0x60-0x67'),
    (r'max1704[348]\w*', '0x36'),
    (r'ht16k33\w*', '0x70-0x77'),
    (r'(tca|pca)954[4-8]a?\w*', '0x70-0x77'),
    (r'(tca|pca)9543a?\w*', '0x70-0x73'),
)
MULTIPLEXERS = re.compile(r'(tca|pca)954([3-8])')
CHANNELS = {'3': 2, '4': 4, '5': 4, '6': 4, '7': 8, '8': 8}


def names_of(part_number, description=''):
    """Return the words that can name a chip, without dashes: "MPU-6050" is mpu6050."""
    return [re.sub(r'[^a-z0-9]', '', word) for word in f'{part_number} {description}'.casefold().split()]


def usual_addresses(part_number, description=''):
    """Return the usual addresses of a well-known chip, or an empty list."""
    for name in names_of(part_number, description):
        for pattern, addresses in KNOWN:
            if re.fullmatch(rf'(?:{pattern})(?:[a-z][a-z0-9]*)?', name):
                return read_addresses(addresses)
    return []


def multiplexer_channels(part_number, description=''):
    """Return how many channels an I2C multiplexer has, or 0 for any other part."""
    for name in names_of(part_number, description):
        if match := MULTIPLEXERS.match(name):
            return CHANNELS[match[2]]
    words = f'{part_number} {description}'.casefold()
    if re.search(r'\bi2c\b|\bi²c\b|smbus', words) and re.search(r'\bmux\b|multiplexer|\bswitch\b', words):
        return 8 if re.search(r'\b8[ -]?ch', words) else 4 if re.search(r'\b4[ -]?ch', words) else 2
    return 0
