"""Common regulators that the supply designer suggests when none of the user's own can do a job.

The figures are from the datasheets, with the highest dropout they allow. The datasheets show the efficiency only as
curves, so it is a cautious guess here, and the designer says so.
"""

from typing import NamedTuple

BUCK, BOOST, BUCK_BOOST = 'buck', 'boost', 'buck-boost'


class Known(NamedTuple):
    part_number: str
    description: str
    # linear, or one of the kinds of switching regulators.
    topology: str
    # The voltages it can be set to, the same twice if it is fixed.
    output_min_v: float
    output_max_v: float
    input_min_v: float
    input_max_v: float
    max_a: float
    own_a: float
    # How far the input must be above the output, for a linear one or a buck converter.
    headroom_v: float = 0
    efficiency: float = 100
    # A boost converter is limited by the current in its switch, not by what it gives.
    max_switch_a: float = 0


def fixed(names, topology, words, volts, *figures, **more):
    """Return one regulator for each voltage that a family is sold in."""
    return [
        Known(name, f'{words}, {voltage:g} V', topology, voltage, voltage, *figures, **more)
        for name, voltage in zip(names, volts, strict=True)
    ]


LOW_VOLTS, HIGH_VOLTS = (1.2, 1.8), (2.5, 3.0, 3.3, 5.0)
KNOWN = [
    # Diodes Incorporated AP2112. https://www.diodes.com/part/view/AP2112
    *fixed(
        [f'AP2112K-{volts}TRG1' for volts in ('1.2', '1.8', '2.5', '3.3')],
        'linear',
        'Linear regulator (LDO), 600 mA, SOT-25',
        (1.2, 1.8, 2.5, 3.3),
        *(2.5, 6, 0.6, 55e-6),
        headroom_v=0.4,
    ),
    # Microchip MCP1700, which gives less current below 2.5 V. https://www.microchip.com/en-us/product/mcp1700
    *(
        row
        for volts, most in ((LOW_VOLTS, 0.2), (HIGH_VOLTS, 0.25))
        for row in fixed(
            [f'MCP1700T-{round(value * 10):02}02E/TT' for value in volts],
            'linear',
            'Linear regulator (LDO) that uses very little itself, SOT-23',
            volts,
            *(2.3, 6, most, 1.6e-6),
            headroom_v=0.35,
        )
    ),
    # Microchip MCP1702. https://www.microchip.com/en-us/product/mcp1702
    *(
        row
        for volts, most, headroom in ((LOW_VOLTS, 0.2, 1.1), ((2.5,), 0.25, 1.1), ((3.0,), 0.25, 0.975))
        + (((3.3,), 0.25, 0.725), ((5.0,), 0.25, 0.65))
        for row in fixed(
            [f'MCP1702T-{round(value * 10):02}02E/CB' for value in volts],
            'linear',
            'Linear regulator (LDO) that uses very little itself, SOT-23A',
            volts,
            *(2.7, 13.2, most, 2e-6),
            headroom_v=headroom,
        )
    ),
    # Advanced Monolithic Systems AMS1117. It breaks above 15 V, and its datasheet tests it up to 12 V.
    *fixed(
        [f'AMS1117-{volts}' for volts in ('1.8', '2.5', '3.3', '5.0')],
        'linear',
        'Linear regulator, 800 mA, SOT-223',
        (1.8, 2.5, 3.3, 5.0),
        *(2.8, 12, 0.8, 5e-3),
        headroom_v=1.3,
    ),
    # Diodes Incorporated AP6320x. https://www.diodes.com/part/view/AP63203
    *fixed(
        ['AP63203WU-7', 'AP63205WU-7'],
        BUCK,
        'Buck converter, 2 A, TSOT-26',
        (3.3, 5.0),
        *(3.8, 32, 2, 22e-6),
        headroom_v=0.5,
        efficiency=88,
    ),
    Known(
        'AP63200WU-7',
        'Adjustable buck converter, 2 A, TSOT-26',
        *(BUCK, 0.8, 24, 3.8, 32, 2, 22e-6),
        headroom_v=0.5,
        efficiency=88,
    ),
    # Texas Instruments. https://www.ti.com/product/TPS54331 and so on
    Known(
        'TPS54331DR',
        'Adjustable buck converter, 3 A, SOIC-8',
        *(BUCK, 0.8, 25, 3.5, 28, 3, 110e-6),
        headroom_v=0.5,
        efficiency=88,
    ),
    Known(
        'TPS62840DLCR',
        'Buck converter that uses almost nothing itself, 750 mA, 1.8 to 3.3 V',
        *(BUCK, 1.8, 3.3, 1.8, 6.5, 0.75, 60e-9),
        headroom_v=0.2,
        efficiency=88,
    ),
    Known(
        'TPS63021DSJR',
        'Buck-boost converter, 2 A, 3.3 V',
        *(BUCK_BOOST, 3.3, 3.3, 2.5, 5.5, 2, 30e-6),
        efficiency=88,
    ),
    Known(
        'TPS63020DSJR',
        'Adjustable buck-boost converter, 2 A',
        *(BUCK_BOOST, 1.2, 5.5, 2.5, 5.5, 2, 30e-6),
        efficiency=88,
    ),
    Known(
        'TPS61023DRLR',
        'Adjustable boost converter up to 5.5 V',
        *(BOOST, 2.2, 5.5, 1.8, 5.5, 3, 20e-6),
        efficiency=88,
        max_switch_a=3.7,
    ),
    Known(
        'TPS61085DGKR',
        'Adjustable boost converter up to 18.5 V',
        *(BOOST, 2.8, 18.5, 2.3, 6, 2, 70e-6),
        efficiency=85,
        max_switch_a=2.0,
    ),
]
