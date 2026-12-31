"""Made-up KiCad files of a chip with legs on all four sides, because files from suppliers must not be passed on."""

FONT = '(effects (font (size 1.27 1.27)))'
SIDES = 4


def chip_symbol(name, names, alternates=None):
    """Return a symbol library with a chip. Its pins, named in order, are on the left and then on the right.

    alternates has what else pins can be, by their names.
    """
    half = (len(names) + 1) // 2
    top = (half - 1) * 1.27
    pins = []
    for index, pin_name in enumerate(names):
        x, angle, row = (-15.24, 0, index) if index < half else (15.24, 180, len(names) - 1 - index)
        others = ''.join(f' (alternate "{other}" bidirectional line)' for other in (alternates or {}).get(pin_name, ()))
        pins.append(
            f'(pin bidirectional line (at {x} {top - row * 2.54:.2f} {angle}) (length 2.54)'
            f' (name "{pin_name}" {FONT}) (number "{index + 1}" {FONT}){others})'
        )
    edge = top + 2.54
    body = (
        f'(rectangle (start -12.7 {edge:.2f}) (end 12.7 {-edge:.2f}) (stroke (width 0.254)) (fill (type background)))'
    )
    return (
        f'(kicad_symbol_lib (version 20241209) (generator "demo") (symbol "{name}"'
        f' (property "Reference" "U" (at -12.7 {edge + 1.27:.2f} 0) {FONT})'
        f' (property "Value" "{name}" (at 5.08 {edge + 1.27:.2f} 0) {FONT})'
        f' (symbol "{name}_0_1" {body}) (symbol "{name}_1_1" {" ".join(pins)})))'
    ).encode()


def leg_places(count, pitch):
    """Yield (number, x, y, angle) of each leg for a unit distance, counterclockwise from the top left. Y grows down."""
    per_side = count // SIDES
    for index in range(count):
        side, place = divmod(index, per_side)
        along = (place - (per_side - 1) / 2) * pitch
        yield index + 1, *((-1, along, 0), (along, 1, 90), (1, -along, 0), (-along, -1, 90))[side]


def chip_footprint(name, count=48, pitch=0.5, body=7.0):
    distance = body / 2 + 0.6625
    items = []
    for number, x, y, angle in leg_places(count, pitch):
        at = (x * distance, y) if angle == 0 else (x, y * distance)
        items.append(
            f'(pad "{number}" smd roundrect (at {at[0]:.4f} {at[1]:.4f} {angle}) (size 1.475 0.3)'
            ' (layers "F.Cu" "F.Mask" "F.Paste") (roundrect_rratio 0.25))'
        )
    for layer, half, width in (('F.Fab', body / 2, 0.1), ('F.CrtYd', body / 2 + 1.65, 0.05)):
        look = f'(stroke (width {width})) (fill none) (layer "{layer}")'
        items.append(f'(fp_rect (start {-half} {-half}) (end {half} {half}) {look})')
    corner, near = body / 2 + 0.11, body / 2 - 0.34
    for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        points = ((x * corner, y * near), (x * corner, y * corner), (x * near, y * corner))
        for start, end in zip(points, points[1:], strict=False):
            ends = f'(start {start[0]} {start[1]}) (end {end[0]} {end[1]})'
            items.append(f'(fp_line {ends} (stroke (width 0.12)) (layer "F.SilkS"))')
    items.append(f'(fp_circle (center {-corner - 0.6} {-near - 0.3}) (end {-corner - 0.45} {-near - 0.3})')
    items[-1] += ' (stroke (width 0.12)) (fill solid) (layer "F.SilkS"))'
    return f'(footprint "{name}" (version 20241229) (layer "F.Cu") {" ".join(items)})'.encode()


def chip_model(count=48, pitch=0.5, body=7.0):
    half = body / 2
    boxes = [((-half, -half, 0.1), (half, half, 1.5), (0.03, 0.03, 0.03))]
    boxes.append(((-half + 0.4, half - 0.9, 1.5), (-half + 0.9, half - 0.4, 1.51), (0.5, 0.5, 0.5)))
    for _number, x, y, angle in leg_places(count, pitch):
        for near, far, low, high in (
            (half, half + 0.4, 0.6, 0.75),
            (half + 0.28, half + 0.4, 0, 0.6),
            (half + 0.28, half + 1, 0, 0.12),
        ):
            if angle == 0:
                corners = sorted((x * near, x * far)), (-y - 0.11, -y + 0.11)
            else:
                corners = (x - 0.11, x + 0.11), sorted((-y * near, -y * far))
            (x1, x2), (y1, y2) = corners
            boxes.append(((x1, y1, low), (x2, y2, high), (0.6, 0.6, 0.62)))
    return step_file(boxes)


def step_file(boxes):
    """Return a STEP file with boxes, each given by two opposite corners and a color."""
    lines = []

    def add(text):
        lines.append(f'#{len(lines) + 1}={text};')
        return f'#{len(lines)}'

    def join(items):
        return f'({",".join(items)})'

    def point(position):
        return add(f"CARTESIAN_POINT('',({','.join(f'{value:.4f}' for value in position)}))")

    def direction(axis, sign=1):
        return add(f"DIRECTION('',({','.join(f'{float(sign * (index == axis))}' for index in range(3))}))")

    length = add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))')
    angle = add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))')
    solid_angle = add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())')
    accuracy = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),{length},'','')")
    context = add(
        f'(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({accuracy}))'
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({length},{angle},{solid_angle}))REPRESENTATION_CONTEXT('',''))"
    )
    solids, styles = [], []
    for low, high, color in boxes:
        ends = low, high
        corners = {
            (i, j, k): add(f"VERTEX_POINT('',{point((ends[i][0], ends[j][1], ends[k][2]))})")
            for i in (0, 1)
            for j in (0, 1)
            for k in (0, 1)
        }
        edges = {}
        for start in corners:
            for axis in range(3):
                if start[axis] == 0:
                    end = tuple(1 if index == axis else value for index, value in enumerate(start))
                    vector = add(f"VECTOR('',{direction(axis)},1.)")
                    line = add(f"LINE('',{point([ends[side][at] for at, side in enumerate(start)])},{vector})")
                    edges[start, end] = add(f"EDGE_CURVE('',{corners[start]},{corners[end]},{line},.T.)")
        faces = []
        for axis in range(3):
            first, second = (axis + 1) % 3, (axis + 2) % 3
            for side in (0, 1):
                loop = []
                # Counterclockwise as seen from outside.
                for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)) if side else ((0, 0), (0, 1), (1, 1), (1, 0)):
                    corner = [side] * 3
                    corner[first], corner[second] = a, b
                    loop.append(tuple(corner))
                bounds = []
                for start, end in zip(loop, [*loop[1:], loop[0]], strict=True):
                    is_forward = (start, end) in edges
                    edge = edges[(start, end) if is_forward else (end, start)]
                    bounds.append(add(f"ORIENTED_EDGE('',*,*,{edge},.{'T' if is_forward else 'F'}.)"))
                origin = point([ends[side][at] if at == axis else low[at] for at in range(3)])
                place = add(f"AXIS2_PLACEMENT_3D('',{origin},{direction(axis, 1 if side else -1)},{direction(first)})")
                bound = add(f"FACE_OUTER_BOUND('',{add(f'EDGE_LOOP({chr(39) * 2},{join(bounds)})')},.T.)")
                plane = add(f"PLANE('',{place})")
                faces.append(add(f"ADVANCED_FACE('',({bound}),{plane},.T.)"))
        solids.append(add(f"MANIFOLD_SOLID_BREP('',{add(f'CLOSED_SHELL({chr(39) * 2},{join(faces)})')})"))
        paint = add(f"FILL_AREA_STYLE_COLOUR('',{add('COLOUR_RGB({},{},{},{})'.format(chr(39) * 2, *color))})")
        fill = add(f'SURFACE_STYLE_FILL_AREA({add(f"FILL_AREA_STYLE({chr(39) * 2},({paint}))")})')
        usage = add(f'SURFACE_STYLE_USAGE(.BOTH.,{add(f"SURFACE_SIDE_STYLE({chr(39) * 2},({fill}))")})')
        styles.append(add(f"STYLED_ITEM('',({add(f'PRESENTATION_STYLE_ASSIGNMENT(({usage}))')}),{solids[-1]})"))
    zero = add(f"AXIS2_PLACEMENT_3D('',{point((0, 0, 0))},{direction(2)},{direction(0)})")
    shape = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',{join([zero, *solids])},{context})")
    application = add("APPLICATION_CONTEXT('automotive design')")
    product_context = add(f"PRODUCT_CONTEXT('',{application},'mechanical')")
    product = add(f"PRODUCT('Demo','Demo','',({product_context}))")
    formation = add(f"PRODUCT_DEFINITION_FORMATION('','',{product})")
    definition_context = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{application},'design')")
    definition = add(f"PRODUCT_DEFINITION('','',{formation},{definition_context})")
    definition_shape = add(f"PRODUCT_DEFINITION_SHAPE('','',{definition})")
    add(f'SHAPE_DEFINITION_REPRESENTATION({definition_shape},{shape})')
    add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',{join(styles)},{context})")
    content = '\n'.join(lines)
    return (
        "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('demo','',(''),(''),'','','');\n"
        f"FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\n{content}\nENDSEC;\nEND-ISO-10303-21;\n"
    ).encode()
