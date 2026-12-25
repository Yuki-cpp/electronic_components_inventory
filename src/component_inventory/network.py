"""Who can reach the app: only this computer, or also other devices on the local network."""

import socket
from contextlib import suppress
from ipaddress import ip_address
from threading import Lock
from urllib.parse import urlsplit

from flask import current_app, request

from .database import get_setting, save_settings
from .server import WebServer

LOCAL_HOSTS = ('127.0.0.1', 'localhost')
ALL_ADDRESSES = '0.0.0.0'
# Always the same one, so that a bookmark on another device keeps working.
NETWORK_PORT = 8765
SETTING = 'network_access'


class NetworkAccess:
    """A second server for other devices. It can start and stop while the app keeps running on this computer."""

    def __init__(self, app):
        self.app = app
        self.server = None
        self.lock = Lock()

    def open(self):
        with self.lock:
            if self.server:
                return
            host, port = self.app.config['NETWORK_HOST'], self.app.config['NETWORK_PORT']
            server = WebServer(host, port, self.app)
            try:
                server.listen()
            except OSError:
                # The usual port is taken, so use any free one.
                server = WebServer(host, 0, self.app)
                try:
                    server.listen()
                except OSError:
                    raise OSError('The app could not be opened to the network.') from None
            server.start_in_background()
            self.server = server

    def close(self):
        with self.lock:
            if self.server:
                self.server.close()
                self.server = None

    def urls(self):
        """Return the addresses to open on another device, the most likely one first."""
        return [f'http://{address}:{self.server.port}/' for address in own_addresses()] if self.server else []


def network_access():
    return current_app.extensions['network']


def is_wanted():
    return get_setting(SETTING) == 'yes'


def change_access(is_open):
    """Open or close the app to the network, now and when it starts again."""
    if is_open:
        network_access().open()
    else:
        network_access().close()
    save_settings(**{SETTING: 'yes' if is_open else 'no'})


def own_addresses():
    """Return this computer's addresses on its local networks."""
    found = []
    # Connecting this way sends nothing. It only makes the system choose the network it would use.
    with suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(('192.0.2.1', 9))
        found.append(probe.getsockname()[0])
    with suppress(OSError):
        found += sorted(socket.gethostbyname_ex(socket.gethostname())[2])
    return [address for address in dict.fromkeys(found) if not ip_address(address).is_loopback]


def is_server():
    """Tell whether the app runs on a machine of its own, where nobody sits in front of it."""
    return current_app.config['IS_SERVER']


def is_other_device():
    """Tell whether the request comes from another device than the one the app runs on."""
    return not ip_address(request.remote_addr or '127.0.0.1').is_loopback


def may_manage():
    """Tell whether the keys, the password and the reset are within reach, for someone who is signed in.

    They stay on the computer the app runs on. On a server nobody could get to them there.
    """
    return is_server() or not is_other_device()


def shares_downloads():
    """Tell whether the browser saves its downloads where the app can see them."""
    return not is_server() and not is_other_device()


def is_allowed_request():
    """Refuse the internet, and host names that are not the app's own.

    A website could give its own name this computer's address, to reach the app through the browser. That needs a name,
    so plain addresses are safe.
    """
    try:
        host = (urlsplit(f'//{request.host}').hostname or '').casefold()
    except ValueError:
        return False
    if host in LOCAL_HOSTS:
        # In a container, a request from the machine itself seems to come from its network.
        return is_server() or not is_other_device()
    if not (is_server() or network_access().server) or ip_address(request.remote_addr or '127.0.0.1').is_global:
        return False
    name = socket.gethostname().casefold()
    return is_address(host) or host in (name, f'{name}.local', *current_app.config['HOST_NAMES'])


def is_address(host):
    try:
        ip_address(host)
    except ValueError:
        return False
    return True
