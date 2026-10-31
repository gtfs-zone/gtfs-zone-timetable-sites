"""Stage `graph` (branch graph): the network as stops and hops, no shapes.

# Meaning
The bus network as a graph built only from stops and the order patterns
visit them: a node per stop (a pair group of opposite-side stops is one
node), an edge per hop between consecutive stops, shared by every route
making it. Nodes stay at their real positions and edges are straight;
nothing is moved yet. The style rules a map needs are measured on it as
issues: how far the plain graph is from a drawable one.

# Calculation
- Nodes: pair groups from stage pairs (union of its pairs) are one node at
  their stops' mean position, id the group's first stop id; every other
  stop is a node of its own.
- Edges: each pattern's stop sequence mapped to nodes, consecutive pairs
  taken; a hop within one node is dropped. A hop is kept when either end is
  inside raw.bbox. An edge keeps its routes, patterns and summed trips.
- Issues, from this stage's params: `short` (edge under min_edge), `angle`
  (two edges at a node under min_angle apart), `cross` (two edges crossing
  away from any shared node) and `parallel` (two edges sharing no node,
  over half of the shorter one within near of the other, headings within
  min_angle).
- Panel: edges in gray, w_route m wide per route; nodes as white dots of
  radius 3 m + 0.5 m per route.

# Example
Two stops facing each other on Washington St are one node; route 1's hop to
the next pair group and route 47's same hop are one edge with routes 1, 47.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations, pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps.draw import cross
from sandbox.maps.geo import Box, Xy, bounds, foot
from sandbox.maps.pairs import Pairs
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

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


def groups(raw: Raw, found: Pairs) -> dict[str, str]:
    """Each stop's node id: its pair group's first stop id, else its own."""
    root: dict[str, str] = {}

    def find(s: str) -> str:
        root.setdefault(s, s)
        while root[s] != s:
            root[s] = root[root[s]]
            s = root[s]
        return s

    for pair in found.pairs:
        a, b = sorted(pair)
        root[find(a)] = find(b)
    members: dict[str, list[str]] = defaultdict(list)
    for s in raw.stops:
        members[find(s)].append(s)
    return {s: min(ids) for ids in members.values() for s in ids}


def build(raw: Raw, found: Pairs) -> tuple[Graph, int]:
    """The graph, and how many nodes merge several stops."""
    node_of = groups(raw, found)
    x0, y0, x1, y1 = raw.frame.box()

    def inside(s: str) -> bool:
        x, y = raw.stops[s]
        return x0 <= x <= x1 and y0 <= y <= y1

    edges: dict[tuple[str, str], Edge] = {}
    for p in raw.patterns:
        for s, t in pairwise(p.stop_ids):
            a, b = node_of[s], node_of[t]
            if a == b or not (inside(s) or inside(t)):
                continue
            key = (min(a, b), max(a, b))
            e = edges.setdefault(key, Edge(*key))
            e.routes.add(p.name)
            e.patterns.add(p.id)
            e.trips += p.trips
    members: dict[str, list[str]] = defaultdict(list)
    for s, n in node_of.items():
        members[n].append(s)
    used = {n for e in edges for n in e}
    nodes = {}
    for n in sorted(used):
        ids = sorted(members[n])
        pts = [raw.stops[s] for s in ids]
        p = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
        nodes[n] = Node(n, p, tuple(ids))
    for e in edges.values():
        nodes[e.a].routes |= e.routes
        nodes[e.b].routes |= e.routes
    merged = sum(len(n.stops) > 1 for n in nodes.values())
    return Graph(nodes, edges), merged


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


def run(params: dict, feed: Feed, raw: Raw, pairs: Pairs) -> Result:
    g, merged = build(raw, pairs)
    issues = measure(g, params)
    flagged = {i.target for i in issues if i.target}
    stats = {
        "nodes": len(g.nodes),
        "merged nodes": merged,
        "edges": len(g.edges),
        "routes": len({r for e in g.edges.values() for r in e.routes}),
    } | {k: sum(i.kind == k for i in issues) for k in KINDS}
    key = [
        Key(
            line_swatch(EDGE, 4),
            "edge",
            "a hop between consecutive stops of a pattern, shared by every route"
            " making it; w_route m wide per route",
        ),
        Key(
            dot_swatch("#fff", NODE),
            "node",
            "a stop, or a pair group of opposite-side stops at their mean;"
            " larger with more routes",
        ),
        Key(
            line_swatch(ISSUE, 4),
            "issue",
            "an edge or node with a short, angle, cross or parallel issue",
        ),
    ]
    return Result(
        {"graph": svg(g, feed, params, flagged)},
        stats,
        issues,
        g,
        raw.frame,
        key={"graph": key},
    )


STAGE = Stage("graph", PARAMS, ("feed", "raw", "pairs"), run, __doc__, branch="graph")
