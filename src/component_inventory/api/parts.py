"""Listing, adding, changing, deleting and restoring parts."""

import csv
import io
import json

from flask import Blueprint, Response, request

from ..cad_search import start_fetching_missing
from ..categories import normalize_category, show_category, split_category
from ..database import get_db
from ..datasheets import start_datasheet_downloads
from ..forms import MAX_STOCK, component_form_data, read_minimum, validate_component_form, whole_number
from ..orders import enrich_order_item
from ..part_list import (
    build_active_filters,
    build_category_tree,
    build_export,
    build_part_table,
    category_path,
    in_group,
)
from ..parts import (
    MAX_DELETED_PARTS,
    add_related_data,
    find_by_part_number,
    find_components,
    get_component,
    insert_component,
    move_to_deleted,
    part_exists,
    restore_rows,
    suggest_search,
    update_component,
)
from ..projects import list_projects_with
from ..refill import add_component
from ..stock_history import MAX_NOTE, change_stock, list_changes, record_change, undo_change
from ..substitutes import find_substitutes
from ..suppliers import connect
from .common import ApiError, body, count_parts, is_yes, text_field, text_list

bp = Blueprint('parts', __name__, url_prefix='/api')

NOT_FOUND = 'Component not found.'


@bp.get('/parts')
def list_parts():
    filters = request.args.to_dict()
    found, errors = find_components(filters)
    group = split_category(filters.get('group', ''))
    columns, rows = build_part_table([component for component in found if in_group(component, group)])
    return {
        'parts': [{**describe_part(component), 'cells': cells} for component, cells in rows],
        'columns': columns,
        'tree': build_category_tree(found, group),
        'total': len(found),
        'filters': build_active_filters(filters),
        'errors': errors,
        'suggestion': suggest_search(filters) if filters.get('q') and not (found or errors) else '',
    }


@bp.get('/parts/export')
def export_parts():
    """Return the listed parts as a spreadsheet."""
    filters = request.args.to_dict()
    found, errors = find_components(filters)
    if errors:
        raise ApiError(*errors)
    group = split_category(filters.get('group', ''))
    # Where numbers have a decimal comma, spreadsheets expect a semicolon between the columns.
    separator = ';' if filters.get('separator') == ';' else ','
    text = io.StringIO(newline='')
    csv.writer(text, delimiter=separator).writerows(
        build_export([component for component in found if in_group(component, group)])
    )
    # Excel only reads "Ω" and "μ" right when the file starts with this mark.
    return Response(
        text.getvalue().encode('utf-8-sig'),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=parts.csv'},
    )


def describe_part(component):
    return {**component, 'category_text': show_category(component['category']), 'path': category_path(component)}


def list_attachments(component_id):
    rows = get_db().execute(
        'SELECT id, filename, size, photo_type FROM part_files WHERE component_id = ? ORDER BY id', (component_id,)
    )
    return [
        {**{key: row[key] for key in ('id', 'filename', 'size')}, 'is_photo': bool(row['photo_type'])} for row in rows
    ]


def require_part():
    """Return the part whose ID is in the address. IDs can hold slashes, so they are not part of the path."""
    component = get_component(request.args.get('id', ''))
    if component is None:
        raise ApiError(NOT_FOUND, status=404)
    return component


@bp.get('/part')
def show_part():
    component = require_part()
    form = component_form_data(component)
    form['category'] = show_category(component['category'])
    return {
        'part': describe_part(add_related_data([component])[0]),
        'form': form,
        'changes': list_changes(component['id']),
        'substitutes': [describe_part(other) for other in find_substitutes(component)],
        'projects': list_projects_with(component['id']),
        'files': list_attachments(component['id']),
    }


@bp.get('/lookup')
def look_up_part():
    """Return the form for a new part, filled in with what a supplier knows about it."""
    part_number = request.args.get('part_number', '').strip()
    if not part_number:
        raise ApiError('Enter a part number.')
    supplier = connect(request.args.get('supplier', ''))
    numbers = (part_number,)
    product = supplier.finder([numbers])(numbers)
    if product is None:
        raise ApiError(
            f'{supplier.name} does not know the part number "{part_number}". '
            'Check it, or fill in the details yourself.',
            status=404,
        )
    existing = find_by_part_number(find_components({})[0], product['part_number'])
    if existing:
        return {'existing': describe_part(existing[0]), 'form': None}

    is_own_number = part_number.casefold() == product['part_number'].casefold()
    # Which packaging was meant is only known if the supplier's own number was typed, or if there is just one.
    offers = product['offers']
    supplier_number = offers[0]['number'] if len(offers) == 1 else '' if is_own_number else part_number
    details = enrich_order_item(
        {
            'manufacturer_part_number': product['part_number'],
            'supplier': supplier.key,
            'supplier_part_number': supplier_number,
            'description': product['part_number'],
        },
        product,
    )
    return {
        'existing': None,
        'form': {
            **{name: value for name, value in details.items() if isinstance(value, str)},
            'id': product['part_number'],
            'category': show_category(details['category']),
            'capacitance_unit': details.get('capacitance_unit') or 'uF',
            'inductance_unit': details.get('inductance_unit') or 'uH',
            'custom_fields': [{'name': name, 'value': value} for name, value in details['custom_fields']],
        },
    }


@bp.post('/parts')
def create_component():
    form = body()
    component, custom_fields, errors = validate_component_form(form)
    check_id(component['id'], errors)
    if errors:
        raise ApiError(*errors)
    db = get_db()
    insert_component(db, component, custom_fields)
    record_change(db, component['id'], component['quantity'], component['quantity'], 'added')
    db.commit()
    if is_yes(form.get('download_datasheet')):
        start_datasheet_downloads([component['id']], text_field(form, 'supplier'))
    if is_yes(form.get('fetch_cad_files')):
        start_fetching_missing([component['id']])
    return {'message': f'{component["id"]} was added.', 'id': component['id']}, 201


def check_id(component_id, errors, other_than=None):
    if component_id and part_exists(component_id, other_than):
        errors.append(f'A component with ID "{component_id}" already exists.')


@bp.put('/part')
def edit_component():
    old = require_part()
    component, custom_fields, errors = validate_component_form(body())
    check_id(component['id'], errors, other_than=old['id'])
    if errors:
        raise ApiError(*errors)
    db = get_db()
    update_component(db, old['id'], component, custom_fields)
    record_change(db, component['id'], component['quantity'] - old['quantity'], component['quantity'], 'edit')
    db.commit()
    return {'message': f'{component["id"]} was updated.', 'id': component['id']}


@bp.post('/part/stock')
def adjust_stock():
    form = body()
    is_step = is_yes(form.get('is_step')) and whole_number(form.get('delta')) in (1, -1)
    return adjust(require_part()['id'], form, 'step' if is_step else 'change')


def adjust(component_id, form, reason):
    """Change the stock by a number of pieces, and remember it with the note."""
    db = get_db()
    delta = whole_number(form.get('delta'))
    if not delta or abs(delta) > MAX_STOCK:
        raise ApiError('Stock adjustment must be a non-zero whole number.')
    note = text_field(form, 'note')
    if len(note) > MAX_NOTE:
        raise ApiError(f'The note can have at most {MAX_NOTE} characters.')
    db.execute('BEGIN IMMEDIATE')
    quantity = change_stock(db, component_id, delta)
    if quantity is not None:
        record_change(db, component_id, delta, quantity, reason, note)
    db.commit()
    if quantity is None:
        limit = f'raised above {MAX_STOCK:,}' if delta > 0 else 'reduced below zero'
        raise ApiError(f'Quantity cannot be {limit}.')
    return {'message': 'Inventory quantity updated.', 'quantity': quantity}


@bp.post('/part/stock/undo')
def undo_stock_change():
    component_id = require_part()['id']
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    try:
        quantity = undo_change(db, component_id, text_field(body(), 'change'))
    except LookupError:
        raise ApiError('That change can no longer be undone.', status=409) from None
    finally:
        db.commit()
    if quantity is None:
        raise ApiError('That change cannot be undone, because the stock would be less than zero or too large.')
    return {'message': 'The change was undone.', 'quantity': quantity}


MAX_TAG = 40
MAX_TAGS = 20


def read_tags(values):
    """Return the tags of a list without repeats, or raise ApiError."""
    if not isinstance(values, list):
        raise ApiError('The tags must be a list.')
    tags = {}
    for value in values:
        tag = ' '.join(str(value).split())
        if not tag:
            continue
        if len(tag) > MAX_TAG:
            raise ApiError(f'A tag can have at most {MAX_TAG} characters.')
        tags.setdefault(tag.casefold(), tag)
    if len(tags) > MAX_TAGS:
        raise ApiError(f'A part can have at most {MAX_TAGS} tags.')
    return list(tags.values())


def save_tags(db, component_id, tags):
    db.execute('DELETE FROM part_tags WHERE component_id = ?', (component_id,))
    db.executemany('INSERT INTO part_tags (component_id, tag) VALUES (?, ?)', [(component_id, tag) for tag in tags])


@bp.put('/part/marks')
def change_marks():
    """Mark a part as a favorite or as needing a review, or give it tags. What is left out stays as it is."""
    component_id = require_part()['id']
    form = body()
    db = get_db()
    for name in ('is_favorite', 'needs_review'):
        if name in form:
            db.execute(f'UPDATE components SET {name} = ? WHERE id = ?', (int(is_yes(form[name])), component_id))
    if 'tags' in form:
        save_tags(db, component_id, read_tags(form['tags']))
    db.commit()
    return {
        'message': f'{component_id} was changed.',
        'part': describe_part(add_related_data([get_component(component_id)])[0]),
    }


@bp.get('/tags')
def list_tags():
    rows = get_db().execute('SELECT MIN(tag) AS tag, COUNT(*) AS parts FROM part_tags GROUP BY tag ORDER BY tag')
    return {'tags': [dict(row) for row in rows]}


@bp.delete('/part/order')
def remove_order_mark():
    """Forget that a part is on order, such as when the order was never placed."""
    component_id = require_part()['id']
    db = get_db()
    db.execute('DELETE FROM order_marks WHERE component_id = ?', (component_id,))
    db.commit()
    return {'message': f'{component_id} is no longer marked as on order.'}


@bp.delete('/part')
def delete_component():
    component_id = require_part()['id']
    db = get_db()
    db.execute('BEGIN IMMEDIATE')
    deleted_id = move_to_deleted(db, component_id)
    db.commit()
    if not deleted_id:
        raise ApiError(NOT_FOUND, status=404)
    return {'message': f'{component_id} was deleted.', 'deleted': [deleted_id]}


@bp.post('/parts/change')
def change_components():
    """Do one thing with all the parts that were ticked in the list."""
    form = body()
    ids = set(text_list(form, 'ids'))
    components = [component for component in find_components({})[0] if component['id'] in ids]
    if not components:
        raise ApiError('Tick at least one part.')
    count = count_parts(len(components))
    action = form.get('action')
    db = get_db()
    if action == 'delete':
        if len(components) > MAX_DELETED_PARTS:
            # More could not be restored.
            raise ApiError(f'Delete at most {MAX_DELETED_PARTS} parts at a time, so that you can undo it.')
        db.execute('BEGIN IMMEDIATE')
        deleted = [move_to_deleted(db, component['id']) for component in components]
        db.commit()
        text = f'{count} {"was" if len(components) == 1 else "were"} deleted.'
        return {'message': text, 'deleted': [deleted_id for deleted_id in deleted if deleted_id]}
    if action in ('tag', 'untag'):
        [tag] = read_tags([text_field(form, 'value')]) or ['']
        if not tag:
            raise ApiError('Enter the tag.')
        for component in components:
            others = [old for old in component['tags'] if old.casefold() != tag.casefold()]
            save_tags(db, component['id'], read_tags([*others, tag] if action == 'tag' else others))
        db.commit()
        return {'message': f'{count} {"got" if action == "tag" else "lost"} the tag {tag}.'}
    if action in ('favorite', 'review', 'reviewed'):
        column, value = ('is_favorite', 1) if action == 'favorite' else ('needs_review', int(action == 'review'))
        db.executemany(f'UPDATE components SET {column} = ? WHERE id = ?', [(value, part['id']) for part in components])
        db.commit()
        texts = {'favorite': 'marked as favorites', 'review': 'marked to review', 'reviewed': 'marked as reviewed'}
        return {'message': f'{count} {"was" if len(components) == 1 else "were"} {texts[action]}.'}
    if action in ('refill', 'library'):
        if action == 'refill':
            for component in components:
                add_component(component)
        else:
            db.executemany(
                'INSERT OR IGNORE INTO library_items (component_id) VALUES (?)',
                [(component['id'],) for component in components],
            )
        message = f'{count} added to the {"refill list" if action == "refill" else "KiCad library"}.'
    else:
        errors = []
        if action == 'location':
            value = text_field(form, 'value') or None
            name = 'storage location'
        elif action == 'category':
            value = normalize_category(text_field(form, 'value')) or None
            name = 'category'
        elif action == 'minimum_quantity':
            value = read_minimum({'minimum_quantity': text_field(form, 'value')}, errors)
            name = 'minimum stock'
        else:
            errors.append('Choose what to change.')
        if errors:
            raise ApiError(*errors)
        # The column names come from the list above, never from the request.
        db.executemany(
            f'UPDATE components SET {action} = ? WHERE id = ?', [(value, component['id']) for component in components]
        )
        message = f'The {name} of {count} was {"removed" if value is None else "changed"}.'
    db.commit()
    return {'message': message}


@bp.get('/deleted')
def list_deleted():
    rows = get_db().execute('SELECT id, component_id, description, deleted_at FROM deleted_parts ORDER BY id DESC')
    return {'parts': [dict(row) for row in rows], 'max_deleted': MAX_DELETED_PARTS}


@bp.post('/deleted/restore')
def restore_components():
    db = get_db()
    restored, taken, gone = [], [], 0
    db.execute('BEGIN IMMEDIATE')
    for deleted_id in text_list(body(), 'ids'):
        row = db.execute('SELECT component_id, data FROM deleted_parts WHERE id = ?', (deleted_id,)).fetchone()
        if row is None:
            gone += 1
        elif part_exists(row['component_id']):
            taken.append(row['component_id'])
        else:
            restore_rows(db, json.loads(row['data']))
            db.execute('DELETE FROM deleted_parts WHERE id = ?', (deleted_id,))
            restored.append(row['component_id'])
    db.commit()
    problems = []
    if taken:
        problems.append(f'{", ".join(taken)} was not restored, because a part with that ID exists again.')
    if gone or not (restored or taken):
        problems.append(f'{count_parts(gone) if gone > 1 else "That part"} can no longer be restored.')
    if not restored:
        raise ApiError(*problems, status=409)
    name = restored[0] if len(restored) == 1 else count_parts(len(restored))
    message = f'{name} {"was" if len(restored) == 1 else "were"} restored.'
    return {'message': ' '.join([message, *problems]), 'restored': restored, 'is_problem': bool(problems)}
