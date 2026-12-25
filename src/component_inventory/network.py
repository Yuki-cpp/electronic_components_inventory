"""Who can reach the app: only this computer, or also other devices on the local network."""

import socket
from contextlib import suppress
from ipaddress import IPv4Network, ip_address
from threading import Lock
from typing import NamedTuple
from urllib.parse import urlsplit

import ifaddr
from flask import current_app, request

from .database import get_setting, save_settings
from .server import WebServer

LOCAL_HOSTS = ('127.0.0.1', 'localhost')
ALL_ADDRESSES = '0.0.0.0'
# Always the same one, so that a bookmark on another device keeps working.
NETWORK_PORT = 8765
SETTING = 'network_access'
ADDRESS_SETTING = 'network_address'
CLIENTS_SETTING = 'network_clients'


class OwnNetwork(NamedTuple):
    """One of this computer's addresses, with the network it is on and what the system calls that connection."""

    address: str
    network: IPv4Network
    name: str


class NetworkAccess:
    """A second server for other devices. It can start and stop while the app keeps running on this computer."""

    def __init__(self, app):
        self.app = app
        self.server = None
        # Where it listens, or nothing for all addresses, and which devices it answers, or nothing for any.
        self.address = ''
        self.clients = ()
        self.lock = Lock()

    def open(self, address='', clients=()):
        with self.lock:
            if self.server and address == self.address:
                self.clients = clients
                return
            # Two servers cannot share the port, so the old one has to stop first.
            before = (self.address, self.clients) if self.server else None
            self.stop()
            try:
                self.start(address, clients)
            except OSError:
                if before:
                    with suppress(OSError):
                        self.start(*before)
                raise

    def close(self):
        with self.lock:
            self.stop()

    def start(self, address, clients):
        host = address or self.app.config['NETWORK_HOST']
        server = WebServer(host, self.app.config['NETWORK_PORT'], self.app)
        try:
            server.listen()
        except OSError:
            # The usual port is taken, so use any free one. Never another address, which could let others in.
            server = WebServer(host, 0, self.app)
            try:
                server.listen()
            except OSError:
                raise OSError(why_closed(address)) from None
        self.address, self.clients = address, clients
        server.start_in_background()
        self.server = server

    def stop(self):
        if self.server:
            self.server.close()
            self.server = None

    def answers(self, address):
        """Tell whether the user lets the device with this address in. This computer always gets in."""
        return address.is_loopback or not self.clients or any(address in network for network in self.clients)

    def urls(self):
        """Return the addresses to open on another device, the most likely one first."""
        if not self.server:
            return []
        addresses = [own.address for own in own_networks() if self.address in ('', own.address)]
        return [f'http://{address}:{self.server.port}/' for address in addresses]


def network_access():
    return current_app.extensions['network']


def is_wanted():
    return get_setting(SETTING) == 'yes'


def saved_choice():
    """Return the address to listen on and the devices to let in, as they were last chosen."""
    return get_setting(ADDRESS_SETTING), read_clients(get_setting(CLIENTS_SETTING))


def change_access(is_open, address='', clients=()):
    """Open or close the app to the network, now and when it starts again. Closing it keeps the choice."""
    if is_open:
        network_access().open(address, clients)
        save_settings(**{SETTING: 'yes', ADDRESS_SETTING: address, CLIENTS_SETTING: write_clients(clients)})
    else:
        network_access().close()
        save_settings(**{SETTING: 'no'})


def describe_access():
    """Return what Settings shows about the network."""
    access, wanted = network_access(), is_wanted()
    address, clients = saved_choice()
    is_gone = wanted and address and not is_own_address(address)
    return {
        'is_on': wanted,
        'urls': access.urls(),
        'address': address,
        'clients': write_clients(clients),
        'problem': why_closed(address) if is_gone or (wanted and not access.server) else '',
        'own': [{'address': own.address, 'range': str(own.network), 'name': own.name} for own in own_networks()],
    }


def why_closed(address):
    if address and not is_own_address(address):
        return (
            f'This computer does not have the address {address} now, so other devices cannot open the app. '
            'Choose another address, or try again when it is back.'
        )
    return 'The app could not be opened to the network.'


def read_clients(text):
    """Return the ranges of devices in a text such as "192.168.1.0/24, 10.0.0.5". A ValueError explains a mistake."""
    clients = []
    for part in filter(None, (part.strip() for part in text.split(','))):
        try:
            # Also takes a netmask, as in 192.168.1.0/255.255.255.0.
            network = IPv4Network(part, strict=False)
        except ValueError:
            raise ValueError(f'“{part}” is not a range of devices. Enter one such as 192.168.1.0/24.') from None
        if '/' not in part and part.endswith('.0'):
            raise ValueError(f'Add a netmask to {part}, such as {part}/24.')
        if network.is_global:
            raise ValueError(f'{part} includes addresses on the internet. The app only answers local networks.')
        clients.append(network)
    return tuple(dict.fromkeys(clients))


def write_clients(clients):
    return ', '.join(str(network.network_address if network.num_addresses == 1 else network) for network in clients)


def own_networks():
    """Return this computer's addresses on its local networks, the most likely one first."""
    usual = ''
    # Connecting this way sends nothing. It only makes the system choose the network it would use.
    with suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(('192.0.2.1', 9))
        usual = probe.getsockname()[0]
    found = []
    with suppress(OSError):
        for adapter in ifaddr.get_adapters():
            for ip in adapter.ips:
                # A connection without a network gives itself a link-local address.
                if ip.is_IPv4 and not (ip_address(ip.ip).is_loopback or ip_address(ip.ip).is_link_local):
                    network = IPv4Network(f'{ip.ip}/{ip.network_prefix}', strict=False)
                    found.append(OwnNetwork(ip.ip, network, ip.nice_name))
    return sorted(found, key=lambda own: (own.address != usual, own.address))


def is_own_address(address):
    return any(own.address == address for own in own_networks())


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
    """Refuse the internet, devices the user did not let in, and host names that are not the app's own.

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
    address = ip_address(request.remote_addr or '127.0.0.1')
    if address.is_global:
        return False
    if not is_server() and not (network_access().server and network_access().answers(address)):
        return False
    name = socket.gethostname().casefold()
    return is_address(host) or host in (name, f'{name}.local', *current_app.config['HOST_NAMES'])


def is_address(host):
    try:
        ip_address(host)
    except ValueError:
        return False
    return True
