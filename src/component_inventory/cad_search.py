"""Looking for a part's KiCad files on the websites that let programs fetch them."""

from concurrent.futures import ThreadPoolExecutor

from flask import current_app

from . import cad_sources, easyeda, partreel
from .background import Job, NoAnswer
from .database import get_db, use_symbol_datasheet
from .parts import get_component, part_numbers
from .web import SupplierError

GONE = 'The part no longer exists.'


def find_cad_files(component):
    """Ask every website at the same time. Return [(website, sources, problem)].

    Only files for exactly the part's number count, because another package means another footprint.
    """
    lcsc_number, part_number, component_id = part_numbers(component, 'lcsc')
    part_number = part_number or component_id.strip()
    manufacturer = next(
        (field['value'].strip() for field in component['custom_fields'] if field['name'].casefold() == 'manufacturer'),
        '',
    )
    known = current_app.extensions['partreel_list']
    searches = {
        partreel.NAME: lambda: partreel.find_files(part_number, known),
        easyeda.NAME: lambda: easyeda.find_files(part_number, (lcsc_number or '').upper(), manufacturer),
    }

    def search(name):
        try:
            return name, searches[name](), ''
        except SupplierError as error:
            return name, [], str(error)
        except Exception:
            # What one website sends must not keep the user from the files of another.
            logger.exception('Looking for KiCad files at %s failed', name)
            return name, [], f'{name} sent something the app does not understand.'

    logger = current_app.logger
    with ThreadPoolExecutor(len(searches)) as pool:
        return list(pool.map(search, searches))


def fetch_cad_files(component):
    """Add what the websites have as sources of the part. Return what each website had."""
    component_id = component['id']
    results = find_cad_files(component)
    db = get_db()
    # The search takes a while, and the part may be gone by now.
    if not db.execute('SELECT 1 FROM components WHERE id = ?', (component_id,)).fetchone():
        raise SupplierError(GONE)
    sites = []
    for name, found, problem in results:
        added = [source['source'] for source in found if cad_sources.save_fetched(component_id, source)]
        for source in found:
            if 'symbol' in source['files']:
                use_symbol_datasheet(db, component_id, source['files']['symbol'][1])
        sites.append(
            {'name': name, 'found': [source['source'] for source in found], 'added': added, 'problem': problem}
        )
    cad_sources.use_any_source(component_id)
    db.commit()
    return sites


def parts_without_footprint():
    """Return the IDs of the parts for which no source has a footprint."""
    rows = get_db().execute(
        "SELECT id FROM components WHERE id NOT IN (SELECT component_id FROM component_cad WHERE kind = 'footprint')"
        ' ORDER BY id'
    )
    return [row['id'] for row in rows]


def start_fetching(component_ids):
    """Fetch KiCad files in the background. Return for how many parts."""
    return current_app.extensions['cad_job'].start(component_ids)


def start_fetching_missing(component_ids):
    """Fetch KiCad files in the background for those of the parts that lack a footprint."""
    missing = set(parts_without_footprint())
    return start_fetching([component_id for component_id in component_ids if component_id in missing])


def new_cad_job():
    return Job(fetch_for_part, 'The KiCad files could not be saved.')


def fetch_for_part(component_id, _option):
    component = get_component(component_id)
    if component is None:
        raise SupplierError(GONE)
    sites = fetch_cad_files(component)
    if any(site['found'] for site in sites):
        return
    problems = [f'{site["name"]}: {site["problem"]}' for site in sites if site['problem']]
    if problems:
        raise (NoAnswer if len(problems) == len(sites) else SupplierError)(' '.join(problems))
    raise SupplierError('No website has files for exactly this part number.')
