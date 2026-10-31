"""The left-to-right order of the routes on each edge (graph_contract's
`slot_order` runs it on the contracted graph's walks).

A walk is a pattern's run as steps (edge, runs a to b), an out-and-back on
one edge (a U-turn into a stub) removed. For each pair of routes on an edge,
every walk of one is compared with every walk of the other that also takes
the edge, the second turned to run with the first (divergence comparator,
Pupyrev et al.): from the edge, follow the steps both walks share forward,
in the first walk's direction of travel, until they part; the walk turning
more to the left there is on the left. If they never part forward, follow
them backward; there the walk turning more to the left is on the right. Each
comparison votes +1 (first route left facing a to b), -1 or 0 (never part).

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
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, pairwise

from sandbox.maps.geo import Xy
from sandbox.maps.skeleton import Edge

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
