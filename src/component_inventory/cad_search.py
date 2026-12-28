"""Looking for a part's KiCad files on the websites that let programs fetch them."""

from concurrent.futures import ThreadPoolExecutor

from flask import current_app

from . import easyeda, partreel
from .parts import part_numbers
from .web import SupplierError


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
