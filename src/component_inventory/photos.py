"""Telling photos from other files by their first bytes, never by their name or by what a browser says they are."""

import re

PHOTOS = (
    (re.compile(rb'\xff\xd8\xff'), 'image/jpeg'),
    (re.compile(rb'\x89PNG\r\n\x1a\n'), 'image/png'),
    (re.compile(rb'RIFF....WEBP', re.DOTALL), 'image/webp'),
    (re.compile(rb'GIF8[79]a'), 'image/gif'),
)


def photo_type(content):
    """Return the type of a photo, or '' for any other file."""
    return next((kind for start, kind in PHOTOS if start.match(content)), '')
