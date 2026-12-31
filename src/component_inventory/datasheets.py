"""Finding datasheets at the suppliers and downloading them, one by one or in the background."""

import sqlite3

from flask import current_app

from .background import Job
from .database import get_db
from .parts import get_component, part_numbers
from .suppliers import SUPPLIERS, connect, ready_suppliers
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
            f'The link is saved, but the PDF was not: {error} Open the link, save the PDF, then upload it to the part.'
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


def start_datasheet_downloads(component_ids, supplier_key=''):
    """Download datasheets in the background for the parts that lack one. Return how many were added.

    The links of parts without one are looked up at the given supplier.
    """
    # LCSC has no links to datasheets without its API.
    connected = bool(ready_suppliers()) and (supplier_key not in SUPPLIERS or SUPPLIERS[supplier_key].is_shop)
    wanted = [
        component['id']
        for component in (get_component(component_id) for component_id in dict.fromkeys(component_ids))
        if component and not component['has_datasheet'] and (connected or component['datasheet_url'])
    ]
    return current_app.extensions['datasheet_job'].start(wanted, supplier_key)


def new_datasheet_job():
    return Job(download_missing_datasheet, 'The datasheet could not be saved.')


def download_missing_datasheet(component_id, supplier_key):
    component = get_component(component_id)
    if component is None:
        raise SupplierError('The part no longer exists.')
    if not component['has_datasheet']:
        download_datasheet(component, supplier_key)
