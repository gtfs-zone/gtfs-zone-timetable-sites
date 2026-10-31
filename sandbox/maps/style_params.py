"""The style stage's params, shared by the scenes and the MBTA stages."""

from sandbox.maps.params import Param

PARAMS = (
    Param(
        "width",
        "float",
        8.0,
        0.5,
        100,
        unit="m",
        help="line stroke width",
        doc="""
        # Meaning
        How wide each line's color stroke is.

        # Calculation
        - SVG stroke-width of the color path, in m.
        - Pitch between neighboring lines is width + casing; a bundle of n
          lines is n x width + (n - 1) x casing wide.
        - A terminus reaches width / 2 past its stop.

        # Example
        8 m at 2 m/px is 4 px on the phone; with casing 2 the pitch is 10 m.
        """,
    ),
    Param(
        "casing",
        "float",
        2.0,
        0,
        50,
        unit="m",
        help="white border on each side of a line, and the gap between lines",
        doc="""
        # Meaning
        The white border each line keeps on both sides. Lines side by side
        share it, so it is also the white gap between them.

        # Calculation
        - Each line first draws a white stroke width + 2 x casing wide, then
          its color width wide on top.
        - Pitch = width + casing: a neighbor's casing reaches exactly to this
          line's color edge.
        - Terminus casing: the end cap grown by casing on every side.

        # Example
        2 m at 2 m/px is a 1 px white gap between lines.
        """,
    ),
    Param(
        "marker",
        "float",
        3.0,
        0,
        50,
        unit="m",
        help="stop marker radius",
        doc="""
        # Meaning
        The white circle drawn on each line at each stop it serves.

        # Calculation
        SVG r in m; the border is centered on it, so the outer radius is
        marker + border / 2.

        # Example
        3 m with border 1.5 is 7.5 m across, just under a width 8 line.
        """,
    ),
    Param(
        "border",
        "float",
        1.5,
        0,
        20,
        unit="m",
        help="stop marker border width",
        doc="""
        # Meaning
        The ring around each stop marker, in its line's color made darker.

        # Calculation
        SVG stroke-width of the marker circle in m, half inside and half
        outside r.

        # Example
        1.5 m at 2 m/px is 0.75 px.
        """,
    ),
    Param(
        "darken",
        "float",
        0.35,
        0,
        1,
        help="how much darker a marker's border is than its line",
        doc="""
        # Meaning
        Sets the marker border color from the line color.

        # Calculation
        Each RGB channel is multiplied by 1 - darken.

        # Example
        0.35 turns #009fe3 into #006794 (R 0, G 103, B 148); 0 keeps the
        line color, 1 is black.
        """,
    ),
    Param(
        "corner",
        "float",
        40.0,
        0,
        1000,
        unit="m",
        help="radius of the innermost line's inner edge at a corner",
        doc="""
        # Meaning
        How round the corners are. It is the radius of the inside edge of a
        corner's innermost line, so a wide bundle and a single line turn
        with the same tight inner curve.

        # Calculation
        - Corridor vertex: centerline radius corner + bundle / 2, the lines
          concentric about it. The arc's tangent may use at most half of
          each adjacent segment; a smaller radius is a `corner` issue.
        - Split: the connector's arcs try radius corner + bundle / 2 of the
          corridor it leaves, down to corner + width / 2, with the room for
          that radius left before and after the node.

        # Example
        40 m with width 8, casing 2: one line turns at 44 m, two at 49 m,
        four at 59 m on the centerline.
        """,
    ),
    Param(
        "shift",
        "float",
        30.0,
        1,
        500,
        unit="m",
        help="corner arc radius; how far each transfer slot sits from the crossing",
        doc="""
        # Meaning
        Moves a transfer's two white slots off the crossing toward the
        emptiest quadrant, and sets the radius of the corner arc between them.

        # Calculation
        - X is where the centerlines of the two near lines (the serving line
          of each corridor closest to the quadrant) cross.
        - The corner arc is a quarter circle of radius shift centered on X,
          bulging into the quadrant; its ends are on the near lines, shift m
          from X, where it leaves each line at a right angle.
        - Each corridor's slot is centered on the arc's end on that corridor,
          so the arc bridges the two slots.
        - A `slot` issue when a slot's near edge (shift + the near line's
          offset from the other corridor's centerline - marker - border / 2)
          is inside the other corridor's outermost line and casing.

        # Example
        30 m with width 10, casing 1, marker 4, border 1 and a 2-line
        crossing corridor: its near line is 5.5 m off its centerline, so the
        slot center is 35.5 m from it and its near edge 31 m, clear of the
        11.5 m bundle edge.
        """,
    ),
    Param(
        "density_r",
        "float",
        150.0,
        1,
        2000,
        unit="m",
        help="radius around a transfer within which quadrants are scored",
        doc="""
        # Meaning
        How far around a transfer to look for the emptiest quadrant, where
        its slots and corner arc go.

        # Calculation
        - Quadrants: the four sides (left/right of the dominant corridor,
          front/back along it) around the crossing point.
        - Counted only within density_r of the crossing and outside both
          corridors' bundles (|across| > bundle / 2 for each).
        - Score: (stops, line length m), the lower the emptier. Stops are
          every scene stop and other transfers; line length is every line's
          path sampled every 1 m. Ties go left-front, right-front,
          right-back, left-back.

        # Example
        150 m in the crossings scene: three quadrants hold a 70 m spur with
        two stops each, so the empty left-back quadrant wins.
        """,
    ),
    Param(
        "arc",
        "float",
        4.0,
        0.5,
        100,
        unit="m",
        help="corner arc stroke width",
        doc="""
        # Meaning
        How wide the colored corner arc joining a transfer's two near lines
        is.

        # Calculation
        - A white casing arc + 2 x casing wide is drawn under the lines,
          then the color arc wide over them (under markers and slots), so
          it breaks each near line's casing and runs into its color.
        - The color is a linear gradient from the dominant corridor's near
          line color at its end to the other near line's color at its end.

        # Example
        4 m at 2 m/px is 2 px, under half a width 10 line.
        """,
    ),
    Param(
        "dot",
        "float",
        2.0,
        0,
        50,
        unit="m",
        help="colored dot radius in a secondary stop's marker",
        doc="""
        # Meaning
        Marks the stops a line serves only on its secondary service, past
        its primary stop: a dot of the line's color inside the white marker.

        # Calculation
        - Stops past the primary stop: the stops the line serves whose length
          along the line's lanes is over the primary stop's.
        - At each, after the line's marker, a circle of radius dot filled in
          the line color.
        - White left around it: marker - border / 2 - dot.

        # Example
        2 m with marker 4, border 1: the white inside is 3.5 m, so a 1.5 m
        white ring around the dot; at 2 m/px the dot is 2 px across.
        """,
    ),
    Param(
        "fork",
        "float",
        60.0,
        0,
        180,
        unit="deg",
        help="corridors leaving a node closer than this make it a fork, drawn"
        " at its real angles",
        doc="""
        # Meaning
        Tells a fork (a bundle splitting into branches at a narrow angle)
        from a T or a crossing, whose corridors are forced to right angles.

        # Calculation
        - At each node, the angle between every two corridor ends' headings
          out of the node.
        - More than 4 ends raise.
        - Any pair under fork: a fork. Like a bend (2 ends), it is not
          forced: the end with most lines is the trunk, each of its lines
          stops at its own turn's tangent, the other ends start after the
          room for the widest turn plus an S into the new slot.
        - Otherwise 3 ends are a T and 4 a crossing (forced, see the stage
          overview).

        # Example
        60: the 30 deg Y and the split's 45 deg ne / east pair are forks, the
        75 deg T is a T. At 20 the split's node is a crossing through trunk
        and ne with east and south on one side, which raises.
        """,
    ),
    Param(
        "straight",
        "float",
        20.0,
        0,
        180,
        unit="deg",
        help="a T or crossing's through pair is the busiest pair within this"
        " of the straightest",
        doc="""
        # Meaning
        Keeps busy lines that really turn at a node from being drawn straight
        through it, which would force the corridors far off their headings.

        # Calculation
        - At a T or crossing, the angle between every two corridor ends'
          headings out of the node; the largest is the straightest pair.
        - Candidates: pairs within straight deg of it.
        - Through pair: the candidate with the most trips of lines going
          from one to the other, then most lines, then longest.
        - A through pair under 90 deg still raises.

        # Example
        MBTA node 211: 8, 10 and 708 turn 105 deg from edge 564 to 567, the
        busiest pair, while 564 and 566 meet at 145 deg. At 20 the through
        pair is 564 / 566 and 567 is forced 3 deg off its heading; at 180
        (trips only) 564 / 567 is drawn straight and both are forced about
        37 deg off.
        """,
    ),
    Param(
        "slide",
        "float",
        30.0,
        0,
        1000,
        unit="m",
        help="how far a stop may slide out of a junction trim before it is an issue",
        doc="""
        # Meaning
        A stop inside a junction's trim, where its lines are turning or
        changing slots, moves out to where they are back on their lanes.
        Slides over this length are worth a look.

        # Calculation
        - Clear point of a corridor end at a node: the farthest lane end
          there of the lines linked at that node.
        - Stops before it, nearest the node first in order of s, move to the
          clear point, each next one 2 x marker + border further, until a
          stop already past the clear point.
        - A stop moved over slide m is a `slide` issue.

        # Example
        30 m: a stop 10 m from a fork whose trim on that end is 40 m slides
        30 m, no issue; at slide 20 it is one.
        """,
    ),
    Param(
        "swap",
        "float",
        45.0,
        1,
        90,
        unit="deg",
        help="angle lines cross at in a slot swap's X at a bend or fork",
        doc="""
        # Meaning
        At a bend or fork, lines whose left-right order flips swap slots in
        one short X on the trunk, at this angle to the corridor, then take
        the turn side by side in their new order.

        # Calculation
        - Kept slot: the trunk slots of the link group, given to its lines
          in their order on the far end. A line whose kept slot is not its
          own swaps.
        - Coming from the trunk: its lane, an S of two arcs of radius swap_r
          turning swap deg with a straight between into the kept slot, then
          its concentric turn. A shift under 2 x swap_r x (1 - cos swap) gets
          two arcs alone, at a smaller angle.
        - The group's S's are centered on one point along the trunk, half
          the longest S before the turn starts; the line's trunk cut grows
          by that longest S.

        # Example
        45 at width 10, casing 1, swap_r 10: H and F swap one 11 m slot in
        an S 19.3 m long, crossing at 45 deg on the midline between their
        slots, their trunk lanes stopping 55.5 + 19.3 = 74.8 m short of the
        node, then turn at radii 50 and 61 m, 11 m apart.
        """,
    ),
    Param(
        "swap_r",
        "float",
        10.0,
        0.5,
        1000,
        unit="m",
        help="arc radius of a slot swap's X",
        doc="""
        # Meaning
        How tightly a line bends into and out of a slot swap's X: small keeps
        the X short and crisp.

        # Calculation
        - Each S: arc of swap_r turning swap deg, straight, arc back.
        - Along length 2 x swap_r x sin swap + (shift - 2 x swap_r x
          (1 - cos swap)) / tan swap, or for a small shift two arcs alone,
          2 x sqrt(shift x swap_r - shift^2 / 4).

        # Example
        10 m at swap 45: an 11 m shift takes arcs 14.1 m along plus a 7.3 m
        straight (5.1 m along), 19.3 m; at 30 m the arcs alone rise 17.6 m,
        more than 11 m, so two arcs at about 35 deg, 34.6 m along.
        """,
    ),
    Param(
        "ring_min",
        "float",
        40.0,
        5,
        500,
        unit="m",
        help="smallest stop circle radius of a ring hub",
        doc="""
        # Meaning
        A ring hub's stops sit on one circle around its core center; this
        is the radius it starts from before growing to fit.

        # Calculation
        - R starts at ring_min and grows 1 m at a time until neighboring
          entries' bundles fit in the 45 deg between them at R and every
          line turning inside the circle fits its corner arc.
        - Nothing fitting by the disk radius less ring_run is a `ring`
          issue.

        # Example
        40 m at hub 761 (South Station): the inner turns of 7 and 11 need
        R 84 m.
        """,
    ),
    Param(
        "ring_run",
        "float",
        20.0,
        0,
        200,
        unit="m",
        help="straight run of a ring hub's lines before the stop circle",
        doc="""
        # Meaning
        Lines reach the stop circle straight and radial for at least this
        far, so the bars sit on straight lines and joins happen outside it.

        # Calculation
        - An arm's block bends onto its entry's radial ring_run outside
          the bars.
        - A line joining an entry from another arm meets its lane
          ring_run outside the bar, then runs straight in.
        - A ribbon's last turn back onto the radial ends at least ring_run
          outside the bar.

        # Example
        20 m: SL4 from w joins its lane 20 m outside the circle.
        """,
    ),
)
