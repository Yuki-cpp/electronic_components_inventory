"""Finding datasheets at the suppliers and downloading them, one by one or in the background."""

import sqlite3
from threading import Lock, Thread

from flask import current_app

from .database import get_db
from .parts import get_component, part_numbers
from .suppliers import connect, ready_suppliers
from .web import SupplierError, download_pdf


def find_component_product(component, supplier):
    numbers = part_numbers(component, supplier.key)
    return supplier.finder([numbers])(numbers)


def download_datasheet(component, supplier_key=''):
    """Save the part's datasheet, looking up its link at the supplier first if it has none."""
    db = get_db()
    url = component['datasheet_url']
    if not url:
        supplier = connect(supplier_key)
        product = find_component_product(component, supplier)
        url = product['datasheet_url'] if product else ''
        if not url:
            raise SupplierError(f'{supplier.name} lists no datasheet for this part.')
        db.execute('UPDATE components SET datasheet_url = ? WHERE id = ?', (url, component['id']))
        db.commit()
    # Parts of one series often share a large catalog, which only needs downloading once.
    shared = db.execute(
        """SELECT content FROM component_datasheet JOIN components ON components.id = component_id
        WHERE datasheet_url = ? AND from_link = 1 LIMIT 1""",
        (url,),
    ).fetchone()
    try:
        content = shared['content'] if shared else download_pdf(url)
    except SupplierError as error:
        raise SupplierError(
            f'The link is saved, but the PDF was not: {error} Open the link, then drop the PDF on the part.'
        ) from None
    try:
        save_datasheet(db, component['id'], content, from_link=True)
    except sqlite3.IntegrityError:
        db.rollback()
        raise SupplierError('The part was deleted or renamed in the meantime.') from None


def save_datasheet(db, component_id, content, from_link=False):
    db.execute(
        'INSERT OR REPLACE INTO component_datasheet (component_id, content, from_link) VALUES (?, ?, ?)',
        (component_id, content, from_link),
    )
    db.commit()


def new_datasheet_job():
    """Return the state of the background download. 'seen' tells whether a page showed how it ended."""
    state = {'running': False, 'seen': True, 'total': 0, 'saved': [], 'failed': []}
    return {'lock': Lock(), 'queue': [], 'suppliers': {}, **state}


def start_datasheet_downloads(component_ids, supplier_key=''):
    """Download datasheets in the background for the parts that lack one. Return how many were added.

    The links of parts without one are looked up at the given supplier.
    """
    connected = bool(ready_suppliers())
    wanted = [
        component
        for component in (get_component(component_id) for component_id in dict.fromkeys(component_ids))
        if component and not component['has_datasheet'] and (connected or component['datasheet_url'])
    ]
    job = current_app.extensions['datasheet_job']
    with job['lock']:
        added = [component['id'] for component in wanted if component['id'] not in job['queue']]
        if not added:
            return 0
        if not job['running']:
            job.update(total=0, saved=[], failed=[])
        job['queue'].extend(added)
        job['suppliers'].update(dict.fromkeys(added, supplier_key))
        job['total'] += len(added)
        job['seen'] = False
        if not job['running']:
            job['running'] = True
            Thread(target=run_datasheet_job, args=(current_app._get_current_object(),), daemon=True).start()
    return len(added)


def run_datasheet_job(app):
    job = app.extensions['datasheet_job']
    while True:
        with job['lock']:
            if not job['queue']:
                job['running'] = False
                return
            component_id = job['queue'][0]
            supplier_key = job['suppliers'].get(component_id, '')
        error = None
        try:
            with app.app_context():
                component = get_component(component_id)
                if component is None:
                    error = 'The part no longer exists.'
                elif not component['has_datasheet']:
                    download_datasheet(component, supplier_key)
        except SupplierError as problem:
            error = str(problem)
        except Exception:
            # One bad part must not stop the others, nor leave the progress message running forever.
            app.logger.exception('Datasheet download failed for %s', component_id)
            error = 'The datasheet could not be saved.'
        with job['lock']:
            job['suppliers'].pop(job['queue'].pop(0), None)
            if error:
                job['failed'].append({'id': component_id, 'error': error})
            else:
                job['saved'].append(component_id)


def datasheet_job_status():
    job = current_app.extensions['datasheet_job']
    with job['lock']:
        return {
            'running': job['running'],
            'seen': job['seen'],
            'total': job['total'],
            'saved': list(job['saved']),
            'failed': list(job['failed']),
        }
