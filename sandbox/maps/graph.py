"""The graph the graph stages share: nodes, edges and walks, the style rule
measures on it as issues, and its debug drawing. No stage of its own.

# Meaning
Nodes at positions (stops, junctions), straight edges between them
carrying routes, and each pattern's walk as node sequences. The style
rules a map needs are measured on it as issues: how far a graph is from a
drawable one.

# Calculation
- Issues, from the calling stage's params: `short` (edge under min_edge),
  `angle` (two edges at a node under min_angle apart), `cross` (two edges
  crossing away from any shared node) and `parallel` (two edges sharing no
  node, over half of the shorter one within near of the other, headings
  within min_angle).
- `svg`: edges in gray, w_route m wide per route; stop nodes as white
  dots of radius 3 m + 0.5 m per route, junctions as small dark dots.

# Example
Two edges leaving a node 10 deg apart, at min_angle 20, are an `angle`
issue at that node.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations, pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps.draw import cross
from sandbox.maps.geo import Box, Xy, bounds, foot
from sandbox.maps.params import Param
from sandbox.maps.stages import Issue

PARAMS = (
    Param(
        "min_edge",
        "float",
        30.0,
        0,
        500,
        unit="m",
        help="edges shorter than this are `short` issues",
        doc="""
        # Meaning
        The shortest hop a drawn map can show between two nodes with room
        for markers and turns. Only measured: nothing is moved.

        # Calculation
        - Each edge whose straight length is under min_edge is one `short`
          issue.

        # Example
        At 30, a 22 m hop between two stops at one corner is an issue.
        """,
    ),
    Param(
        "min_angle",
        "float",
        30.0,
        0,
        180,
        unit="deg",
        help="edges at a node closer than this are `angle` issues",
        doc="""
        # Meaning
        The sharpest angle two edges may meet at a node before their lines
        cannot be told apart. Also the heading limit for `parallel`.

        # Calculation
        - At each node, the headings of its edges are sorted; when the
          smallest gap between two neighbors is under min_angle the node
          is one `angle` issue with that gap.
        - `parallel` counts two edges only when their headings (either
          way along) are within min_angle.

        # Example
        At 30, a terminus loop leaving and returning 12 deg apart is an
        issue.
        """,
    ),
    Param(
        "near",
        "float",
        20.0,
        0,
        200,
        unit="m",
        help="edges sharing no node this close are `parallel` issues",
        doc="""
        # Meaning
        Two edges that share no node but run along the same street: routes
        on one street with different stops, which a stops-only graph shows
        as separate chains.

        # Calculation
        - The shorter edge is sampled at 11 points; a sample counts when
          it is within near of the other edge.
        - Over half counted and headings within min_angle: one `parallel`
          issue for the pair.

        # Example
        At 20, route 8's hop and route 47's hop on one street 12 m apart,
        with no stop in common, are an issue.
        """,
    ),
    Param(
        "w_route",
        "float",
        2.0,
        0.1,
        20,
        unit="m",
        help="drawn edge width per route on it",
        doc="""
        # Meaning
        How wide the panel draws an edge, so busy edges stand out. Drawing
        only.

        # Calculation
        - Stroke width = w_route x the number of routes on the edge.

        # Example
        At 2, an edge with routes 1, 8, 47 draws 6 m wide.
        """,
    ),
)

EDGE = "#888"
NODE = "#333"
ISSUE = "#e2001a"
SAMPLES = 11


@dataclass
class Node:
    id: str
    p: Xy
    stops: tuple[str, ...]
    routes: set[str] = field(default_factory=set)


@dataclass
class Edge:
    a: str
    b: str
    routes: set[str] = field(default_factory=set)
    patterns: set[str] = field(default_factory=set)
    trips: int = 0


@dataclass(frozen=True)
class Graph:
    nodes: dict[str, Node]
    edges: dict[tuple[str, str], Edge]  # (a, b) with a < b
    # pattern id -> its runs as node sequences along edges
    walks: dict[str, list[list[str]]] = field(default_factory=dict)


def heading(a: Xy, b: Xy) -> float:
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360


def pad(box: Box, m: float = 40.0) -> Box:
    return box[0] - m, box[1] - m, box[2] + m, box[3] + m


def edge_id(e: Edge) -> str:
    return f"e:{e.a}|{e.b}"


def short_issues(g: Graph, min_edge: float) -> list[Issue]:
    out = []
    for e in g.edges.values():
        a, b = g.nodes[e.a].p, g.nodes[e.b].p
        if (d := math.dist(a, b)) < min_edge:
            out.append(
                Issue(
                    "short",
                    f"{e.a} - {e.b}: {d:.0f} m ({', '.join(sorted(e.routes))})",
                    edge_id(e),
                    pad(bounds([a, b])),
                )
            )
    return out


def angle_issues(g: Graph, min_angle: float) -> list[Issue]:
    at: dict[str, list[float]] = defaultdict(list)
    for e in g.edges.values():
        a, b = g.nodes[e.a].p, g.nodes[e.b].p
        at[e.a].append(heading(a, b))
        at[e.b].append(heading(b, a))
    out = []
    for n, hs in at.items():
        if len(hs) < 2:
            continue
        hs.sort()
        gap = min((h2 - h1) % 360 for h1, h2 in pairwise([*hs, hs[0] + 360]))
        if gap < min_angle:
            p = g.nodes[n].p
            out.append(
                Issue(
                    "angle",
                    f"{n}: edges {gap:.0f} deg apart ({len(hs)} edges)",
                    f"n:{n}",
                    pad(bounds([p])),
                )
            )
    return out


def cells(g: Graph, size: float) -> dict[tuple[int, int], list[Edge]]:
    """Edges by the grid cells their bounds touch."""
    grid: dict[tuple[int, int], list[Edge]] = defaultdict(list)
    for e in g.edges.values():
        bx0, by0, bx1, by1 = bounds([g.nodes[e.a].p, g.nodes[e.b].p])
        for i in range(int(bx0 // size), int(bx1 // size) + 1):
            for j in range(int(by0 // size), int(by1 // size) + 1):
                grid[(i, j)].append(e)
    return grid


def candidates(g: Graph, size: float) -> set[tuple[tuple[str, str], tuple[str, str]]]:
    """Pairs of edges sharing no node whose bounds share a grid cell."""
    out = set()
    for es in cells(g, size).values():
        for e, f in combinations(es, 2):
            if {e.a, e.b} & {f.a, f.b}:
                continue
            k1, k2 = (e.a, e.b), (f.a, f.b)
            out.add((min(k1, k2), max(k1, k2)))
    return out


def cross_issues(g: Graph, pairs_: set) -> list[Issue]:
    out = []
    for k1, k2 in sorted(pairs_):
        e, f = g.edges[k1], g.edges[k2]
        p = (g.nodes[e.a].p, g.nodes[e.b].p)
        q = (g.nodes[f.a].p, g.nodes[f.b].p)
        if hits := cross(p, q):
            pt = hits[0][0]
            out.append(
                Issue(
                    "cross",
                    f"{e.a} - {e.b} ({', '.join(sorted(e.routes))}) x"
                    f" {f.a} - {f.b} ({', '.join(sorted(f.routes))})",
                    edge_id(e),
                    pad(bounds([pt])),
                )
            )
    return out


def parallel_issues(
    g: Graph, pairs_: set, near: float, min_angle: float
) -> list[Issue]:
    out = []
    for k1, k2 in sorted(pairs_):
        e, f = g.edges[k1], g.edges[k2]
        p = (g.nodes[e.a].p, g.nodes[e.b].p)
        q = (g.nodes[f.a].p, g.nodes[f.b].p)
        turn = abs((heading(*p) - heading(*q) + 90) % 180 - 90)
        if turn > min_angle:
            continue
        if math.dist(*p) > math.dist(*q):
            p, q = q, p
        pts = [
            (
                p[0][0] + (p[1][0] - p[0][0]) * i / (SAMPLES - 1),
                p[0][1] + (p[1][1] - p[0][1]) * i / (SAMPLES - 1),
            )
            for i in range(SAMPLES)
        ]
        close = sum(foot(pt, *q)[0] <= near for pt in pts)
        if close * 2 > SAMPLES:
            out.append(
                Issue(
                    "parallel",
                    f"{e.a} - {e.b} ({', '.join(sorted(e.routes))}) along"
                    f" {f.a} - {f.b} ({', '.join(sorted(f.routes))})",
                    edge_id(e),
                    pad(bounds([*p, *q])),
                )
            )
    return out


def svg(g: Graph, feed: Feed, params: dict, flagged: set[str]) -> str:
    parts = [f'<g class="edges" fill="none" stroke="{EDGE}" stroke-linecap="round">']
    for e in sorted(g.edges.values(), key=lambda e: len(e.routes)):
        (ax, ay), (bx, by) = g.nodes[e.a].p, g.nodes[e.b].p
        d = math.dist((ax, ay), (bx, by))
        tip = (
            f"{e.a} - {e.b}: {d:.0f} m, {e.trips} trips,"
            f" routes {', '.join(sorted(e.routes))}"
        )
        color = f' stroke="{ISSUE}"' if edge_id(e) in flagged else ""
        parts.append(
            f'<path data-id="{escape(edge_id(e))}" data-tip="{escape(tip)}"{color}'
            f' stroke-width="{params["w_route"] * len(e.routes):.1f}"'
            f' d="M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}"/>'
        )
    parts.append(f'</g><g class="nodes" fill="#fff" stroke="{NODE}" stroke-width="1">')
    for n in g.nodes.values():
        names = sorted({feed.stops[s].name for s in n.stops})
        where = f"{' / '.join(names)} ({', '.join(n.stops)})" if n.stops else n.id
        tip = f"{where}, routes {', '.join(sorted(n.routes))}"
        stroke = f' stroke="{ISSUE}"' if f"n:{n.id}" in flagged else ""
        # A junction (no stops) is a small dark dot.
        look = (
            f' fill="{NODE}" r="2.5"'
            if not n.stops
            else (f' r="{3 + 0.5 * len(n.routes):.1f}"')
        )
        parts.append(
            f'<circle data-id="n:{escape(n.id)}" data-tip="{escape(tip)}"{stroke}'
            f' cx="{n.p[0]:.1f}" cy="{n.p[1]:.1f}"{look}/>'
        )
    parts.append("</g>")
    return "".join(parts)


KINDS = ("short", "angle", "cross", "parallel")


def measure(g: Graph, params: dict) -> list[Issue]:
    """The style rules on the unmoved graph, as issues."""
    near = params["near"]
    found = candidates(g, max(near, 100.0))
    return (
        short_issues(g, params["min_edge"])
        + angle_issues(g, params["min_angle"])
        + cross_issues(g, found)
        + parallel_issues(g, found, near, params["min_angle"])
    )


def inside(q: Xy, tri: tuple[Xy, Xy, Xy]) -> bool:
    """q strictly inside triangle tri."""
    a, b, c = tri
    o = [
        (v[0] - u[0]) * (q[1] - u[1]) - (v[1] - u[1]) * (q[0] - u[0])
        for u, v in ((a, b), (b, c), (c, a))
    ]
    return all(x > 0 for x in o) or all(x < 0 for x in o)


def drags(
    pos: Mapping[str, Xy], segs: Iterable[tuple[str, str]], parts: set[str], p: Xy
) -> tuple[list[tuple[str, str]], list[str]]:
    """Moving the nodes parts to p: the segments a part is dragged across
    (its line to p crosses them), and the nodes a part's segment is dragged
    across (inside the triangle part, p, far end)."""
    xs = [pos[n][0] for n in parts] + [p[0]]
    ys = [pos[n][1] for n in parts] + [p[1]]
    box = (min(xs), min(ys), max(xs), max(ys))
    crossed, swept = [], set()
    for k in segs:
        a, b = pos[k[0]], pos[k[1]]
        on = set(k) & parts
        if not on:
            if (
                max(a[0], b[0]) < box[0]
                or min(a[0], b[0]) > box[2]
                or max(a[1], b[1]) < box[1]
                or min(a[1], b[1]) > box[3]
            ):
                continue
            if any(cross((pos[n], p), (a, b)) for n in parts):
                crossed.append(k)
        elif len(on) == 1:
            u, w = k if k[0] in parts else k[::-1]
            tri = (pos[u], p, pos[w])
            tx = [q[0] for q in tri]
            ty = [q[1] for q in tri]
            swept |= {
                n
                for n, q in pos.items()
                if n not in parts
                and n != w
                and min(tx) < q[0] < max(tx)
                and min(ty) < q[1] < max(ty)
                and inside(q, tri)
            }
    return sorted(crossed), sorted(swept)


def grow(
    pos: Mapping[str, Xy],
    segs: Iterable[tuple[str, str]],
    parts: set[str],
    place: Callable[[set[str]], Xy],
) -> tuple[set[str], Xy, list[str]]:
    """parts grown until moving them to place(parts) drags nothing: a
    crossed segment's end nearer the position joins, and so does a swept
    node. Returns the parts, the position and the nodes joined, in order."""
    parts, dragged = set(parts), []
    segs = list(segs)
    while True:
        p = place(parts)
        crossed, swept = drags(pos, segs, parts, p)
        ends = {min(k, key=lambda n: (math.dist(pos[n], p), n)) for k in crossed}
        more = sorted((ends | set(swept)) - parts)
        if not more:
            return parts, p, dragged
        parts |= set(more)
        dragged += more
