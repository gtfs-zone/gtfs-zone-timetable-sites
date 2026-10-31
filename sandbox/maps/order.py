"""Stage `order`: the left-to-right order of the routes on each skeleton edge.

Each matched run of a pattern is a walk: its pieces as steps (edge, runs a to
b), empty pieces dropped and an out-and-back on one edge (a U-turn into a
stub) removed. For each pair of routes on an edge, every walk of one is
compared with every walk of the other that also takes the edge, the second
turned to run with the first (divergence comparator, Pupyrev et al.): from
the edge, follow the steps both walks share forward, in the first walk's
direction of travel, until they part; the walk turning more to the left there
is on the left. If they never part forward, follow them backward; there the
walk turning more to the left is on the right. Each comparison votes +1
(first route left facing a to b), -1 or 0 (never part).

Votes of walks running the edge the same way decide; walks running it
opposite ways (one route's outbound against the other's inbound, which part
where each route's own directions split) only count when the same-way votes
are all 0. A pair whose votes still sum to 0 takes a fixed rule, so it does
not flip between edges: on the stretch its first two walks share (sorted
pattern ids), facing from the end node with the smaller id to the other, the
smaller route id is left. Same-way votes that are not all 0 but cancel are a
`conflict` and take the same rule.

The pair decisions are sorted topologically, picking the smallest route id
among ready routes; a cycle is broken at the route with fewest routes left of
it (a `cycle` issue). A crossing is a pair of routes taking the same two
edges in a row whose left-right order, seen in their direction of travel,
flips at the node between them (a `crossing` issue).
"""

import math
import time
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.maps.svg import simplify
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.match import (
    Matched,
    colors,
    coverage,
    offset,
    skeleton_layer,
    substring,
)
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw, path_d
from sandbox.maps.skeleton import Edge
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

PARAMS = (
    Param(
        "reach",
        "float",
        40.0,
        1,
        1000,
        unit="m",
        help="how far along an edge its direction at a node is measured",
        doc="""
        # Meaning
        The length of edge that sets which way it leaves a node, when two
        walks part there. Short follows the first wiggle of the edge, long
        its general heading.

        # Calculation
        - An edge's direction leaving a node is the unit vector from the
          node to the first point of its line at least reach m along it, or
          its far end when it is shorter.
        - The arriving direction is the shared edge's own direction at the
          node, the same way, reversed.
        - Turn = signed angle from arriving to leaving direction, left
          positive.

        # Example
        Two routes part at a junction, one edge bending 10 m out then going
        north, the other going east: at reach 40 the first counts as north
        and turns left of the second.
        """,
    ),
    Param(
        "tie",
        "float",
        5.0,
        0,
        90,
        unit="deg",
        help="turns closer than this are judged again with whole edges",
        doc="""
        # Meaning
        When two walks part at nearly the same angle, their first reach m
        may not say which is left; their whole edges then decide.

        # Calculation
        - If the two turns differ by less than tie degrees, both are
          measured again with the direction to each edge's far end.
        - Equal turns then vote 0 for that side (forward or backward).

        # Example
        Turns of 3 and 6 deg at tie 5 are judged again; with far ends at 2
        and 20 deg, the second walk is on the left.
        """,
    ),
    Param(
        "width",
        "float",
        5.0,
        0,
        50,
        unit="m",
        help="route stroke width",
        doc="""
        # Meaning
        Drawing only: the stroke width of each route in the lanes panel.

        # Calculation
        SVG stroke-width in m, scaling with zoom. Neighbors are width + gap
        apart.

        # Example
        5 m at 2 m/px is 2.5 px on the phone.
        """,
    ),
    Param(
        "gap",
        "float",
        1.0,
        0,
        50,
        unit="m",
        help="space between neighboring routes on an edge",
        doc="""
        # Meaning
        Drawing only: the space between the strokes of routes on one edge.

        # Calculation
        - Pitch = width + gap.
        - The routes on an edge in order, i = 0 leftmost facing a to b, are
          offset to the left by ((n - 1) / 2 - i) x pitch along per-vertex
          normals of the edge simplified to res.

        # Example
        Three routes at width 5, gap 1 sit at +6, 0 and -6 m, 17 m wide.
        """,
    ),
    Param(
        "mark",
        "float",
        12.0,
        0,
        200,
        unit="m",
        help="crossing ring radius",
        doc="""
        # Meaning
        Drawing only: the radius of the ring at a node where routes cross.

        # Calculation
        SVG r in m, stroke mark / 4, scaling with zoom.

        # Example
        12 m at 2 m/px is a 12 px wide ring on the phone.
        """,
    ),
)

CROSS_COLOR = "#d62728"
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

type Step = tuple[int, bool]  # edge, runs a to b


@dataclass(frozen=True)
class Walk:
    pattern_id: str
    route_id: str
    steps: list[Step]


@dataclass(frozen=True)
class Crossing:
    node: int
    e1: int
    e2: int
    r1: str
    r2: str


@dataclass(frozen=True)
class Ordered:
    matched: Matched
    order: dict[int, list[str]]  # edge -> route ids left to right facing a to b
    crossings: list[Crossing]
    cycles: list[int]  # edges where a cycle was broken
    conflicts: list[tuple[int, str, str]]  # edge, route pair whose votes cancel
    ties: int  # pairs on an edge whose votes were all 0


def walks(raw: Raw, data: Matched) -> list[Walk]:
    out = []
    for p in raw.patterns:
        for run in data.matches[p.id].runs:
            steps: list[Step] = []
            for pc in run:
                if abs(pc.s1 - pc.s0) < 1e-6:
                    continue
                st = (pc.edge, pc.s1 > pc.s0)
                if steps and steps[-1] == (st[0], not st[1]):
                    # Out and back on one edge: a U-turn into a stub, dropped.
                    steps.pop()
                elif not steps or steps[-1] != st:
                    steps.append(st)
            if steps:
                out.append(Walk(p.id, p.route_id, steps))
    return out


def turn(a: Xy, b: Xy) -> float:
    """Signed angle from direction a to b, left positive (y down)."""
    return math.atan2(-(a[0] * b[1] - a[1] * b[0]), a[0] * b[0] + a[1] * b[1])


def end_dir(e: Edge, at_a: bool, reach: float) -> Xy:
    """Direction leaving the node along the edge, to the point reach away."""
    pts = e.line if at_a else e.line[::-1]
    x0, y0 = pts[0]
    far = pts[-1]
    run = 0.0
    for p, q in pairwise(pts):
        run += math.dist(p, q)
        if run >= reach:
            far = q
            break
    dx, dy = far[0] - x0, far[1] - y0
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def out_dir(edges: dict[int, Edge], st: Step, reach: float) -> Xy:
    """Direction of travel leaving the step's tail."""
    return end_dir(edges[st[0]], st[1], reach)


def in_dir(edges: dict[int, Edge], st: Step, reach: float) -> Xy:
    """Direction of travel arriving at the step's head."""
    x, y = end_dir(edges[st[0]], not st[1], reach)
    return -x, -y


def flip(steps: list[Step]) -> list[Step]:
    return [(k, not f) for k, f in reversed(steps)]


def shared(a: list[Step], ia: int, b: list[Step], ib: int) -> tuple[int, int]:
    """First and last index in a of the steps a and b share around a[ia]."""
    x, y = ia, ib
    while x > 0 and y > 0 and a[x - 1] == b[y - 1]:
        x, y = x - 1, y - 1
    lo = x
    x, y = ia, ib
    while x + 1 < len(a) and y + 1 < len(b) and a[x + 1] == b[y + 1]:
        x, y = x + 1, y + 1
    return lo, x


def decide(
    edges: dict[int, Edge],
    a: list[Step],
    ia: int,
    b: list[Step],
    ib: int,
    reach: float,
    tie: float,
) -> int:
    """+1 if walk a is left of walk b at their shared steps a[ia] == b[ib],
    -1 if right, 0 if they never part."""

    def turns(d: Xy, sa: Step, sb: Step) -> tuple[float, float]:
        ta = turn(d, out_dir(edges, sa, reach))
        tb = turn(d, out_dir(edges, sb, reach))
        if abs(ta - tb) < math.radians(tie):
            ta = turn(d, out_dir(edges, sa, math.inf))
            tb = turn(d, out_dir(edges, sb, math.inf))
        return ta, tb

    lo, hi = shared(a, ia, b, ib)
    x, y = hi, ib + hi - ia
    if x + 1 < len(a) and y + 1 < len(b):
        ta, tb = turns(in_dir(edges, a[x], reach), a[x + 1], b[y + 1])
        if ta != tb:
            return 1 if ta > tb else -1
    x, y = lo, ib + lo - ia
    if x > 0 and y > 0:
        # Travelling backward, the walk turning more left is on the right.
        ta, tb = turns(
            in_dir(edges, (a[x][0], not a[x][1]), reach),
            (a[x - 1][0], not a[x - 1][1]),
            (b[y - 1][0], not b[y - 1][1]),
        )
        if ta != tb:
            return -1 if ta > tb else 1
    return 0


def tail(edges: dict[int, Edge], st: Step) -> int:
    e = edges[st[0]]
    return e.a if st[1] else e.b


def head(edges: dict[int, Edge], st: Step) -> int:
    e = edges[st[0]]
    return e.b if st[1] else e.a


# Per edge: route -> (pattern id, runs a to b, walk, index of the edge in it,
# walk reversed).
type On = dict[str, list[tuple[str, bool, list[Step], int, list[Step]]]]


def on_edges(ws: list[Walk]) -> dict[int, On]:
    out: dict[int, On] = defaultdict(lambda: defaultdict(list))
    for w in ws:
        back = flip(w.steps)
        seen = set()
        for j, (k, f) in enumerate(w.steps):
            if k in seen:
                continue
            seen.add(k)
            out[k][w.route_id].append((w.pattern_id, f, w.steps, j, back))
    return out


def order_edge(
    edges: dict[int, Edge], on: On, reach: float, tie: float
) -> tuple[list[str], bool, list[tuple[str, str]], int]:
    """Routes left to right facing a to b, whether a cycle was broken, pairs
    whose votes cancelled, and the number of pairs whose votes were all 0."""
    routes = sorted(on)
    left: dict[str, set[str]] = defaultdict(set)  # route: routes left of it
    conflicts, ties = [], 0

    def aligned(a: tuple, b: tuple) -> tuple[list[Step], int, list[Step], int, int]:
        """Walk a in its own direction, b turned to run with it, and the sign
        turning left of a's travel into left facing a to b."""
        _, fa, wa, ia, _ = a
        _, fb, wb, ib, back = b
        if fa != fb:
            wb, ib = back, len(wb) - 1 - ib
        return wa, ia, wb, ib, 1 if fa else -1

    for ra, rb in combinations(routes, 2):
        votes: dict[bool, list[int]] = {True: [], False: []}
        for a in on[ra]:
            for b in on[rb]:
                wa, ia, wb, ib, sign = aligned(a, b)
                v = sign * decide(edges, wa, ia, wb, ib, reach, tie)
                votes[a[1] == b[1]].append(v)
        vote = sum(votes[True])
        if vote == 0 and any(votes[True]):
            conflicts.append((ra, rb))
        elif vote == 0:
            vote = sum(votes[False])
        if vote == 0:
            ties += 1
            wa, ia, wb, ib, sign = aligned(min(on[ra]), min(on[rb]))
            lo, hi = shared(wa, ia, wb, ib)
            # Facing from the stretch end with the smaller node id, ra is left.
            vote = sign * (-1 if tail(edges, wa[lo]) > head(edges, wa[hi]) else 1)
        if vote > 0:
            left[rb].add(ra)
        else:
            left[ra].add(rb)
    out: list[str] = []
    rest = set(routes)
    cycle = False
    while rest:
        ready = [r for r in rest if not (left[r] & rest)]
        if ready:
            r = min(ready)
        else:
            r = min(rest, key=lambda q: (len(left[q] & rest), q))
            cycle = True
        out.append(r)
        rest.remove(r)
    return out, cycle, conflicts, ties


def crossings(
    edges: dict[int, Edge], order: dict[int, list[str]], ws: list[Walk]
) -> list[Crossing]:
    """Route pairs whose order seen in travel direction flips at a node, over
    every pair of edges both routes take in a row."""

    def left(r: str, st: Step) -> float:
        o = order[st[0]]
        pos = (len(o) - 1) / 2 - o.index(r)
        return pos if st[1] else -pos

    seen: dict[tuple[int, int, int], dict[str, tuple[float, float]]] = defaultdict(dict)
    for w in ws:
        for s1, s2 in pairwise(w.steps):
            if s1[0] == s2[0]:
                continue
            node = head(edges, s1)
            l1, l2 = left(w.route_id, s1), left(w.route_id, s2)
            if s1[0] < s2[0]:
                seen[(s1[0], s2[0], node)][w.route_id] = (l1, l2)
            else:
                seen[(s2[0], s1[0], node)][w.route_id] = (-l2, -l1)
    out = []
    for (e1, e2, node), by_route in sorted(seen.items()):
        for (r1, (a1, a2)), (r2, (b1, b2)) in combinations(sorted(by_route.items()), 2):
            if (a1 - b1) * (a2 - b2) < 0:
                out.append(Crossing(node, e1, e2, r1, r2))
    return out


def compass(e: Edge) -> str:
    (ax, ay), (bx, by) = e.line[0], e.line[-1]
    bearing = math.degrees(math.atan2(bx - ax, ay - by)) % 360
    return COMPASS[round(bearing / 45) % 8]


def lanes_panel(raw: Raw, data: Ordered, params: dict, names: dict[str, str]) -> str:
    m = data.matched
    net, sk = m.net, m.skeleton
    w, pitch = params["width"], params["width"] + params["gap"]
    color = colors(sorted({p.route_id for p in raw.patterns}))
    parts = [
        skeleton_layer(sk, 1.0, 0.5),
        f'<g fill="none" stroke-width="{w}" stroke-linecap="butt"'
        ' stroke-linejoin="round">',
    ]
    spans = coverage(raw, m.matches)
    for edge, routes in data.order.items():
        e = sk.edges[edge]
        n = len(routes)
        listed = ", ".join(names[r] for r in routes)
        for i, r in enumerate(routes):
            by = ((n - 1) / 2 - i) * pitch
            tip = (
                f"{names[r]}: edge {edge} slot {i + 1} of {n};"
                f" heading {compass(e)}: {listed}"
            )
            for lo, hi in spans[edge][r]:
                if hi - lo < 1e-6:
                    continue
                line = offset(simplify(substring(net, edge, lo, hi), sk.grid.res), by)
                parts.append(
                    f'<path data-id="r:{escape(r)}" data-tip="{escape(tip)}"'
                    f' stroke="{color[r]}" d="{path_d(tuple(line))}"/>'
                )
    parts.append(
        f'</g><g fill="none" stroke="{CROSS_COLOR}"'
        f' stroke-width="{params["mark"] / 4:.2f}">'
    )
    at: dict[int, list[Crossing]] = defaultdict(list)
    for c in data.crossings:
        at[c.node].append(c)
    for node, cs in at.items():
        x, y = sk.nodes[node].xy
        tip = f"node {node}: " + "; ".join(
            f"{names[c.r1]} x {names[c.r2]} (edges {c.e1}, {c.e2})" for c in cs
        )
        parts.append(
            f'<circle data-id="x:{node}" data-tip="{escape(tip)}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{params["mark"]}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def keys() -> dict[str, list[Key]]:
    return {
        "lanes": [
            Key(
                line_swatch("#c0392b", 4),
                "route",
                "a route on the edges its patterns are matched onto, in its own"
                " color; routes on an edge sit side by side in their order",
            ),
            Key(
                dot_swatch("none", CROSS_COLOR, 2),
                "crossing",
                "a node where two routes taking the same two edges swap sides",
            ),
            Key(line_swatch("#999", 1, opacity=0.5), "skeleton edge"),
        ]
    }


def issues(raw: Raw, data: Ordered, names: dict[str, str]) -> list[Issue]:
    sk = data.matched.skeleton
    out = []
    for c in data.crossings:
        x, y = sk.nodes[c.node].xy
        out.append(
            Issue(
                "crossing",
                f"{names[c.r1]} x {names[c.r2]} at node {c.node}"
                f" (edges {c.e1}, {c.e2})",
                f"x:{c.node}",
                (x - 60, y - 60, x + 60, y + 60),
            )
        )
    for edge in data.cycles:
        out.append(
            Issue(
                "cycle",
                f"edge {edge}: cycle broken in "
                + ", ".join(names[r] for r in data.order[edge]),
                None,
                bounds(sk.edges[edge].line),
            )
        )
    for edge, ra, rb in data.conflicts:
        out.append(
            Issue(
                "conflict",
                f"edge {edge}: {names[ra]} and {names[rb]} votes cancel",
                f"r:{ra}",
                bounds(sk.edges[edge].line),
            )
        )
    return out


def run(params: dict, raw: Raw, match: Matched) -> Result:
    ms = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t) * 1000)
        t = now

    edges = match.skeleton.edges
    ws = walks(raw, match)
    order, cycles, conflicts, ties = {}, [], [], 0
    for edge, on in sorted(on_edges(ws).items()):
        o, cycle, cs, n = order_edge(edges, on, params["reach"], params["tie"])
        order[edge] = o
        if cycle:
            cycles.append(edge)
        conflicts += [(edge, ra, rb) for ra, rb in cs]
        ties += n
    lap("order")
    data = Ordered(match, order, crossings(edges, order, ws), cycles, conflicts, ties)
    lap("crossings")
    names = {p.route_id: p.name for p in raw.patterns}
    panels = {"lanes": lanes_panel(raw, data, params, names)}
    lap("draw")
    pairs = sum(len(o) * (len(o) - 1) // 2 for o in order.values())
    stats = {
        "walks": len(ws),
        "edges with routes": len(order),
        "edges with 2+ routes": sum(1 for o in order.values() if len(o) > 1),
        "route pairs on edges": pairs,
        "pairs tied": ties,
        "pairs in conflict": len(conflicts),
        "cycles": len(cycles),
        "crossings": len(data.crossings),
    } | ms
    return Result(panels, stats, issues(raw, data, names), data, key=keys())


STAGE = Stage("order", PARAMS, ("raw", "match"), run, __doc__)
