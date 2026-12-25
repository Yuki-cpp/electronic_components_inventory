"""Check the image with the compose file, the way a user starts it: python packaging/docker/check.py

It needs Docker and the image, built with: docker build -t ghcr.io/yuki-cpp/electronic_components_inventory .
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

ROOT = Path(__file__).resolve().parents[2]
URL = 'http://localhost:8765/'
PASSWORD = 'made-up password'


class Browser:
    def __init__(self):
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(self, method, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        request = Request(f'{URL}{path}', body, {'X-Inventory': '1', 'Content-Type': 'application/json'}, method=method)
        try:
            reply = self.opener.open(request, timeout=10)
        except HTTPError as error:
            reply = error
        with reply:
            text = reply.read()
            return reply.status, json.loads(text) if reply.headers.get_content_type() == 'application/json' else text


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        shutil.copy(ROOT / 'compose.yaml', folder)

        def compose(*arguments):
            command = ['docker', 'compose', *arguments]
            return subprocess.run(command, cwd=folder, check=True, capture_output=True, text=True).stdout

        try:
            check(compose)
            owners = compose('exec', 'inventory', 'stat', '-c', '%u', '/data/inventory-v2.sqlite3')
            expect('the server owns the inventory without being root', owners.strip() == '1000')
            user = compose('exec', 'inventory', 'sh', '-c', 'grep Uid /proc/1/status')
            expect('the server does not run as root', user.split()[1] == '1000')
        finally:
            print(compose('logs'))
            # The folder belongs to the server now. Give it back, so that it can be deleted.
            compose('exec', '--user', 'root', 'inventory', 'chown', '-R', str(os.getuid()), '/data')
            compose('down')


def check(compose):
    browser = start(compose)
    status, page = browser.call('GET', '')
    expect('the interface is there', status == 200 and b'<div id="root">' in page)
    expect('nothing is answered without a password', browser.call('GET', 'api/parts')[0] == 401)
    status, _ = browser.call('POST', 'api/session/setup', {'password': PASSWORD})
    expect('nobody can claim the server without the code', status == 403)
    code = read_code(compose('logs'))
    status, _ = browser.call('POST', 'api/session/setup', {'password': PASSWORD, 'code': code})
    expect('the code from the log lets me choose the password', status == 200)
    part = {'id': 'KEPT', 'component_type': 'Others', 'description': 'x', 'quantity': 3}
    expect('a part is saved', browser.call('POST', 'api/parts', part)[0] == 201)
    expect('the settings are within reach', browser.call('GET', 'api/settings')[0] == 200)

    began = time.monotonic()
    compose('down')
    expect('it stops at once when it is asked to', time.monotonic() - began < 8)
    browser = start(compose)
    expect('the password is kept', browser.call('POST', 'api/session', {'password': PASSWORD})[0] == 200)
    expect('the parts are kept', browser.call('GET', 'api/part?id=KEPT')[1]['part']['quantity'] == 3)

    code = read_code(compose('exec', 'inventory', 'inventory', '--reset-password'))
    expect('a reset signs everyone out', browser.call('GET', 'api/parts')[0] == 401)
    new = {'password': 'another password', 'code': code}
    expect('a reset gives a new code', browser.call('POST', 'api/session/setup', new)[0] == 200)
    expect('a reset keeps the parts', browser.call('GET', 'api/part?id=KEPT')[0] == 200)


def start(compose):
    compose('up', '-d')
    browser = Browser()
    for _ in range(60):
        try:
            if browser.call('GET', 'api/session')[0] == 200:
                return browser
        except (URLError, OSError):
            pass
        time.sleep(0.5)
    raise SystemExit(f'The server does not answer.\n{compose("logs")}')


def read_code(text):
    return re.findall(r'setup code is (\S+)', text)[-1]


def expect(what, is_true):
    if not is_true:
        raise SystemExit(f'Not as expected: {what}.')
    print(f'Checked: {what}.')


if __name__ == '__main__':
    main()
