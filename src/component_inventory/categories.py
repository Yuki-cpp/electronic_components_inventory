"""Categories have levels, such as "Integrated Circuits" with "Microcontrollers" below it.

They are stored as one text with " - " between the levels.
"""

import re

SEPARATOR = ' - '
# Only a dash or slash with spaces around it separates levels. "I/O Expanders" and "D-Sub" are single names.
BETWEEN_LEVELS = re.compile(r'\s[-–—/›>](?=\s)')


def split_category(text):
    """Split a category into its levels, from the top down."""
    levels = []
    for part in BETWEEN_LEVELS.split(f' {text or ""} '):
        level = ' '.join(part.split())
        # DigiKey repeats some names, as in "Isolators - Isolators - Gate Drivers".
        if level and (not levels or level.casefold() != levels[-1].casefold()):
            levels.append(level)
    return levels


def normalize_category(text):
    return SEPARATOR.join(split_category(text))


def show_category(text):
    """Return a category the way it is shown, such as "Integrated Circuits › Microcontrollers"."""
    return ' › '.join(split_category(text))


def category_key(levels):
    return tuple(level.casefold() for level in levels)
