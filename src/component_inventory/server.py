"""The web server. The program runs one for this computer, and one for the local network if the user wants that."""

from contextlib import suppress
from threading import Thread

from cheroot.errors import MaxSizeExceeded
from cheroot.wsgi import Server

# Only a backup may be this large. The app itself refuses anything else over a few MB.
MAX_REQUEST = 4 * 1024 * 1024 * 1024
# How much of a refused request is still read. It is more than any file but a backup.
MAX_UNREAD = 65 * 1024 * 1024


def read_to_the_end(app):
    """Let the app answer only after the whole request has arrived.

    When it refuses an upload without reading it, the connection would close while the browser is still sending. The
    browser would then report a broken connection instead of the reason.
    """

    def answer(environ, start_response):
        response = app(environ, start_response)
        with suppress(OSError, ValueError, MaxSizeExceeded):
            unread = MAX_UNREAD
            while unread > 0 and (data := environ['wsgi.input'].read(64 * 1024)):
                unread -= len(data)
        return response

    return answer


class WebServer(Server):
    """A server that can start and stop while the program keeps running."""

    def __init__(self, host, port, app):
        super().__init__((host, port), read_to_the_end(app), numthreads=16, request_queue_size=32)
        self.max_request_body_size = MAX_REQUEST
        self.max_request_header_size = 64 * 1024
        self.shutdown_timeout = 2
        self.thread = None

    @property
    def port(self):
        return self.bind_addr[1]

    def error_log(self, msg='', level=20, traceback=False):
        # Browsers often drop connections, which is no news for the user.
        if traceback:
            super().error_log(msg, level, traceback)

    def listen(self):
        """Take the port. An OSError says that it cannot be used."""
        self.prepare()

    def start_in_background(self):
        self.thread = Thread(target=self.serve, daemon=True)
        self.thread.start()

    def close(self):
        self.stop()
        if self.thread:
            self.thread.join(5)
