"""Stage `bands`: graph_corr's corridors in the bbox's NE corner as tight
bands around the other nodes' pins, at cuts' widths.

# Meaning
The drawing topological routing gives once the cut test passes: each
corridor keeps the topology of its straight line (which side of every
other node it passes) and is pulled tight around the nodes in its way.
Where bands wrap one node they stack as concentric arcs, each at the
widths inside it. A first look on a small piece, at real positions; `map`
is graph_layout's drawing at moved positions.

# Calculation
- Piece: the 2500 m square in the bbox's NE corner; its nodes are those
  inside, its bands the corridors with both nodes inside. A failing cut or
  clearance (cuts' issues) at a piece node raises.
- Widths: cuts' pitch and casing; a band of N lines is N x pitch + casing
  wide. A node's feature is the convex hull of its pins (cuts' bars). A
  band ends flat at its pins, so for band a-b each hull is clipped to the
  strip between the lines through a and b across a-b.
- Clearance: band e passing node n keeps its centerline at least
  r = pitch x (lines of the bands inside e at n) + e's half width from n's
  hull, the casing shared between stacked bands. The bands inside e at n
  are those wrapping n whose straight lines cross the segment from n to
  the point of e's straight line nearest n's hull (between n and e).
- Path: in e's frame (x along a to b), each other node's hull grown by r
  is a convex obstacle on the side of e's straight line its node is on.
  The shortest path from a to b below the obstacles on the left and above
  those on the right (the funnel algorithm through vertical gates at the
  obstacles' vertices) is the band.
- Obstacles of e: the nodes whose clipped hull is within r plus e's bend
  (its path's farthest point from its straight line, 0 at first) of e's
  straight line.
- Wraps: n is wrapped by e if e's path touches n's grown hull. Paths,
  obstacles and wraps are recomputed until neither wraps nor obstacles
  change.
- Raises if a band starts inside another node's grown hull, if a gate
  closes (no room between left and right), if wraps do not settle, or if
  the result is not clean: a band's body (flat ends, its full width)
  overlapping another node's hull, or two bands without a shared node
  overlapping by more than the casing they share (to 5 cm: shapely's
  buffer arcs are off by about 2 cm).
- Panel: the piece outline, bands at their width with a white casing,
  straight ones gray and bent ones blue, the piece's pins and nodes.

# Example
At cuts.scale 1 (pitch 11 m, casing 1 m) the 9-line corridor j174-j189 is
100 m wide; its straight line passes 0.6 m from j188's pins, which needs
50 m, so the clearance j188-(j174-j189) fails and the stage raises. With
it passing, the band would bend around j188 at 50 m.
"""

import math
from collections import defaultdict

import numpy as np
import shapely
import shapely.ops
from markupsafe import escape
from shapely import affinity

from sandbox.maps.cuts import Cuts
from sandbox.maps.geo import Xy
from sandbox.maps.graph import NODE, Graph
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Key, Result, Stage, dot_swatch, line_swatch

SIDE = 2500.0  # m, the piece's side
QUAD = 16  # buffer segments per quarter circle
ROUNDS = 50  # wrap recomputations before raising
TOUCH = 0.05  # m, contact and check tolerance (buffer arcs are off by ~2 cm)
BAND = "#aaa"
BENT = "#2f6fb5"
CASING = "#fff"

type Seg = tuple[str, str]


def piece_box(raw: Raw) -> tuple[float, float, float, float]:
    _, y0, x1, _ = raw.frame.box()
    return x1 - SIDE, y0, x1, y0 + SIDE


def hulls(cuts: Cuts) -> dict[str, shapely.Geometry]:
    """Each node's feature: the convex hull of its pins' ends."""
    pts: dict[str, list] = defaultdict(list)
    for n, ends in zip(cuts.pins["node"], cuts.pins["ends"], strict=True):
        pts[n].extend(map(tuple, ends))
    return {n: shapely.MultiPoint(p).convex_hull for n, p in pts.items()}


def grown(hull: shapely.Geometry, r: float) -> shapely.Geometry:
    """hull grown by r, its arcs outside the circle of radius r."""
    return hull.buffer(r / math.cos(math.pi / (4 * QUAD)), quad_segs=QUAD)


def cross(o: Xy, a: Xy, b: Xy) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def funnel(gates: list[tuple[tuple, tuple]], end: tuple) -> list[tuple]:
    """Shortest path from (0, 0) to end through gates (hi, lo), in x order."""
    start = (0.0, 0.0)
    portals = [(start, start), *gates, (end, end)]
    out = [start]
    apex = left = right = start
    ai = li = ri = 0
    i = 1
    while i < len(portals):
        pl, pr = portals[i]
        if cross(apex, right, pr) >= 0:
            if apex == right or cross(apex, left, pr) < 0:
                right, ri = pr, i
            else:
                out.append(left)
                apex, ai = left, li
                left = right = apex
                li = ri = ai
                i = ai + 1
                continue
        if cross(apex, left, pl) <= 0:
            if apex == left or cross(apex, right, pl) > 0:
                left, li = pl, i
            else:
                out.append(right)
                apex, ai = right, ri
                left = right = apex
                li = ri = ai
                i = ai + 1
                continue
        i += 1
    if out[-1] != end:
        out.append(end)
    return out


def tight(
    a: tuple, b: tuple, obstacles: list[tuple[str, shapely.Geometry, int]], name: str
) -> list[tuple]:
    """The shortest a-b path keeping each convex obstacle (its node, its
    shape, +1 left of a to b or -1 right) on its side, in m."""
    ax, ay = a
    length = math.dist(a, b)
    ux, uy = (b[0] - ax) / length, (b[1] - ay) / length
    # to the frame: x along a to b, y to its left (normal (-uy, ux))
    to = [ux, uy, -uy, ux, -(ux * ax + uy * ay), uy * ax - ux * ay]
    local = [(affinity.affine_transform(o, to), s) for _, o, s in obstacles]
    for (n, _, _), (o, _) in zip(obstacles, local, strict=True):
        if o.covers(shapely.Point(0, 0)) or o.covers(shapely.Point(length, 0)):
            raise ValueError(f"band {name} ends inside {n}'s clearance")
    xs = sorted(
        {
            float(x)
            for o, _ in local
            for x in shapely.get_coordinates(o)[:, 0]
            if 0 < x < length
        }
    )
    if not xs:
        return [a, b]
    far = 10 * length
    rays = shapely.linestrings([[(x, -far), (x, far)] for x in xs])
    hi = np.full(len(xs), far)
    lo = np.full(len(xs), -far)
    at = np.array(xs)
    for o, s in local:
        ox0, _, ox1, _ = o.bounds
        k = np.arange(np.searchsorted(at, ox0), np.searchsorted(at, ox1, "right"))
        if not k.size:
            continue
        cut = shapely.intersection(o, rays[k])
        hit = ~shapely.is_empty(cut)
        k = k[hit]
        y = shapely.bounds(cut[hit])
        if s > 0:
            hi[k] = np.minimum(hi[k], y[:, 1])
        else:
            lo[k] = np.maximum(lo[k], y[:, 3])
    if (shut := np.flatnonzero(hi < lo)).size:
        raise ValueError(f"band {name}: no room at {xs[shut[0]]:.0f} m along it")
    gates = [((x, h), (x, w)) for x, h, w in zip(xs, hi, lo, strict=True)]
    path = funnel(gates, (length, 0.0))
    return [(ax + x * ux - y * uy, ay + x * uy + y * ux) for x, y in path]


def facing(g: Graph, e: Seg, feats: dict, reach: float) -> dict:
    """Other nodes' hulls clipped to e's strip between its two end bars
    (a band ends flat at its pins), those within reach of e's line."""
    (ax, ay), (bx, by) = g.nodes[e[0]].p, g.nodes[e[1]].p
    length = math.hypot(bx - ax, by - ay)
    nx, ny = (ay - by) / length * reach, (bx - ax) / length * reach
    strip = shapely.Polygon(
        [(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]
    )
    line = shapely.LineString([(ax, ay), (bx, by)])
    out = {}
    for n, h in feats.items():
        if n not in e and line.distance(h) < reach:
            c = h.intersection(strip)
            if not c.is_empty:
                out[n] = c
    return out


def route(
    cs: Corridors, cuts: Cuts, bands: list[Seg], feats: dict
) -> tuple[dict[Seg, list[tuple]], dict[str, list[Seg]], int]:
    """Each band's path, the bands wrapping each node, and the rounds."""
    g = cs.graph
    width = {e: len(g.edges[e].routes) * cuts.pitch + cuts.cas for e in bands}
    lines = {e: len(g.edges[e].routes) for e in bands}
    straight = {
        e: shapely.LineString([g.nodes[e[0]].p, g.nodes[e[1]].p]) for e in bands
    }
    reach = sum(width.values())
    near = {e: facing(g, e, feats, reach) for e in bands}
    # n's center to e's straight line's nearest point to n's hull
    gap = {
        (e, n): shapely.LineString(
            [g.nodes[n].p, shapely.ops.nearest_points(straight[e], h)[0]]
        )
        for e in bands
        for n, h in near[e].items()
    }

    def side(e: Seg, n: str) -> int:
        s = cross(g.nodes[e[0]].p, g.nodes[e[1]].p, g.nodes[n].p)
        if s == 0:
            raise ValueError(f"node {n} on band {e[0]}-{e[1]}'s line")
        return 1 if s > 0 else -1

    def clearance(e: Seg, n: str, wraps: dict[str, set[Seg]]) -> float:
        inside = [f for f in wraps[n] if f != e and straight[f].crosses(gap[(e, n)])]
        return cuts.pitch * sum(lines[f] for f in inside) + width[e] / 2

    dist = {(e, n): straight[e].distance(h) for e in bands for n, h in near[e].items()}
    wraps: dict[str, set[Seg]] = defaultdict(set)
    bend = dict.fromkeys(bands, 0.0)  # path's farthest point from its line
    used: dict[Seg, set[str]] = {}
    for rounds in range(1, ROUNDS + 1):
        paths, nxt, now = {}, defaultdict(set), {}
        for e in bands:
            a, b = g.nodes[e[0]].p, g.nodes[e[1]].p
            obs = []
            for n, h in near[e].items():
                r = clearance(e, n, wraps)
                if dist[(e, n)] < r + bend[e] + TOUCH:
                    obs.append((n, grown(h, r), r, side(e, n)))
            now[e] = {n for n, *_ in obs}
            name = f"{e[0]}-{e[1]}"
            try:
                path = tight(a, b, [(n, o, s) for n, o, _, s in obs], name)
            except ValueError as err:
                rs = ", ".join(f"{n} {r:.0f} m" for n, _, r, _ in obs)
                ins = {n: sorted(wraps[n]) for n, *_ in obs if wraps[n]}
                raise ValueError(f"{err} (clearances {rs}; wrapping {ins})") from err
            line = shapely.LineString(path)
            for n, o, _, _ in obs:
                if line.distance(o.exterior) <= TOUCH and line.distance(o) <= TOUCH:
                    nxt[n].add(e)
            paths[e] = path
            bend[e] = max(straight[e].distance(shapely.Point(p)) for p in path)
        if now == used and {n: es for n, es in nxt.items() if es} == {
            n: es for n, es in wraps.items() if es
        }:
            return paths, {n: sorted(es) for n, es in nxt.items() if es}, rounds
        moved = sorted(
            (n, sorted(wraps[n] ^ nxt[n]))
            for n in set(wraps) | set(nxt)
            if wraps[n] != nxt[n]
        )
        wraps, used = nxt, now
    raise ValueError(f"band wraps did not settle in {ROUNDS} rounds: {moved}")


def verify(cs: Corridors, cuts: Cuts, paths: dict, feats: dict) -> None:
    """Raises unless each band's body (flat ends, N x pitch + casing wide)
    misses other nodes' hulls, and bands without a shared node at most
    share a casing."""
    g = cs.graph
    lines = {e: len(g.edges[e].routes) for e in paths}
    geo = {e: shapely.LineString(p) for e, p in paths.items()}

    def body(e: Seg, half: float) -> shapely.Geometry:
        return geo[e].buffer(half - TOUCH, cap_style="flat", quad_segs=QUAD)

    full = {e: body(e, (lines[e] * cuts.pitch + cuts.cas) / 2) for e in paths}
    # without the outer half casing, which stacked bands share
    core = {e: body(e, lines[e] * cuts.pitch / 2) for e in paths}
    es = sorted(paths)
    for i, e in enumerate(es):
        for n, h in feats.items():
            if n not in e and full[e].intersects(h):
                raise ValueError(f"band {e[0]}-{e[1]} overlaps {n}'s pins")
        for f in es[i + 1 :]:
            if not set(e) & set(f) and core[e].intersects(core[f]):
                raise ValueError(f"bands {e[0]}-{e[1]} and {f[0]}-{f[1]} overlap")


def panel(
    cs: Corridors,
    cuts: Cuts,
    box: tuple,
    paths: dict,
    wraps: dict[str, list[Seg]],
    inside: set[str],
) -> str:
    g = cs.graph
    x0, y0, x1, y1 = box
    by_band = defaultdict(list)
    for n, es in wraps.items():
        for e in es:
            by_band[e].append(n)
    parts = [
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}"'
        f' fill="none" stroke="{NODE}" stroke-width="2" stroke-dasharray="20 10"/>',
        '<g fill="none" stroke-linecap="butt" stroke-linejoin="round">',
    ]
    for e, p in sorted(paths.items()):
        n = len(g.edges[e].routes)
        w = n * cuts.pitch + cuts.cas
        d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p)
        around = by_band.get(e, [])
        tip = f"{e[0]} - {e[1]}: {n} lines, {w:.0f} m wide" + (
            f", around {', '.join(sorted(around))}" if around else ""
        )
        color = BENT if len(p) > 2 else BAND
        parts.append(
            f'<g data-id="e:{escape(e[0])}|{escape(e[1])}" data-tip="{escape(tip)}">'
            f'<path stroke="{CASING}" stroke-width="{w:.1f}" d="{d}"/>'
            f'<path stroke="{color}" stroke-width="{w - 2 * cuts.cas:.1f}"'
            f' d="{d}"/></g>'
        )
    parts.append(f'</g><g stroke="{NODE}" stroke-width="1.5" stroke-linecap="butt">')
    for n, ((ex0, ey0), (ex1, ey1)) in zip(
        cuts.pins["node"], cuts.pins["ends"], strict=True
    ):
        if n in inside:
            parts.append(f'<path d="M{ex0:.1f} {ey0:.1f}L{ex1:.1f} {ey1:.1f}"/>')
    parts.append(f'</g><g fill="{NODE}">')
    for n in sorted(inside):
        x, y = g.nodes[n].p
        parts.append(
            f'<circle data-tip="{escape(n)}" cx="{x:.1f}" cy="{y:.1f}" r="2"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, raw: Raw, graph_corr: Corridors, cuts: Cuts) -> Result:
    g = graph_corr.graph
    box = piece_box(raw)
    x0, y0, x1, y1 = box
    inside = {
        n for n, v in g.nodes.items() if x0 <= v.p[0] <= x1 and y0 <= v.p[1] <= y1
    }
    for f in cuts.failing:
        if f.a in inside or f.b in inside:
            raise ValueError(f"failing cut {f.a}-{f.b} in the piece")
    clear = [
        f"{c.node}-({c.corridor[0]}-{c.corridor[1]})"
        for c in cuts.clear
        if {c.node, *c.corridor} & inside
    ]
    if clear:
        raise ValueError(f"failing clearance in the piece: {', '.join(clear)}")
    bands = sorted(e for e in g.edges if e[0] in inside and e[1] in inside)
    feats = hulls(cuts)
    paths, wraps, rounds = route(graph_corr, cuts, bands, feats)
    verify(graph_corr, cuts, paths, feats)
    stats = {
        "piece nodes": len(inside),
        "bands": len(bands),
        "bent bands": sum(len(p) > 2 for p in paths.values()),
        "wraps": sum(len(es) for es in wraps.values()),
        "max stack": max((len(es) for es in wraps.values()), default=0),
        "rounds": rounds,
    }
    key = [
        Key(line_swatch(BAND, 8), "band", "straight: nothing in its way"),
        Key(line_swatch(BENT, 8), "bent band", "pulled tight around other nodes' pins"),
        Key(line_swatch(NODE, 2), "pin", "cuts' bar across a corridor at its node"),
        Key(line_swatch(NODE, 2, dash="4 2"), "piece", "the NE corner, 2500 m"),
        Key(dot_swatch(NODE, NODE, r=2), "node", "a kept node of graph_corr"),
    ]
    return Result(
        {"bands": panel(graph_corr, cuts, box, paths, wraps, inside)},
        stats,
        [],
        None,
        raw.frame,
        key={"bands": key},
    )


STAGE = Stage("bands", (), ("raw", "graph_corr", "cuts"), run, __doc__)
