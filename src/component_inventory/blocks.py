"""The block diagram of a project: its blocks, such as power and sensors, and which parts are in each."""

from .database import get_db
from .projects import add_line, find_line

# What a block can be, which decides its picture and its color.
KINDS = {
    'power': 'Power',
    'controller': 'Microcontroller',
    'sensor': 'Sensors',
    'radio': 'Radio',
    'display': 'Display',
    'input': 'Buttons and inputs',
    'output': 'Motors and outputs',
    'storage': 'Memory',
    'connector': 'Connectors',
    'other': 'Something else',
}
# What a line between two blocks can be.
LINK_KINDS = {'i2c': 'I²C', 'spi': 'SPI', 'uart': 'UART', 'power': 'Power', 'other': 'Something else'}
MAX_BLOCKS = 100
MAX_LINKS = 300
# The size of the drawing. The page draws a block at its upper left corner.
MAX_X, MAX_Y = 4000, 4000


def list_blocks(project_id):
    """Return the blocks in the order they were made, each with its parts as lines of the project."""
    db = get_db()
    parts = {}
    for row in db.execute(
        """SELECT block_parts.* FROM block_parts JOIN project_blocks ON project_blocks.id = block_id
        WHERE project_id = ? ORDER BY line_id""",
        (project_id,),
    ):
        parts.setdefault(row['block_id'], []).append({'line_id': row['line_id'], 'quantity': row['quantity']})
    return [
        {**{key: row[key] for key in ('id', 'name', 'kind', 'x', 'y')}, 'parts': parts.get(row['id'], [])}
        for row in db.execute('SELECT * FROM project_blocks WHERE project_id = ? ORDER BY id', (project_id,))
    ]


def list_links(project_id):
    """Return the lines that were drawn between blocks and stand for no particular chips."""
    return [
        dict(row)
        for row in get_db().execute(
            """SELECT block_links.* FROM block_links JOIN project_blocks ON project_blocks.id = from_block
            WHERE project_id = ? ORDER BY block_links.id""",
            (project_id,),
        )
    ]


def list_power(project_id):
    """Return which block supplies which, from the rails of the project: once for each rail and pair of blocks.

    A rail that no part makes is a block of its own, as in list_supplies.
    """
    return [
        dict(row)
        for row in get_db().execute(
            """WITH fed (rail_id, line_id) AS (
                SELECT rail_id, line_id FROM project_loads UNION SELECT rail_id, line_id FROM project_inputs
                UNION SELECT fed_by, line_id FROM project_rails
            ), makes (rail_id, block_id) AS (
                SELECT id, block_id FROM project_rails JOIN block_parts USING (line_id)
                UNION SELECT id, -id FROM project_rails WHERE line_id IS NULL
            ), takes (rail_id, block_id) AS (
                SELECT rail_id, block_id FROM fed JOIN block_parts USING (line_id)
                UNION SELECT fed_by, -id FROM project_rails WHERE line_id IS NULL
            )
            SELECT project_rails.id AS rail_id, name, voltage_v, makes.block_id AS from_block,
                takes.block_id AS to_block
            FROM project_rails JOIN makes ON makes.rail_id = project_rails.id
            JOIN takes ON takes.rail_id = project_rails.id
            WHERE project_id = ? AND makes.block_id != takes.block_id
            ORDER BY rail_id, from_block, to_block""",
            (project_id,),
        )
    ]


def list_supplies(project_id):
    """Return the rails that no part of the project makes, such as a USB port that is not in its parts list. The diagram
    draws each as a block. Its ID there is that of the rail below zero, so that it is never the ID of a block. x and y
    are None until the user moves it."""
    return [
        dict(row)
        for row in get_db().execute(
            """SELECT -id AS id, id AS rail_id, name, kind, voltage_v, max_current_a, battery_mah,
                diagram_x AS x, diagram_y AS y
            FROM project_rails WHERE project_id = ? AND line_id IS NULL ORDER BY project_rails.id""",
            (project_id,),
        )
    ]


def find_spot(taken):
    """Return a place in the drawing where no other block is, for one that comes without."""
    spots = ((x, y) for y in range(40, MAX_Y, 240) for x in range(40, 1200, 320))
    return next(
        ((x, y) for x, y in spots if not any(abs(x - a) < 260 and abs(y - b) < 200 for a, b in taken)), (40, 40)
    )


def find_block(project_id, block_id):
    return (
        get_db()
        .execute('SELECT * FROM project_blocks WHERE id = ? AND project_id = ?', (block_id, project_id))
        .fetchone()
    )


def count_placed(db, line_id):
    return db.execute('SELECT COALESCE(SUM(quantity), 0) FROM block_parts WHERE line_id = ?', (line_id,)).fetchone()[0]


def count_free(db, line_id):
    """Return how many pieces of a line are in no block."""
    row = db.execute('SELECT quantity FROM project_parts WHERE id = ?', (line_id,)).fetchone()
    return row['quantity'] - count_placed(db, line_id)


def place(db, block_id, line_id, quantity):
    """Put pieces of a line in a block, besides those that are in it already."""
    db.execute(
        """INSERT INTO block_parts (block_id, line_id, quantity) VALUES (?, ?, ?)
        ON CONFLICT (block_id, line_id) DO UPDATE SET quantity = quantity + excluded.quantity""",
        (block_id, line_id, quantity),
    )


def fill_block(db, project_id, block_id, line):
    """Add a part to a project and put it in a block. Pieces that the project has in no block yet are used first, so
    that a part of the parts list is not counted twice. Takes the line like add_line, and returns its ID too."""
    component, part_number, description, note, quantity, module = line
    known = find_line(
        db, project_id, component['id'] if component else None, part_number, module['id'] if module else None, True
    )
    found = min(count_free(db, known['id']), quantity) if known else 0
    if found < quantity:
        line_id = add_line(db, project_id, component, part_number, description, note, quantity - found, module)
    else:
        line_id = known['id']
    # Less than asked for if the line has reached the highest quantity.
    placed = min(count_free(db, line_id), quantity)
    if placed:
        place(db, block_id, line_id, placed)
    return line_id


def trim_blocks(db, line_id):
    """After the quantity of a line went down, take pieces out of its blocks, from the newest one on."""
    extra = -count_free(db, line_id)
    for row in db.execute(
        'SELECT block_id, quantity FROM block_parts WHERE line_id = ? ORDER BY block_id DESC', (line_id,)
    ).fetchall():
        if extra <= 0:
            return
        taken = min(extra, row['quantity'])
        extra -= taken
        set_quantity(db, row['block_id'], line_id, row['quantity'] - taken)


def set_quantity(db, block_id, line_id, quantity):
    if quantity:
        db.execute(
            'UPDATE block_parts SET quantity = ? WHERE block_id = ? AND line_id = ?', (quantity, block_id, line_id)
        )
    else:
        db.execute('DELETE FROM block_parts WHERE block_id = ? AND line_id = ?', (block_id, line_id))


def list_places(db, line_id):
    """Return where a line is, for Undo after it was removed."""
    rows = db.execute('SELECT block_id, quantity FROM block_parts WHERE line_id = ? ORDER BY block_id', (line_id,))
    return [dict(row) for row in rows]


def put_back(db, project_id, line_id, places):
    """Put a line that Undo brings back into the blocks it was in, as far as those still exist."""
    for row in places if isinstance(places, list) else []:
        if not isinstance(row, dict) or not all(type(row.get(key)) is int for key in ('block_id', 'quantity')):
            continue
        quantity = min(row['quantity'], count_free(db, line_id))
        if quantity > 0 and find_block(project_id, row['block_id']):
            place(db, row['block_id'], line_id, quantity)
