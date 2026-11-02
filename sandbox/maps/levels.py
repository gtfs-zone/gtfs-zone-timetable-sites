"""Stage `levels`: one hand scene (scene.LEVELS) drawn at three zoom levels,
one panel each, to agree on the look before any feed is classified.

# Meaning
Services are long-distance or local by what they do, not by mode. Each
level shows both classes; the further out, the less a local line shows.
The panels share the scene's geometry; zoomed out, everything drawn is
bigger by one factor, as a real zoom-out shrinks the geometry against
fixed px widths.

# Calculation
- Long-distance lines are hand-set (`LONG`), the rest are local.
- city: every line at width with all its stops (the style stage's look).
- metro: long-distance lines at width with their stops; local lines at
  thin width, keeping their slot, thin_gap further from each neighbor
  than the pitch, with a marker only
  at stops a long-distance line also serves. Transfers skip local lines,
  so a slot spans only long-distance lines; a local line on a slot's
  corridor gets a marker there. Each local marker has a transfer line
  (width arc, a gradient from its color to the other line's) straight
  across the corridor to the nearest long-distance marker or slot end,
  center to center and drawn under the markers and slot, so they cover
  its ends. Local markers have a border of border x thin_border.
- region: long-distance lines as metro; local lines thin and apart by
  thin_gap, no markers.
- Scale: every m and m/px param (style's, and thin, thin_gap) x scale at metro
  and x scale^2 at region; degrees and ratios unchanged.
- Termini: lines ending together share one cap per run of neighbors at
  pitch and one width, so a thin line's cap is apart from the full ones.

# Example
width 10, casing 1, thin 4, thin_gap 3: on the trunk, R (long) is 10 m
wide with A (local) 4 m wide beside it, centers 14 m apart; at metro A keeps
markers at Trunk west, Trunk 420 and East end, which R also serves.
"""

from dataclasses import replace

from sandbox.maps.built import Built
from sandbox.maps.draw import at
from sandbox.maps.geo import Xy
from sandbox.maps.geom import darker
from sandbox.maps.params import Param
from sandbox.maps.scene import LEVELS, Line, Scene, Stop
from sandbox.maps.stages import Key, Result, Stage, line_swatch
from sandbox.maps.style import Styled
from sandbox.maps.style_params import PARAMS as STYLE_PARAMS
from sandbox.maps.style_svg import key, svg

LONG = {"r", "p"}
LEVEL_NAMES = ("region", "metro", "city")
STEPS = {"region": 2, "metro": 1, "city": 0}  # zoom-out steps from city

PARAMS = (
    Param(
        "scale",
        "float",
        2.0,
        1,
        10,
        unit="x",
        help="how much bigger everything draws per zoom-out step",
        doc="""
        # Meaning
        The zoom between two levels: zoomed out by it, lines, stops,
        curves and gaps draw that much bigger in m, so they keep their
        size on screen.

        # Calculation
        - Every param in m, of style and of this stage (thin, thin_gap),
          x scale at metro and x scale^2 at region; graph_levels also
          scales graph_layout's (min_edge, near, transfer_r). Degrees and
          ratios (darken, thin_border, hold) are unchanged.
        - The hand scene's geometry is not scaled: corridors stay where
          they are. graph_levels lays out its long-distance corridors
          again at the scaled params.

        # Example
        scale 2, width 10: lines are 10 m wide at city, 20 m at metro and
        40 m at region; at 4 x the m/px the region panel looks like city.
        """,
    ),
    Param(
        "thin",
        "float",
        4.0,
        0.5,
        100,
        unit="m",
        help="stroke width of a local line at metro and region",
        doc="""
        # Meaning
        How wide a local line draws once it is no longer a main line.

        # Calculation
        - SVG stroke-width of a local line's color path at metro and
          region, in m; its casing stays casing on each side.
        - Slots and pitch do not change, so a thin line sits where it
          would at full width.

        # Example
        4 m at 2 m/px is 2 px on the phone, beside 5 px full lines.
        """,
    ),
    Param(
        "thin_gap",
        "float",
        3.0,
        0,
        50,
        unit="m",
        help="extra gap between a thin line and its neighbors in a corridor",
        doc="""
        # Meaning
        How much further a thin line sits from the lines beside it, so it
        reads as apart from the full lines.

        # Calculation
        - At metro and region, each neighbor of a local line in a corridor
          is pitch + thin_gap from it (two local neighbors: pitch + 2 x
          thin_gap); full lines keep pitch between them.
        - The bundle widens by the gaps, and its corner radius by half of
          that, so the lines stay concentric.

        # Example
        width 10, casing 1, thin 4, thin_gap 3: a thin line's center is
        14 m from its full neighbor's, leaving 7 m of white between their
        color edges instead of 1 m between two full lines.
        """,
    ),
    Param(
        "thin_border",
        "float",
        2.0,
        0.5,
        10,
        unit="x",
        help="a thin line's marker border, as a multiple of style border",
        doc="""
        # Meaning
        How heavy the ring of a thin line's stop marker is, so a marker on
        a thin line still reads as a stop.

        # Calculation
        - Marker stroke-width of a local line at metro and region =
          style border x thin_border, in m; the marker radius is unchanged.
        - Transfer lines start at the outer edge of that ring.

        # Example
        border 1, thin_border 2: a 2 m ring on a thin line's marker,
        beside the 1 m ring on a full line's.
        """,
    ),
)


def serves(stop: Stop, scene: Scene, line_ids: set[str]) -> bool:
    """Whether any of the lines stops there (a stop without lines serves
    every line with a lane on its corridor)."""
    lines = stop.lines
    if lines is None:
        lines = tuple(
            line.id
            for line in scene.lines
            if any(ln.corridor == stop.corridor for ln in line.lanes)
        )
    return bool(set(lines) & line_ids)


def link(
    gid: str, p: Xy, d: Xy, o0: float, o1: float, c0: str, c1: str, w: float
) -> tuple[str, str]:
    """A straight transfer line across the corridor at p from offset o0 to
    o1, center to center so the markers cover its ends, in a gradient from
    c0 to c1: its gradient def and its path."""
    (x0, y0), (x1, y1) = at(p, d, 0, o0), at(p, d, 0, o1)
    grad = (
        f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse"'
        f' x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}">'
        f'<stop offset="0" stop-color="{c0}"/>'
        f'<stop offset="1" stop-color="{c1}"/></linearGradient>'
    )
    path = (
        f'<path d="M{x0:.2f} {y0:.2f}L{x1:.2f} {y1:.2f}" stroke="url(#{gid})"'
        f' stroke-width="{w}"/>'
    )
    return grad, path


def links(
    name: str, b: Built, local: set[str], params: dict, bw: float
) -> tuple[str, str]:
    """Transfer lines from each local marker to the nearest long-distance
    marker at its stop, and from a local marker on each slot's corridor to
    the slot's nearest end: the lines (under the markers) and the slot-side
    local markers (on top)."""
    w = params["arc"]
    defs, paths, circles = [], [], []

    def add(p: Xy, d: Xy, o: float, near: list[tuple[Line, float]], line: Line) -> None:
        full, of = min(near, key=lambda e: abs(e[1] - o))
        gid = f"lv-{name}-{len(paths)}"
        g, path = link(gid, p, d, o, of, line.color, full.color, w)
        defs.append(g)
        paths.append(path)

    for st in b.scene.stops:
        served = b.served(st)
        full = [(line, o) for line, o in served if line.id not in local]
        if not full:
            continue
        p, t = b.tracks[st.corridor].frame(b.stop_s(st))
        for line, o in served:
            if line.id in local:
                add(p, t, o, full, line)
    for pl in b.placed:
        for sl in pl.slots:
            ends = [sl.lines[0], sl.lines[-1]]
            for line in b.scene.lines:
                if line.id not in local:
                    continue
                for cid, o, _, _ in b.spans[line.id]:
                    if cid != sl.corridor:
                        continue
                    add(sl.p, sl.d, o, ends, line)
                    x, y = at(sl.p, sl.d, 0, o)
                    color = darker(line.color, params["darken"])
                    circles.append(
                        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{params["marker"]}"'
                        f' fill="#fff" stroke="{color}" stroke-width="{bw}"/>'
                    )
    under = (
        f"<defs>{''.join(defs)}</defs>"
        f'<g class="links" fill="none" stroke-linecap="butt">{"".join(paths)}</g>'
    )
    return under, f'<g class="link-markers">{"".join(circles)}</g>'


def drawn(name: str, b: Built, local: set[str], params: dict, own: dict) -> str:
    """b at metro or region, built with local lines gapped and out of
    transfers: the panel SVG. own: this stage's params."""
    long = {line.id for line in b.scene.lines} - local

    def marked(line: Line, stop: Stop) -> bool:
        if line.id not in local:
            return True
        return name == "metro" and serves(stop, b.scene, long)

    widths = dict.fromkeys(local, own["thin"])
    bw = params["border"] * own["thin_border"]
    borders = dict.fromkeys(local, bw)
    under, extra = links(name, b, local, params, bw) if name == "metro" else ("", "")
    return svg([b], params, widths, marked, borders, extra, under)


def level(name: str, params: dict, own: dict) -> tuple[str, int]:
    """The level's panel SVG and how many lines draw thin; own: this
    stage's params."""
    scene = LEVELS
    if name == "city":
        return svg([Built(scene, params)], params), 0
    local = {line.id for line in scene.lines} - LONG
    scene = replace(
        scene,
        transfers=tuple(replace(t, skip=tuple(sorted(local))) for t in scene.transfers),
    )
    b = Built(scene, params, gaps=dict.fromkeys(local, own["thin_gap"]))
    return drawn(name, b, local, params, own), len(local)


def key_rows(p: dict) -> list[Key]:
    """The style key plus thin and transfer lines."""
    return [
        *key(p),
        Key(
            line_swatch("#009fe3", 2),
            "local line, thin",
            "a local service at metro and region: thin, in its own slot at the"
            " normal pitch, markers only where a long-distance line also stops",
        ),
        Key(
            line_swatch("#008fcc", 1.5),
            "transfer line",
            "at metro, from a thin line's marker straight across the corridor"
            " to the nearest long-distance marker or transfer slot",
        ),
    ]


def scaled(values: dict, schema: tuple[Param, ...], k: float) -> dict:
    """values with every m and m/px param of schema x k."""
    m = {p.name for p in schema if p.unit in ("m", "m/px")}
    return {n: v * k if n in m else v for n, v in values.items()}


def at_scale(name: str, own: dict) -> float:
    return own["scale"] ** STEPS[name]


def run(params: dict, style: Styled) -> Result:
    p = style.params
    panels, stats = {}, {}
    rows = key_rows(p)
    for name in LEVEL_NAMES:
        k = at_scale(name, params)
        panels[name], stats[f"{name} thin lines"] = level(
            name, scaled(p, STYLE_PARAMS, k), scaled(params, PARAMS, k)
        )
    return Result(panels, stats, [], params, key={n: rows for n in LEVEL_NAMES})


STAGE = Stage("levels", PARAMS, ("style",), run, __doc__)
