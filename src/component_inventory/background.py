"""Work on many parts that goes on while the app is used."""

from threading import Lock, Thread

from flask import current_app

from .web import SupplierError

# Websites that fail for this many parts in a row are not asked about the others.
MAX_SILENT = 3


class NoAnswer(SupplierError):
    """Nothing that was asked gave an answer, which is unlikely to be about this one part."""


class Job:
    """Does one thing for one part after the other, so that no website is asked too much at once.

    'work' gets a component ID and what was given with it, and raises a SupplierError if it fails.
    """

    def __init__(self, work, failure):
        self.work = work
        self.failure = failure
        self.lock = Lock()
        self.queue = []
        self.running = False
        # Whether a page showed how it ended.
        self.seen = True
        self.total = 0
        self.saved = []
        self.failed = []

    def start(self, component_ids, option=''):
        """Add parts that are not waiting yet. Return how many were added."""
        with self.lock:
            waiting = {component_id for component_id, _option in self.queue}
            added = [component_id for component_id in dict.fromkeys(component_ids) if component_id not in waiting]
            if not added:
                return 0
            if not self.running:
                self.total, self.saved, self.failed = 0, [], []
            self.queue.extend((component_id, option) for component_id in added)
            self.total += len(added)
            self.seen = False
            if not self.running:
                self.running = True
                Thread(target=self.run, args=(current_app._get_current_object(),), daemon=True).start()
        return len(added)

    def run(self, app):
        silent = 0
        while True:
            with self.lock:
                if not self.queue:
                    self.running = False
                    return
                component_id, option = self.queue[0]
            error = None
            try:
                with app.app_context():
                    self.work(component_id, option)
                silent = 0
            except SupplierError as problem:
                error = str(problem)
                silent = silent + 1 if isinstance(problem, NoAnswer) else 0
            except Exception:
                # One bad part must not stop the others, nor leave the progress message running forever.
                app.logger.exception('Background work failed for %s', component_id)
                error = self.failure
            with self.lock:
                self.queue.pop(0)
                if error:
                    self.failed.append({'id': component_id, 'error': error})
                else:
                    self.saved.append(component_id)
                if silent == MAX_SILENT:
                    silent = 0
                    skipped = 'Not tried, because the websites did not answer for the parts before it.'
                    self.failed.extend({'id': waiting, 'error': skipped} for waiting, _option in self.queue)
                    self.queue.clear()

    def cancel(self):
        """Give up on the parts that are still waiting. The one that is being worked on is finished."""
        with self.lock:
            self.total -= len(self.queue[1:])
            del self.queue[1:]

    def mark_seen(self):
        with self.lock:
            self.seen = not self.running

    def status(self):
        with self.lock:
            return {
                'running': self.running,
                'seen': self.seen,
                'total': self.total,
                'saved': list(self.saved),
                'failed': list(self.failed),
            }
