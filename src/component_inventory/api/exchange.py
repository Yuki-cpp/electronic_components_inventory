"""Saving parts to a file, and adding the parts of such a file to the inventory."""

import json
from datetime import date

from flask import Blueprint, Response, request

from .. import backups
from ..categories import split_category
from ..exchange import ExchangeError, apply, export_parts, review
from ..part_list import in_group
from ..parts import find_components
from .common import ApiError, body, count_parts, is_yes, text_list

bp = Blueprint('exchange', __name__, url_prefix='/api/exchange')

# Datasheets and 3D models can make a file large.
MAX_FILE = 512 * 1024 * 1024
# The choices for as many parts as a file can have. Without this, about 8,000 parts would be too many.
MAX_CHOICES = 32 * 1024 * 1024
BEFORE_IMPORT = backups.BEFORE_IMPORT


@bp.errorhandler(ExchangeError)
def explain(error):
    return ApiError(str(error)).reply()


@bp.post('/export')
def export():
    """Return the file of the parts with these IDs, or those that the filters find, or all."""
    form = body()
    if isinstance(form.get('ids'), list):
        ids = text_list(form, 'ids')
        if not ids:
            raise ApiError('Choose the parts to save.')
    elif isinstance(form.get('filters'), dict):
        filters = {key: str(value) for key, value in form['filters'].items() if isinstance(value, (str, int))}
        found, errors = find_components(filters)
        if errors:
            raise ApiError(*errors)
        group = split_category(filters.get('group', ''))
        ids = [component['id'] for component in found if in_group(component, group)]
    else:
        ids = None
    data = export_parts(ids, with_files=is_yes(form.get('files')), with_history=is_yes(form.get('history')))
    name = f'parts-{date.today():%Y-%m-%d}.json'
    return Response(
        json.dumps(data, ensure_ascii=False, separators=(',', ':')),
        mimetype='application/json',
        headers={'Content-Disposition': f'attachment; filename="{name}"', 'X-Parts': str(len(data['parts']))},
    )


def read_upload():
    request.max_content_length = MAX_FILE
    request.max_form_memory_size = MAX_CHOICES
    upload = request.files.get('file')
    if upload is None:
        raise ApiError('Choose a file of parts.')
    return upload.read()


@bp.post('/review')
def review_file():
    """Tell what adding the parts of a file would do, without changing anything."""
    return review(read_upload())


@bp.post('/import')
def import_file():
    content = read_upload()
    try:
        choices = json.loads(request.form.get('choices') or '{}')
    except ValueError:
        raise ApiError('Choose what happens to each part.') from None
    note = (request.files['file'].filename or '')[:100]
    # A copy first, so that the inventory can go back to how it was. Only once the file is known to be good, so that
    # failed tries do not push the older copies out.
    result = apply(content, choices, f'From {note}' if note else '', before=lambda: backups.keep_copy(BEFORE_IMPORT))
    parts = [
        f'{count_parts(result["added"])} added' if result['added'] else '',
        f'{count_parts(result["copied"])} added under a new ID' if result['copied'] else '',
        f'{count_parts(result["changed"])} updated' if result['changed'] else '',
        f'{count_parts(result["skipped"])} skipped' if result['skipped'] else '',
    ]
    text = ', '.join(part for part in parts if part) or 'Nothing changed'
    return {**result, 'message': f'{text[0].upper()}{text[1:]}.'}
