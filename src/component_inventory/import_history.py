"""Which orders were imported, so that none is imported twice.

Each line belongs to the change of the stock that it made. Undoing that change, or deleting the part, makes it count as
not imported. Bringing the part back brings it back too.
"""

from .database import get_db
from .suppliers import SUPPLIERS

# The page shows this many orders. Older ones are kept.
SHOWN = 100


def look_up_imported(line):
    """Compare an order line with what was imported from its orders before.

    Return how many pieces are left to import, how many were imported, and when the last of them were. Lines from orders
    without a number, and those the app imported before it kept a history, are not known.
    """
    left, imported, times = 0, 0, []
    for part in split_by_order(line):
        rows = find_rows(line, part) if part['order_number'] else []
        count = sum(row['quantity'] for row in rows)
        left += count_left(part, count)
        imported += count
        times += [row['changed_at'] for row in rows]
    return {'left': left, 'quantity': imported, 'imported_at': max(times, default='')}


def split_by_order(line):
    """Return what each order has of this line, which can be made of several orders."""
    parts = {}
    for order in line['orders']:
        part = parts.setdefault(order['order_number'], {**order, 'quantity': 0})
        part['quantity'] += order['quantity']
    return parts.values()


def count_left(part, imported):
    # A bag says nothing about how many the order has in all, so the app takes it for one that was imported.
    return 0 if part['is_bag'] and imported else max(0, part['quantity'] - imported)


def find_rows(line, part):
    numbers = [number for number in (part['order_number'], part['other_number']) if number]
    marks = ', '.join('?' for _ in numbers)
    return (
        get_db()
        .execute(
            f"""SELECT imported_lines.quantity, changed_at FROM imported_lines
            JOIN stock_changes ON stock_changes.id = change_id
            WHERE NOT is_undone AND imported_lines.supplier = ?
            AND (order_number IN ({marks}) OR other_number IN ({marks}))
            AND (part_number = ? OR (supplier_part_number != '' AND supplier_part_number = ?))""",
            (line['supplier'], *numbers, *numbers, line['manufacturer_part_number'], line['supplier_part_number']),
        )
        .fetchall()
    )


def record_import(db, line, component_id, change_id):
    """Remember that a line was imported. Its quantity is that of the order, whatever the user added to the stock."""
    for part in split_by_order(line):
        if not part['order_number']:
            continue
        left = count_left(part, sum(row['quantity'] for row in find_rows(line, part)))
        db.execute(
            """INSERT INTO imported_lines (component_id, change_id, supplier, order_number, other_number, part_number,
            supplier_part_number, quantity) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                component_id,
                change_id,
                line['supplier'],
                part['order_number'],
                part['other_number'],
                line['manufacturer_part_number'],
                line['supplier_part_number'],
                left or part['quantity'],
            ),
        )


def list_orders():
    """Return the imported orders with their parts, the latest first."""
    orders = {}
    rows = get_db().execute(
        """SELECT imported_lines.supplier, order_number, imported_lines.component_id, imported_lines.quantity,
        changed_at FROM imported_lines JOIN stock_changes ON stock_changes.id = change_id
        WHERE NOT is_undone ORDER BY imported_lines.id DESC"""
    )
    for row in rows:
        key = (row['supplier'], row['order_number'])
        if key not in orders:
            if len(orders) == SHOWN:
                continue
            supplier = SUPPLIERS[row['supplier']]
            orders[key] = {
                'supplier_name': supplier.name,
                'order_number': row['order_number'],
                'imported_at': row['changed_at'],
                'parts': {},
            }
        parts = orders[key]['parts']
        parts[row['component_id']] = parts.get(row['component_id'], 0) + row['quantity']
    return [
        {**order, 'parts': [{'id': name, 'quantity': quantity} for name, quantity in reversed(order['parts'].items())]}
        for order in orders.values()
    ]
