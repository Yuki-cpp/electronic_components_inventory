"""What every page needs: counts, suppliers, and the values to choose from."""

from flask import Blueprint, current_app

from .. import __version__, kicad
from ..cad_sources import KNOWN_NAMES
from ..choices import get_suggestions
from ..database import get_db, get_setting
from ..matrix import MATRIX_VIEWS
from ..network import is_server, may_manage
from ..parts import IS_LOW
from ..specs import COMPONENT_TYPES, DIODE_TYPES
from ..suppliers import SUPPLIERS, is_enabled
from ..units import CAPACITANCE_UNITS, INDUCTANCE_UNITS

bp = Blueprint('overview', __name__, url_prefix='/api/overview')

COUNTS = {
    'parts': 'components',
    'low': f'components WHERE {IS_LOW}',
    'refill': 'refill_items',
    'library': 'library_items',
    'projects': 'projects WHERE deleted_at IS NULL',
}


@bp.get('')
def show_overview():
    return {
        'version': __version__,
        'can_manage': may_manage(),
        'is_server': is_server(),
        'suppliers': [describe_supplier(supplier) for supplier in SUPPLIERS.values()],
        'counts': {
            name: get_db().execute(f'SELECT COUNT(*) FROM {rows}').fetchone()[0] for name, rows in COUNTS.items()
        },
        'component_types': COMPONENT_TYPES,
        'diode_types': DIODE_TYPES,
        'units': {'capacitance': list(CAPACITANCE_UNITS), 'inductance': list(INDUCTANCE_UNITS)},
        'matrix_types': list(MATRIX_VIEWS),
        'file_kinds': [{'key': kind, 'label': kicad.KIND_LABELS[kind]} for kind in kicad.KINDS],
        'cad_source_names': KNOWN_NAMES,
        'can_find': bool(get_setting('find_url')),
        'suggestions': get_suggestions(),
        'datasheet_job': current_app.extensions['datasheet_job'].status(),
        'cad_job': current_app.extensions['cad_job'].status(),
    }


def describe_supplier(supplier):
    is_on = is_enabled(supplier.key)
    return {
        'key': supplier.key,
        'name': supplier.name,
        'is_shop': supplier.is_shop,
        'can_sort': supplier.can_sort,
        'is_on': is_on,
        'is_ready': is_on and supplier.is_ready(),
        'can_read_orders': is_on and supplier.can_read_orders(),
        'can_create': is_on and supplier.can_create(),
    }
