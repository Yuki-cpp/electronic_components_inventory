"""The power budget of a project: the load on each supply rail, and how long a battery lasts.

A rail is a dictionary with the columns of project_rails, and a load one with those of project_loads and its pieces.
A source, such as a battery, is fed by nothing. Regulators make the other rails from it, or from each other.
"""

from decimal import Decimal

from .database import get_db

# What is entered for a part.
LOAD_COLUMNS = ('rail_id', 'current_a', 'sleep_current_a', 'active_percent')
HUNDRED = Decimal(100)
ZERO = Decimal(0)
# From this share of a rail's limit, it is shown as nearly full.
NEARLY_FULL = Decimal(80)


def list_rails(project_id):
    rows = get_db().execute('SELECT * FROM project_rails WHERE project_id = ? ORDER BY id', (project_id,))
    return [dict(row) for row in rows]


def list_loads(project_id):
    """Return every part of a project with what it draws, or None for what was not entered."""
    rows = get_db().execute(
        """SELECT project_parts.id AS line_id, project_parts.quantity AS pieces, rail_id, project_loads.current_a,
            sleep_current_a, active_percent, project_parts.component_id, module_id, project_parts.note, component_type,
            COALESCE(components.id, projects.name, project_parts.part_number) AS part_number,
            COALESCE(components.description, projects.description, project_parts.description) AS description
        FROM project_parts LEFT JOIN project_loads ON line_id = project_parts.id
        LEFT JOIN components ON components.id = component_id LEFT JOIN projects ON projects.id = module_id
        WHERE project_id = ? ORDER BY project_parts.id""",
        (project_id,),
    )
    return [dict(row) for row in rows]


def get_load(line_id):
    row = get_db().execute('SELECT * FROM project_loads WHERE line_id = ?', (line_id,)).fetchone()
    return {key: row[key] for key in LOAD_COLUMNS} if row else None


def known_currents(project_id):
    """Return what parts draw in the other projects, by component ID. The last one entered counts."""
    rows = get_db().execute(
        """SELECT component_id, current_a, sleep_current_a, active_percent, projects.name AS project
        FROM project_loads JOIN project_parts ON project_parts.id = line_id JOIN projects ON projects.id = project_id
        WHERE component_id IS NOT NULL AND current_a IS NOT NULL AND project_id != ? AND deleted_at IS NULL
        ORDER BY projects.changed_at, line_id""",
        (project_id,),
    )
    return {row['component_id']: {key: row[key] for key in (*LOAD_COLUMNS[1:], 'project')} for row in rows}


def number(value, default=ZERO):
    return default if value in (None, '') else Decimal(value)


def load_currents(load):
    """Return what all pieces of a part draw: while active, and on average."""
    active = number(load['current_a']) * load['pieces']
    asleep = number(load['sleep_current_a']) * load['pieces']
    share = number(load['active_percent'], HUNDRED) / HUNDRED
    return active, active * share + asleep * (1 - share)


def feeding_order(rails):
    """Return the rails so that each comes after all that it feeds. Rails that feed each other are an error."""
    feeds = {rail['id']: rail['fed_by'] for rail in rails}
    depths = {}
    for rail_id in feeds:
        depth, above = 0, feeds[rail_id]
        while above is not None:
            depth += 1
            if depth > len(feeds):
                raise ValueError('The rails feed each other in a circle.')
            above = feeds[above]
        depths[rail_id] = depth
    return sorted(rails, key=lambda rail: -depths[rail['id']])


def input_current(rail, voltage_in, current):
    """Return what a regulator takes from the rail that feeds it, to give this current."""
    own = number(rail['own_current_a'])
    if rail['kind'] == 'switching':
        efficiency = number(rail['efficiency_percent'], HUNDRED) / HUNDRED
        return number(rail['voltage_v']) * current / (voltage_in * efficiency) + own
    # The others pass the current on, and turn the voltage that a linear regulator takes off into heat.
    return current + own


def output_current(rail, voltage_in, current):
    """Return what a regulator can give at most while it takes this current. It is the reverse of input_current."""
    left = max(current - number(rail['own_current_a']), ZERO)
    if rail['kind'] == 'switching':
        efficiency = number(rail['efficiency_percent'], HUNDRED) / HUNDRED
        return left * voltage_in * efficiency / number(rail['voltage_v'])
    return left


def rail_limits(order, active, taken):
    """Return the most that each rail can give, and whether its own rating or the rail that feeds it sets that.

    A rail can only give what is left of the one that feeds it, after everything else there has its current.
    """
    limits = {}
    by_id = {rail['id']: rail for rail in order}
    for rail in reversed(order):
        limit = number(rail['max_current_a'], None)
        limited_by = None if limit is None else 'rating'
        above = rail['fed_by']
        if above is not None and limits[above][0] is not None:
            left = limits[above][0] - (active[above] - taken[rail['id']])
            passed_on = output_current(rail, number(by_id[above]['voltage_v']), left)
            if limit is None or passed_on < limit:
                limit, limited_by = passed_on, 'feed'
        limits[rail['id']] = limit, limited_by
    return limits


def share_used(current, limit):
    """Return how many percent of a limit are used, or None where that has no answer."""
    if limit is None or (not limit and current):
        return None
    # Without the last digits, so that dividing back and forth never makes a full rail an overloaded one.
    return round(current / limit * HUNDRED, 6) if limit else HUNDRED


def rail_state(percent, limit):
    if limit is None:
        return 'no-limit'
    if percent is None:
        return 'over'
    return 'over' if percent > HUNDRED else 'nearly-full' if percent >= NEARLY_FULL else 'ok'


def power_budget(rails, loads):
    """Return the figures of each rail by its ID, and the hours until the first battery is empty.

    The limits are checked with everything active at once, the battery life with the average.
    """
    active = {rail['id']: ZERO for rail in rails}
    average = dict(active)
    by_id = {rail['id']: rail for rail in rails}
    for load in loads:
        if load['rail_id'] in active:
            most, usual = load_currents(load)
            active[load['rail_id']] += most
            average[load['rail_id']] += usual
    order = feeding_order(rails)
    taken, heat = {}, {}
    for rail in order:
        key = rail['id']
        voltage = number(rail['voltage_v'])
        if rail['fed_by'] is not None:
            voltage_in = number(by_id[rail['fed_by']]['voltage_v'])
            taken[key] = input_current(rail, voltage_in, active[key])
            heat[key] = taken[key] * voltage_in - active[key] * voltage
            active[rail['fed_by']] += taken[key]
            average[rail['fed_by']] += input_current(rail, voltage_in, average[key])
    limits, figures = rail_limits(order, active, taken), {}
    for rail in order:
        key = rail['id']
        limit, limited_by = limits[key]
        percent = share_used(active[key], limit)
        figures[key] = {
            'current_a': active[key],
            'average_a': average[key],
            'power_w': active[key] * number(rail['voltage_v']),
            'limit_a': limit,
            'limited_by': limited_by,
            'percent': percent,
            'heat_w': heat.get(key),
            # What it takes from the rail that feeds it.
            'taken_a': taken.get(key),
            'state': rail_state(percent, limit),
            'battery_hours': battery_life(rail, average[key]),
        }
    return figures, min(filter(None, (row['battery_hours'] for row in figures.values())), default=None)


def battery_life(source, average):
    """Return the hours that the battery lasts, or None without a battery or a load."""
    capacity = number(source['battery_mah'])
    if not capacity or not average:
        return None
    usable = number(source['usable_percent'], HUNDRED) / HUNDRED
    return capacity / 1000 * usable / average
