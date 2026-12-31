"""The suppliers the app can use, behind one interface, so that the pages do not depend on which one it is."""

from . import digikey, lcsc, mouser
from .catalog import search_digikey, search_mouser
from .connection import connect_digikey, connect_digikey_account
from .database import get_setting
from .web import SupplierError

NEEDS_ORDER_KEY = 'Add the Mouser key for carts and orders in Settings first.'
NO_LCSC_ORDERS = 'The app cannot open LCSC orders. Scan the bags, or choose the file of the order.'


class DigiKey:
    key = 'digikey'
    name = 'DigiKey'
    # Whether it can be searched, and has prices and datasheets.
    is_shop = True
    can_sort = True

    def __init__(self):
        self.connection = connect_digikey()
        self.site = self.connection[2]

    @staticmethod
    def is_ready():
        return bool(get_setting('digikey_client_id'))

    can_read_orders = is_ready

    @staticmethod
    def can_create():
        """Tell whether it can turn the refill list into a list in the user's account."""
        return bool(get_setting('digikey_client_id') and get_setting('digikey_refresh_token'))

    def finder(self, wanted):
        """Return a function that takes the part numbers of one part, best first, and returns the product or None."""
        return lambda numbers: digikey.find_first_product(numbers, *self.connection)

    def find_order_lines(self, order_number):
        """Orders belong to the user's account, so its sign-in is used if there is one, and the app's key otherwise."""
        account_id = get_setting('digikey_account_id')
        if get_setting('digikey_refresh_token'):
            try:
                account = connect_digikey_account()
            except SupplierError as error:
                # Only an ended sign-in is worth trying without. Anything else would happen with the app's key too.
                if str(error) != digikey.SIGN_IN_ENDED:
                    raise
            else:
                return digikey.find_order_lines(order_number, *account, account_id=account_id, signed_in=True)
            # The app's key may still be allowed to read the order, but if not, the user must know why.
            try:
                lines = digikey.find_order_lines(order_number, *self.connection, account_id=account_id)
            except SupplierError as error:
                raise SupplierError(f'{error} {digikey.SIGN_IN_ENDED}') from None
            if not lines:
                raise SupplierError(f'DigiKey found no order {order_number}. {digikey.SIGN_IN_ENDED}')
            return lines
        return digikey.find_order_lines(order_number, *self.connection, account_id=account_id)

    @staticmethod
    def order_not_found(order_number):
        signed_in = bool(get_setting('digikey_refresh_token'))
        return (
            f'DigiKey found no order {order_number}. Enter the order number or one of its sales order numbers, as '
            "shown in your order history on DigiKey's website."
            + (
                ''
                if signed_in
                else ' Orders belong to your DigiKey account, so sign in to it in Settings, under DigiKey account.'
            )
        )

    def search(self, form, category, sort):
        return search_digikey(form, category, sort, self.connection)

    def currency(self, products):
        return digikey.SITES[self.site][1]


class Mouser:
    key = 'mouser'
    name = 'Mouser'
    is_shop = True
    can_sort = False
    # Mouser's prices follow the account, not a setting.
    site = ''

    def __init__(self):
        self.search_key = get_setting('mouser_search_key')
        self.order_key = get_setting('mouser_order_key')
        if not self.search_key and not self.order_key:
            raise SupplierError('Connect to Mouser in Settings first.')

    @staticmethod
    def is_ready():
        return bool(get_setting('mouser_search_key'))

    @staticmethod
    def can_read_orders():
        return bool(get_setting('mouser_order_key'))

    can_create = can_read_orders

    def finder(self, wanted):
        """Like DigiKey's, but this looks up everything in `wanted` at once to save requests."""
        found = mouser.find_products(wanted, self.search_key)

        def find(numbers):
            product = found[numbers]
            if isinstance(product, SupplierError):
                raise product
            return product

        return find

    def order_not_found(self, order_number):
        return (
            f'Mouser found no parts for order {order_number}. It must belong to the Mouser account whose key you '
            'connected.'
        )

    def find_order_lines(self, order_number):
        if not self.order_key:
            raise SupplierError(NEEDS_ORDER_KEY)
        return mouser.find_order_lines(order_number, self.order_key)

    def search(self, form, category, sort):
        return search_mouser(form, sort, self.search_key)

    def currency(self, products):
        return next((product['currency'] for product in products if product and product['currency']), '')


class Lcsc:
    """Only what works without LCSC's API: part details, and importing bags and order files."""

    key = 'lcsc'
    name = 'LCSC'
    is_shop = False
    can_sort = False
    site = ''

    @staticmethod
    def is_ready():
        return True

    @staticmethod
    def can_read_orders():
        return False

    can_create = can_read_orders

    def finder(self, wanted):
        return lcsc.Finder()


SUPPLIERS = {supplier.key: supplier for supplier in (DigiKey, Mouser, Lcsc)}
SHOPS = {key: supplier for key, supplier in SUPPLIERS.items() if supplier.is_shop}


def is_enabled(key):
    # DigiKey was there first, so it is on until the user turns it off.
    return (get_setting(f'use_{key}') or ('yes' if key == 'digikey' else 'no')) == 'yes'


def enabled_suppliers():
    return [supplier for supplier in SUPPLIERS.values() if is_enabled(supplier.key)]


def ready_suppliers():
    """Return the shops that are turned on and connected. The user chooses if there are several."""
    return [supplier for supplier in enabled_suppliers() if supplier.is_shop and supplier.is_ready()]


def names(suppliers):
    return ' or '.join(supplier.name for supplier in suppliers)


def connect(key='', for_orders=False):
    """Return a connection to the chosen supplier, or to the first one that can be used if none was chosen."""
    return choose_supplier(key, for_orders)()


def choose_supplier(key='', for_orders=False):
    """Like connect, but without contacting the supplier."""
    # Without a choice only a shop will do, because LCSC cannot do everything.
    enabled = [supplier for supplier in enabled_suppliers() if supplier.is_shop or supplier.key == key]
    if not enabled and key not in SUPPLIERS:
        raise SupplierError('Turn on DigiKey or Mouser in Settings first.')
    usable = [supplier for supplier in enabled if (supplier.can_read_orders() if for_orders else supplier.is_ready())]
    if key:
        if key not in SUPPLIERS or not is_enabled(key):
            raise SupplierError('That supplier is turned off in Settings.')
        if SUPPLIERS[key] not in usable:
            if key == 'mouser' and for_orders:
                raise SupplierError(NEEDS_ORDER_KEY)
            if key == 'lcsc':
                raise SupplierError(NO_LCSC_ORDERS)
            raise SupplierError(f'Connect to {SUPPLIERS[key].name} in Settings first.')
        return SUPPLIERS[key]
    if not usable:
        raise SupplierError(f'Connect to {names(enabled)} in Settings first.')
    return usable[0]


def search_url(key, part_number):
    return {'digikey': digikey, 'mouser': mouser, 'lcsc': lcsc}[key].search_url(part_number)
