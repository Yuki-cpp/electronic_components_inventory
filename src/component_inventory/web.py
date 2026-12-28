"""What the suppliers have in common: their errors, web addresses, and downloading datasheets."""

import json
import re
import zlib
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MAX_DATASHEET = 40 * 1024 * 1024
USER_AGENT = 'Mozilla/5.0 (compatible; ComponentInventory/1.0)'


class SupplierError(Exception):
    """A request to a supplier or for a datasheet that failed, with a message meant for the user."""


class NoAnswerError(SupplierError):
    """The supplier did not answer, so whether it did what was asked is not known."""


def send(request, timeout=30):
    """Send a request. Everything goes through here, so that tests can stand in for the internet."""
    request.add_header('User-Agent', USER_AGENT)
    return urlopen(request, timeout=timeout)


def web_address(value):
    url = (value or '').strip().replace(' ', '%20')
    if url.startswith('//'):
        url = f'https:{url}'
    return url if re.match(r'https?://\S+$', url, re.IGNORECASE) else ''


def download_pdf(url):
    """Download a datasheet. Some manufacturers' sites refuse this and only work in a browser."""
    try:
        with send(Request(url, headers={'Accept': 'application/pdf,*/*'}), timeout=20) as response:
            data = response.read(MAX_DATASHEET + 1)
    except HTTPError as error:
        raise SupplierError(f'the website refused the download (error {error.code}).') from None
    except (OSError, HTTPException, ValueError):
        raise SupplierError('the website could not be reached.') from None
    if len(data) > MAX_DATASHEET:
        raise SupplierError('the file is too large.')
    if not is_pdf(data):
        raise SupplierError('the link does not lead straight to a PDF.')
    return data


def is_pdf(data):
    return data[:1024].lstrip().startswith(b'%PDF-')


def fetch(url, site, limit, timeout=20):
    """Return what a website has at an address, or None if it has nothing there."""
    request = Request(url, headers={'Accept': '*/*', 'Accept-Encoding': 'gzip'})
    try:
        with send(request, timeout=timeout) as response:
            data = response.read(limit + 1)
            if response.headers.get('Content-Encoding') == 'gzip':
                # Unpacked no further than allowed, whatever the website sent.
                data = zlib.decompressobj(wbits=31).decompress(data, limit + 1)
    except HTTPError as error:
        if error.code in (404, 410):
            return None
        if error.code in (403, 429):
            raise SupplierError(f'{site} refused the request. Wait a few minutes and try again.') from None
        raise SupplierError(f'{site} answered with error {error.code}.') from None
    except (OSError, HTTPException, ValueError, zlib.error):
        raise SupplierError(f'{site} could not be reached.') from None
    if len(data) > limit:
        raise SupplierError(f'{site} sent a file that is too large.')
    return data


def fetch_json(url, site, limit=20 * 1024 * 1024):
    data = fetch(url, site, limit)
    if data is None:
        return None
    try:
        reply = json.loads(data)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise SupplierError(f'{site} sent an unexpected reply.')
    return reply
