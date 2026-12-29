"""Serving the interface: the files that the build in the web folder made.

They hold no data, so they need no sign-in. All data comes from the API.
"""

from pathlib import Path

from flask import Blueprint, Response, abort, send_from_directory

FOLDER = Path(__file__).parent / 'static'
MISSING = """<!doctype html><title>Component Inventory</title>
<h1>The interface has not been built</h1>
<p>Run <code>npm ci</code> and <code>npm run build</code> in the <code>web</code> folder, then reload this page.</p>"""

# For scripts that run as workers. Pages have their own policy, and other scripts follow that of their page.
# The worker that reads 3D models needs to create code. In return it cannot contact anything, not even the app.
WORKER_POLICY = "default-src 'none'; script-src 'self' 'unsafe-eval'"

bp = Blueprint('frontend', __name__)


@bp.get('/', defaults={'path': ''})
@bp.get('/<path:path>')
def show(path):
    # Agents look under .well-known for a way to sign in, and must not take the interface for an answer.
    if path.startswith(('api/', '.well-known/')):
        abort(404)
    if path and (FOLDER / path).is_file():
        response = send_from_directory(FOLDER, path)
        if path.startswith('assets/'):
            # Their names change with their content.
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        if path.endswith('.js'):
            response.headers['Content-Security-Policy'] = WORKER_POLICY
        return response
    if path.startswith('assets/'):
        abort(404)
    if not (FOLDER / 'index.html').is_file():
        return Response(MISSING, status=503, mimetype='text/html')
    # Every other address belongs to a page of the interface, which finds out itself which one.
    response = send_from_directory(FOLDER, 'index.html')
    response.headers['Cache-Control'] = 'no-cache'
    return response
