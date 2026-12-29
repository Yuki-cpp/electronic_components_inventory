"""Importing orders: choose an order, review its lines, then save them."""

import re
import sqlite3

from flask import Blueprint, request
from pypdf.errors import PdfReadError

from ..cad_search import start_fetching_missing
from ..database import get_db
from ..datasheets import start_datasheet_downloads
from ..forms import validate_component_form
from ..import_history import list_orders, look_up_imported, record_import
from ..import_review import (
    build_import_review_rows,
    delete_import_review,
    get_import_review,
    parse_import_quantity,
    store_import_review,
)
from ..labels import order_lines, read_label
from ..lcsc import parse_order_file
from ..orders import enrich_order_items, merge_orders, parse_sales_order_pdf
from ..parts import find_components, insert_component, part_exists
from ..stock_history import record_change
from ..suppliers import SUPPLIERS, choose_supplier, connect, is_enabled
from ..web import SupplierError
from .common import ApiError, body, is_yes, read_form, text_field

bp = Blueprint('orders', __name__, url_prefix='/api/orders')

MAX_ORDER_PDF = 5 * 1024 * 1024
MAX_ORDER_PDFS = 20
MAX_UPLOAD = 50 * 1024 * 1024
MAX_LINES = 100
MAX_ALL_LINES = 200
EXPIRED = 'This import review has expired. Choose the order again.'
TOO_LARGE = 'The PDFs must be smaller than 50 MB in total.'


@bp.post('/pdf')
def upload_order():
    """Read one or more order PDFs. One that cannot be used does not stop the others."""
    request.max_content_length = MAX_UPLOAD
    uploads = [upload for upload in request.files.getlist('pdf') if upload.filename]
    if not uploads:
        raise ApiError('Choose a DigiKey sales-order PDF to upload.')
    if len(uploads) > MAX_ORDER_PDFS:
        raise ApiError(f'Choose at most {MAX_ORDER_PDFS} PDFs at a time.')
    orders, files, seen, count = [], [], {}, 0
    for upload in uploads:
        name = upload.filename.replace('\\', '/').rsplit('/', 1)[-1]
        file_data = upload.read()
        try:
            items = read_order_pdf(file_data)
            identity = items[0].get('order_number') or file_data
            if identity in seen:
                raise ValueError(f'Left out, because it is the same order as {seen[identity]}.')
            if count + len(items) > MAX_ALL_LINES:
                raise ValueError(f'Left out, because one import can have {MAX_ALL_LINES} lines. Import it separately.')
        except ValueError as error:
            files.append({'name': name, 'error': str(error)})
            continue
        seen[identity] = name
        count += len(items)
        orders.append((name, items))
        files.append({'name': name, 'lines': len(items), 'error': ''})
    if not orders:
        raise ApiError(*(file['error'] if len(files) == 1 else f'{file["name"]}: {file["error"]}' for file in files))
    return {'token': store_import_review({'items': merge_orders(orders), 'files': files if len(files) > 1 else []})}


def read_order_pdf(file_data):
    """Return the order lines in a PDF. A ValueError says why there are none."""
    if len(file_data) > MAX_ORDER_PDF:
        raise ValueError(f'The PDF must be smaller than {MAX_ORDER_PDF // (1024 * 1024)} MB.')
    if not file_data.startswith(b'%PDF-'):
        raise ValueError('This is not a valid PDF file.')
    try:
        items = parse_sales_order_pdf(file_data)
    except (PdfReadError, ValueError, OSError):
        raise ValueError('Could not read DigiKey order lines from this PDF.') from None
    if len(items) > MAX_LINES:
        raise ValueError(f'This order has more than {MAX_LINES} lines, which is too many to import.')
    return items


@bp.post('/number')
def import_order_number():
    form = body()
    order_number = re.sub(r'[\s#-]', '', text_field(form, 'order_number'))
    if not re.fullmatch(r'[0-9]{1,12}', order_number):
        raise ApiError('Enter the order number, which has only digits.')
    supplier = choose_supplier(text_field(form, 'supplier'), for_orders=True)
    review = {'supplier': supplier.key, 'order_number': order_number, 'files': []}
    return {'token': store_import_review(review)}


@bp.get('/history')
def show_history():
    return {'orders': list_orders()}


@bp.post('/labels')
def read_labels():
    """Tell what the barcodes of labels say, in the same order. Nothing is looked up or saved."""
    return {'labels': [read_label(code) for code in read_codes()]}


@bp.post('/bags')
def import_bags():
    """Import only the parts on the labels, for an order that the supplier does not give."""
    # The same code twice is most likely the same bag.
    labels = [label for label in map(read_label, dict.fromkeys(read_codes())) if label]
    labels = [label for label in labels if label['manufacturer_part_number']]
    if not labels:
        raise ApiError('Scan the label of at least one bag first.')
    supplier = SUPPLIERS[labels[0]['supplier']]
    if any(label['supplier'] != supplier.key for label in labels):
        raise ApiError('Import the bags of each supplier separately.')
    if not is_enabled(supplier.key):
        raise ApiError(f'Turn on {supplier.name} in Settings first.')
    return {'token': store_import_review({'items': merge_orders(order_lines(labels)), 'files': []})}


@bp.post('/file')
def upload_order_file():
    """Read an order that the user downloaded from LCSC's website."""
    request.max_content_length = MAX_UPLOAD
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        raise ApiError('Choose the CSV file of an LCSC order.')
    supplier = SUPPLIERS['lcsc']
    if not is_enabled(supplier.key):
        raise ApiError(f'Turn on {supplier.name} in Settings first.')
    order_number = text_field(request.form, 'order_number').lstrip('#').upper()
    if not re.fullmatch(r'[A-Z0-9]{0,40}', order_number):
        raise ApiError('An LCSC order number has only letters and digits. You can leave it out.')
    file_data = upload.read(MAX_ORDER_PDF + 1)
    if len(file_data) > MAX_ORDER_PDF:
        raise ApiError(f'The file must be smaller than {MAX_ORDER_PDF // (1024 * 1024)} MB.')
    try:
        items = parse_order_file(file_data, order_number)
    except ValueError as error:
        raise ApiError(str(error)) from None
    if len(items) > MAX_LINES:
        raise ApiError(f'This order has more than {MAX_LINES} lines, which is too many to import.')
    return {
        'token': store_import_review(
            {'items': merge_orders([(f'order {order_number}' if order_number else 'the file', items)]), 'files': []}
        )
    }


def read_codes():
    codes = body().get('codes')
    if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
        raise ApiError('Scan a label first.')
    if len(codes) > MAX_LINES:
        raise ApiError(f'One import can have {MAX_LINES} labels. Import these first.')
    return codes


@bp.get('/review')
def review_order():
    """Return the lines to review. The first time, this asks the supplier about the order and its parts."""
    review = require_review(request.args.get('token'))
    with review['lock']:
        if 'lines' not in review:
            items = review['items'] if 'items' in review else find_order(review['supplier'], review['order_number'])
            lines, lookup_error = look_up_lines(items)
            review.update(lines=lines, lookup_error=lookup_error)
        rows = build_import_review_rows(review['lines'])
        # Compared when it is saved, in case the same order is imported on another page meanwhile.
        review['imported'] = [row['imported'] for row in rows]
    supplier = SUPPLIERS[review['lines'][0]['supplier']]
    components, _errors = find_components({})
    return {
        'rows': rows,
        'files': review['files'],
        'lookup_error': review['lookup_error'],
        'supplier': {
            'key': supplier.key,
            'name': supplier.name,
            'is_shop': supplier.is_shop,
            'is_ready': supplier.is_ready(),
        },
        'targets': [
            {key: component[key] for key in ('id', 'description', 'component_type', 'quantity')}
            for component in components
        ],
    }


def require_review(token):
    review = get_import_review(token)
    if not review:
        raise ApiError(EXPIRED, status=410)
    return review


def find_order(supplier_key, order_number):
    supplier = connect(supplier_key, for_orders=True)
    items = supplier.find_order_lines(order_number)
    if not items:
        raise SupplierError(
            f'{supplier.name} found no parts for order {order_number}. '
            f'It must belong to the {supplier.name} account you connected.'
        )
    if len(items) > MAX_LINES:
        raise SupplierError(f'This order has more than {MAX_LINES} lines, which is too many to import.')
    items = [{**item, 'order_number': order_number} for item in items]
    return merge_orders([(f'order {order_number}', items)])


@bp.post('/commit')
def commit_import():
    form = body()
    token = text_field(form, 'token')
    # Waiting for the lock and then looking again means that pressing the button twice cannot save an order twice.
    with require_review(token)['lock']:
        review = require_review(token)
        if 'lines' not in review:
            raise ApiError('Review the order first.', status=409)
        lines = review['lines']
        restocks, additions, errors = read_reviewed_lines(lines, form.get('lines'))
        if not (restocks or additions or errors):
            errors.append('Choose at least one order line to add or restock.')
        if errors:
            raise ApiError(*errors)
        try:
            save_import(lines, restocks, additions, review['imported'])
        except sqlite3.Error:
            raise ApiError(
                'The inventory was not changed because the order could not be saved. Review the lines and try again.'
            ) from None
        delete_import_review(token)

    imported = [
        *(component_id for component_id, _quantity, _index in restocks),
        *(component['id'] for component, _fields, _index in additions),
    ]
    if is_yes(form.get('download_datasheets')):
        start_datasheet_downloads(imported, lines[0]['supplier'])
    if is_yes(form.get('fetch_cad_files')):
        start_fetching_missing(imported)
    count = len(restocks) + len(additions)
    return {'message': f'Imported {count} {lines[0]["supplier_name"]} order line{"" if count == 1 else "s"}.'}


def look_up_lines(items):
    """Look up the ordered parts at their supplier. Return the lines to review, and what went wrong, if anything."""
    lookup_error = None
    find_line_product = None
    try:
        supplier = connect(items[0]['supplier'])
        numbers = {id(item): (item['supplier_part_number'], item['manufacturer_part_number']) for item in items}
        find_product = supplier.finder(list(numbers.values()))
    except SupplierError as error:
        # Without a connection the review page explains how to get one.
        lookup_error = error if SUPPLIERS[items[0]['supplier']].is_ready() else None
    else:

        def find_line_product(item):
            return find_product(numbers[id(item)])

    lines, line_error = enrich_order_items(items, find_line_product)
    return lines, str(lookup_error or line_error or '')


def read_reviewed_lines(lines, reviewed):
    """Return the parts to restock as (ID, quantity, line), the ones to add as (part, fields, line), and the errors."""
    restocks = []
    additions = []
    errors = []
    new_ids = set()
    reviewed = reviewed if isinstance(reviewed, list) else []
    for index, line in enumerate(lines):
        form = read_form(reviewed[index]) if index < len(reviewed) else {}
        action = form.get('action')
        if action == 'skip':
            continue
        if action not in ('new', 'update'):
            errors.append(f'Line {line["line_number"]}: choose add, restock, or skip.')
            continue
        quantity = parse_import_quantity(form.get('quantity'), line['line_number'], errors)
        if quantity is None:
            continue
        if action == 'update':
            target_id = text_field(form, 'target_id')
            if get_db().execute('SELECT 1 FROM components WHERE id = ?', (target_id,)).fetchone():
                restocks.append((target_id, quantity, index))
            else:
                errors.append(f'Line {line["line_number"]}: choose an existing component to restock.')
            continue

        component, custom_fields, line_errors = validate_component_form(form)
        if component['id']:
            if component['id'].casefold() in new_ids:
                line_errors.append(f'Duplicate Part ID "{component["id"]}" in this import.')
            elif part_exists(component['id']):
                line_errors.append(f'A component with ID "{component["id"]}" already exists.')
            new_ids.add(component['id'].casefold())
        errors.extend(f'Line {line["line_number"]}: {error}' for error in line_errors)
        additions.append((component, custom_fields, index))
    return restocks, additions, errors


def save_import(lines, restocks, additions, imported):
    """Save every line, or none of them if one fails."""
    db = get_db()
    try:
        db.execute('BEGIN IMMEDIATE')
        for *_, index in [*restocks, *additions]:
            before = look_up_imported(lines[index])
            if before['quantity'] != (imported[index] or {'quantity': 0})['quantity']:
                raise ApiError(
                    'Parts of this order were imported or undone in the meantime. Reload the page to see what is left.',
                    status=409,
                )
        for component_id, quantity, index in restocks:
            cursor = db.execute('UPDATE components SET quantity = quantity + ? WHERE id = ?', (quantity, component_id))
            if not cursor.rowcount:
                raise sqlite3.IntegrityError('The part to restock no longer exists.')
            stock = db.execute('SELECT quantity FROM components WHERE id = ?', (component_id,)).fetchone()['quantity']
            change = record_change(db, component_id, quantity, stock, 'order')
            record_import(db, lines[index], component_id, change)
            db.execute('DELETE FROM order_marks WHERE component_id = ?', (component_id,))
        for component, custom_fields, index in additions:
            insert_component(db, component, custom_fields)
            change = record_change(db, component['id'], component['quantity'], component['quantity'], 'added')
            record_import(db, lines[index], component['id'], change)
        db.commit()
    except (ApiError, sqlite3.Error):
        db.rollback()
        raise
