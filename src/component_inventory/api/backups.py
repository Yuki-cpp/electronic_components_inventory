"""Saving the whole inventory as one file, and going back to such a file.

A backup holds the suppliers' keys, so other devices cannot reach this, unless the app runs as a server.
"""

import shutil
from datetime import date
from pathlib import Path

from flask import Blueprint, request, send_file

from .. import backups
from ..server import MAX_REQUEST
from .common import ApiError, body, count_parts, refuse_other_devices, text_field

bp = Blueprint('backups', __name__, url_prefix='/api/settings/backups')
bp.before_request(refuse_other_devices)

MAX_BACKUP = MAX_REQUEST


@bp.errorhandler(backups.BackupError)
def explain(error):
    return ApiError(str(error)).reply()


@bp.get('')
def show_backups():
    return {'backups': backups.list_backups(), 'max_kept': backups.MAX_KEPT}


@bp.post('/save')
def save_backup():
    with backups.explained('The backup could not be saved'):
        folder = backups.work_folder()
    try:
        path = Path(folder.name) / 'backup.sqlite3'
        backups.write_backup(path)
        response = send_file(
            path,
            mimetype='application/vnd.sqlite3',
            as_attachment=True,
            download_name=f'component-inventory-{date.today()}.sqlite3',
        )
    except BaseException:
        folder.cleanup()
        raise
    # The file is needed until the browser has all of it. A response that is passed straight through never says when.
    response.direct_passthrough = False
    response.call_on_close(folder.cleanup)
    return response


@bp.post('/restore')
def restore_kept():
    """Go back to a backup that the app made itself."""
    path = backups.find_backup(text_field(body(), 'name'))
    with backups.explained('The backup could not be read'), backups.work_folder() as folder:
        # Restoring changes the file, and the backup must stay as it is.
        copy = shutil.copyfile(path, Path(folder) / 'restore.sqlite3')
        return describe(backups.restore(copy))


@bp.post('/upload')
def restore_upload():
    """Restore the file that is the whole request. It can be too large to keep in memory."""
    request.max_content_length = MAX_BACKUP
    with backups.explained('The backup could not be read'), backups.work_folder() as folder:
        path = Path(folder) / 'restore.sqlite3'
        try:
            with path.open('wb') as file:
                shutil.copyfileobj(request.stream, file, 1024 * 1024)
        except OSError:
            # The browser only shows the reason after it has sent everything.
            while request.stream.read(1024 * 1024):
                pass
            raise
        return describe(backups.restore(path))


def describe(count):
    return {'message': f'The backup with {count_parts(count)} was restored.'}
