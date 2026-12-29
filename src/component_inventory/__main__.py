"""The program: starts the app and opens it in the browser."""

import argparse
import os
import signal
import sqlite3
import sys
import webbrowser
from contextlib import suppress
from pathlib import Path

from . import __version__, auth
from .app import create_app
from .backups import FOLDER_NAME, BackupError
from .database import NewerInventoryError
from .network import ALL_ADDRESSES, NETWORK_PORT, is_wanted, saved_choice, write_clients
from .paths import DATABASE_NAME, carry_over, data_folder, find_old_database
from .server import WebServer

# The same one each time, because browsers keep the appearance, sorting and folded sections separately for each port.
LOCAL_PORT = 8764


def main(arguments=None):
    options = parse_arguments(arguments)
    folder = options.data_dir or data_folder()
    copy_older_inventory(folder, options.data_dir is None)
    if options.server:
        run_server(folder, options)
        return
    app = open_inventory(folder)
    if options.reset_password:
        with app.app_context():
            auth.forget_password()
        print(
            'The password was removed. Your inventory was not changed. Choose a new password in the browser.',
            flush=True,
        )
    server = listen_locally(options.port, app)
    try:
        url = f'http://127.0.0.1:{server.port}/'
        print(f'Component Inventory is running at {url}', flush=True)
        print('Keep this window open. Press Ctrl+C to stop.', flush=True)
        open_to_network(app)
        if not options.no_browser and not open_browser(url):
            print('Open the address above in your browser.', flush=True)
        with suppress(KeyboardInterrupt):
            server.serve()
    finally:
        server.close()
        app.extensions['network'].close()


def open_inventory(folder, **config):
    """Return the app for the inventory in this folder, or explain why it cannot be opened."""
    try:
        return create_app({'DATABASE': str(folder / DATABASE_NAME), **config})
    except NewerInventoryError:
        sys.exit(
            f'A newer version of the app changed the inventory in {folder}, and this version cannot read it. Use the '
            f'newer version. The inventory from before that upgrade is in the folder {FOLDER_NAME} there.'
        )
    except BackupError as error:
        sys.exit(f'The inventory was not upgraded, because it could not be backed up first. {error}')


def listen_locally(port, app):
    """Return a server for this computer on the wanted port, or else on the usual one or any free one."""
    for number in [port] if port else [LOCAL_PORT, 0]:
        server = WebServer('127.0.0.1', number, app)
        with suppress(OSError):
            server.listen()
            return server
    sys.exit(f'Port {port} is not available. Choose another one with --port.')


def run_server(folder, options):
    """Serve the app to a network from a machine of its own, without a browser there."""
    app = open_inventory(folder, IS_SERVER=True, HOST_NAMES=read_names(options.host_name))
    with app.app_context():
        if options.reset_password:
            auth.forget_password()
        is_open = auth.is_open()
        code = '' if is_open or auth.has_password() else auth.get_setup_code()
    port = options.port or NETWORK_PORT
    if options.reset_password:
        print(f'The password was removed. Your inventory was not changed. The new setup code is {code}', flush=True)
        return
    server = WebServer(ALL_ADDRESSES, port, app)
    try:
        server.listen()
    except OSError:
        sys.exit(f'Port {port} is not available. Choose another one with --port.')
    # What stops a container or a service. Ending like Ctrl+C lets running requests finish.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        print(f'Component Inventory is running on port {server.port}.', flush=True)
        if code:
            print(f'Open it in a browser and choose a password. The setup code is {code}', flush=True)
        if is_open:
            print('It has no password, so everyone who can reach it can use it and change its settings.', flush=True)
        with suppress(KeyboardInterrupt):
            server.serve()
    finally:
        server.close()


def read_names(texts):
    """Return the names the app may be opened under, from the options or else from the environment."""
    texts = texts or [os.environ.get('COMPONENT_INVENTORY_HOST_NAMES', '')]
    return tuple(name.strip().casefold() for text in texts for name in text.split(',') if name.strip())


def copy_older_inventory(folder, is_own_folder):
    old = find_old_database(folder, is_own_folder)
    try:
        if carry_over(old, folder):
            print(f'Your inventory was copied from {old}, which stays as it is.', flush=True)
    except sqlite3.Error as error:
        sys.exit(
            f'The inventory of the older version could not be copied from {old} ({error}). '
            'Open and close the older version once, then try again.'
        )


def open_to_network(app):
    """Let other devices in if the user chose that in Settings."""
    with app.app_context():
        if not is_wanted():
            return
        choice = saved_choice()
    network = app.extensions['network']
    try:
        network.open(*choice)
    except OSError as error:
        print(error, flush=True)
    else:
        who = f'Devices in {write_clients(network.clients)}' if network.clients else 'Other devices on your network'
        print(f'{who} can open it at {" or ".join(network.urls())}', flush=True)


def parse_arguments(arguments=None):
    parser = argparse.ArgumentParser(
        prog='component-inventory', description='An inventory for electronic components, in your browser.'
    )
    parser.add_argument('--data-dir', type=Path, metavar='FOLDER', help='keep the inventory in this folder')
    parser.add_argument('--port', type=int, default=0, help='use this port instead of the usual one')
    parser.add_argument('--no-browser', action='store_true', help='do not open the browser')
    parser.add_argument('--reset-password', action='store_true', help='forget the password and keep the inventory')
    parser.add_argument('--server', action='store_true', help='run for other devices, on a machine of its own')
    parser.add_argument(
        '--host-name', action='append', metavar='NAME', help='with --server: a name the app may be opened under'
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    return parser.parse_args(arguments)


def open_browser(url):
    # The packaged Linux program points this variable at its own libraries, which would break the browser.
    bundled = os.environ.get('LD_LIBRARY_PATH')
    if getattr(sys, 'frozen', False) and bundled is not None:
        original = os.environ.get('LD_LIBRARY_PATH_ORIG')
        if original is None:
            del os.environ['LD_LIBRARY_PATH']
        else:
            os.environ['LD_LIBRARY_PATH'] = original
    return webbrowser.open(url)


if __name__ == '__main__':
    main()
