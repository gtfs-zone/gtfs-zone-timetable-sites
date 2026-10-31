"""Stage `graph_preview` (branch graph): a rough map drawn from graph_skel.

# Meaning
A throwaway look at where the graph branch leads: graph_skel's graph with
short edges contracted, each route drawn as a line in its slot along
straight edges, joined at nodes by plain miters. Not the agreed style (no
arcs, rings, transfers or caps); compare it with nocut_map/final.

# Calculation
- Contract: edges under `snap` m and stop nodes under `walk` m apart,
  shortest first, merge their two nodes when the merged node lies within
  that distance of every member. A merged node sits
  at the mean of its junctions, or of its stops when it has none. Edges are
  remapped onto merged nodes; self loops are dropped, edges joining the
  same two nodes are one.
- Stations: then each stop node, busiest first, takes the nodes within
  `station` x its bundle width, and the far ends of edges from them
  shorter than that, keeping only nodes whose routes all touch the
  station's stops; one node at the mean of its stops.
- Slots: on each edge, routes left to right facing a to b by stage
  order's rule (divergence comparator, votes, tie rule, topological sort)
  on the contracted graph's walks, edges straight so a direction is the
  whole edge. A route's offset is (slot - (n - 1) / 2) x pitch, pitch =
  style.width + style.casing.
- Crossings: route pairs whose order flips at a node between two edges
  both take in a row (`crossing` issue), also counted for one global rank
  (total trips in the bbox, most first, then name) to compare.
- Lines: each pattern walk, out-and-backs on one edge dropped, is a
  polyline through its nodes, split where the route has no slot; at an inner
  node the two offset segments meet at their lines' intersection, or at
  the mean of their ends when that is over 3 pitch from the node.
- Casing: every line is first drawn white, width + 2 x casing wide.
- Stops: a white dot with a dark border on each line's join at a node
  holding stops.

# Example
Routes 1 and 47 sharing an edge, 1 turning left where they part: 1 in
slot 0, 47 in slot 1, 11 m apart at width 10, casing 1.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from itertools import combinations, pairwise

from markupsafe import escape

from sandbox.maps import skeleton
from sandbox.maps.geo import Xy
from sandbox.maps.graph import Edge, Graph, Node
from sandbox.maps.match import colors
from sandbox.maps.order import Step, Walk, crossings, on_edges, order_edge
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

PARAMS = (
    Param(
        "snap",
        "float",
        30.0,
        0,
        200,
        unit="m",
        help="edges shorter than this are contracted into one node",
        doc="""
        # Meaning
        Stops close to a junction move onto it, and junctions close to
        each other become one, so no edge is too short to draw.

        # Calculation
        - Edges under snap, shortest first: their two nodes merge when
          the merged position is within snap of every member.
        - The merged node sits at the mean of its junctions, else of its
          stops.

        # Example
        At 30, a stop 16 m from junction j36 moves onto j36; a 7 m edge
        between j38 and j39 makes one junction at their mean.
        """,
    ),
    Param(
        "walk",
        "float",
        50.0,
        0,
        300,
        unit="m",
        help="stop nodes closer than this merge, edge or not",
        doc="""
        # Meaning
        Stops a short walk apart become one node, so a change between
        their routes is drawn as one stop, or a junction transfer.

        # Calculation
        - Pairs of nodes holding stops under walk apart join snap's
          edges as candidates, all shortest first; a pair merges when
          the merged position is within walk of every member.
        - No edge needed: stops on different streets merge too.

        # Example
        At 50, Washington St @ E Berkeley St and E Berkeley St @
        Washington St, on two streets of one corner, are one node.
        """,
    ),
    Param(
        "station",
        "float",
        1.0,
        0,
        3,
        help="a stop node takes in nodes within this x its bundle width",
        doc="""
        # Meaning
        A big stop is one station node: its bays, platforms and the
        junctions of the loops between them merge, so the map shows which
        lines stop there and where they come from, not the streets inside.

        # Calculation
        - After snap and walk, stop nodes busiest first (most routes):
          each takes every node not yet taken within r = station x routes
          x pitch (its bundle's width), and the far node of any edge from
          one of them shorter than r.
        - A node stays in only when every route through it is on one of
          the station's stop nodes, so a line passing by is not pulled in.
        - The station node sits at the mean of its stops. 0 turns it off.

        # Example
        Ruggles (13 routes, r 143 m): the arrival and departure platforms
        76 m apart and the busway loop's junctions are one node.
        """,
    ),
)

STOP = "#333"


def contract(g: Graph, snap: float, walk: float) -> tuple[Graph, dict[str, str]]:
    """g with edges under snap and stop nodes under walk apart contracted,
    and each old node's new id."""
    root = {n: n for n in g.nodes}
    members = {n: [n] for n in g.nodes}

    def find(n: str) -> str:
        while root[n] != n:
            root[n] = root[root[n]]
            n = root[n]
        return n

    def place(ids: list[str]) -> Xy:
        js = [g.nodes[i].p for i in ids if not g.nodes[i].stops] or [
            g.nodes[i].p for i in ids
        ]
        return sum(x for x, _ in js) / len(js), sum(y for _, y in js) / len(js)

    def dist(a: str, b: str) -> float:
        return math.dist(g.nodes[a].p, g.nodes[b].p)

    # (distance, a, b, limit): short edges, then stop node pairs, shortest first
    pairs = [(dist(e.a, e.b), e.a, e.b, snap) for e in g.edges.values()]
    pairs = [c for c in pairs if c[0] < snap]
    stops = sorted(n for n, v in g.nodes.items() if v.stops)
    pairs += [
        (d, a, b, walk)
        for a, b in combinations(stops, 2)
        if (d := dist(a, b)) < walk
    ]
    for _, ea, eb, limit in sorted(pairs):
        a, b = find(ea), find(eb)
        if a == b:
            continue
        ids = members[a] + members[b]
        p = place(ids)
        if all(math.dist(p, g.nodes[i].p) <= limit for i in ids):
            root[b] = a
            members[a] = ids
            del members[b]

    return merged(g, list(members.values()), place)


def merged(
    g: Graph, groups: list[list[str]], place: Callable[[list[str]], Xy]
) -> tuple[Graph, dict[str, str]]:
    """g with each group of nodes one node at place(group), and each old
    node's new id. Edges are remapped onto merged nodes; self loops are
    dropped, edges joining the same two nodes are one."""
    nodes: dict[str, Node] = {}
    new: dict[str, str] = {}
    for ids in groups:
        stops = tuple(s for i in ids for s in g.nodes[i].stops)
        nid = min(ids, key=lambda i: (not i.startswith("j"), i))
        nodes[nid] = Node(nid, place(ids), stops)
        new |= dict.fromkeys(ids, nid)
    edges: dict[tuple[str, str], Edge] = {}
    for e in g.edges.values():
        a, b = new[e.a], new[e.b]
        if a == b:
            continue
        key = (min(a, b), max(a, b))
        out = edges.setdefault(key, Edge(*key))
        out.routes |= e.routes
        out.patterns |= e.patterns
        out.trips = max(out.trips, e.trips)
    for e in edges.values():
        nodes[e.a].routes |= e.routes
        nodes[e.b].routes |= e.routes
    nodes = {n: v for n, v in nodes.items() if v.routes}
    walks = {}
    for pid, runs in g.walks.items():
        out_runs = []
        for run in runs:
            seq: list[str] = []
            for n in run:
                if not seq or seq[-1] != new[n]:
                    seq.append(new[n])
            if len(seq) > 1:
                out_runs.append(seq)
        walks[pid] = out_runs
    return Graph(nodes, edges, walks), new


def stations(g: Graph, k: float, pitch: float) -> Graph:
    """g with each stop node and the nodes around it one station node."""
    if not k:
        return g
    order = sorted(
        (n for n, v in g.nodes.items() if v.stops),
        key=lambda n: (-len(g.nodes[n].routes), n),
    )
    taken: dict[str, str] = {}
    groups: dict[str, list[str]] = {}
    for s in order:
        if s in taken:
            continue
        r = k * len(g.nodes[s].routes) * pitch
        p = g.nodes[s].p
        ids = [
            n for n, v in g.nodes.items() if n not in taken and math.dist(v.p, p) <= r
        ]
        # an edge from a member shorter than r pulls its far node in
        near: dict[str, tuple[float, str]] = {}
        for e in g.edges.values():
            for x, y in ((e.a, e.b), (e.b, e.a)):
                d = math.dist(g.nodes[x].p, g.nodes[y].p)
                if y in ids and x not in ids and x not in taken and d < r:
                    near[x] = min(near.get(x, (d, x)), (d, x))
        ids += sorted(near)
        # only nodes whose routes all touch one of the station's stops
        stopping = set().union(*(g.nodes[n].routes for n in ids if g.nodes[n].stops))
        ids = [n for n in ids if g.nodes[n].routes <= stopping]
        groups[s] = ids
        taken |= dict.fromkeys(ids, s)
    groups |= {n: [n] for n in g.nodes if n not in taken}

    def place(ids: list[str]) -> Xy:
        ps = [g.nodes[i].p for i in ids if g.nodes[i].stops] or [
            g.nodes[i].p for i in ids
        ]
        return sum(x for x, _ in ps) / len(ps), sum(y for _, y in ps) / len(ps)

    return merged(g, list(groups.values()), place)[0]


type EdgeKey = tuple[str, str]


def as_skeleton(g: Graph) -> tuple[dict[int, skeleton.Edge], dict[EdgeKey, int]]:
    """g's edges as straight skeleton edges with int ids, for order.py."""
    nid = {n: k for k, n in enumerate(sorted(g.nodes))}
    eid = {key: k for k, key in enumerate(sorted(g.edges))}
    edges = {
        k: skeleton.Edge(
            k, nid[key[0]], nid[key[1]], [g.nodes[key[0]].p, g.nodes[key[1]].p], 0
        )
        for key, k in eid.items()
    }
    return edges, eid


def graph_walks(g: Graph, eid: dict[EdgeKey, int], names: dict[str, str]) -> list[Walk]:
    """Each pattern run as order.py steps, out-and-backs on one edge dropped."""
    out = []
    for pid, runs in sorted(g.walks.items()):
        for seq in runs:
            steps: list[Step] = []
            for a, b in pairwise(seq):
                key = (min(a, b), max(a, b))
                if key not in eid:
                    continue
                st = (eid[key], a == key[0])
                if steps and steps[-1] == (st[0], not st[1]):
                    steps.pop()
                elif not steps or steps[-1] != st:
                    steps.append(st)
            if steps:
                out.append(Walk(pid, names[pid], steps))
    return out


def slot_order(
    g: Graph, raw: Raw
) -> tuple[dict[int, skeleton.Edge], dict[EdgeKey, int], list[Walk], dict, list[int]]:
    """order.py's slots per edge of g from its walks, and the edges whose
    order broke a cycle."""
    edges, eid = as_skeleton(g)
    ws = graph_walks(g, eid, {p.id: p.name for p in raw.patterns})
    slots, cycles = {}, []
    for k, on in sorted(on_edges(ws).items()):
        # Straight edges: the whole edge is the direction, no ties to rejudge.
        o, cycle, _, _ = order_edge(edges, on, math.inf, 0.0)
        slots[k] = o
        if cycle:
            cycles.append(k)
    return edges, eid, ws, slots, cycles


def order_issues(
    g: Graph, eid: dict[EdgeKey, int], slots: dict, cycles: list[int], crossed: list
) -> list[Issue]:
    """`crossing` and `cycle` issues of a slot order on g."""
    nodes = sorted(g.nodes)
    by_eid = dict(zip(eid.values(), eid, strict=True))
    issues = []
    for c in crossed:
        n = nodes[c.node]
        x, y = g.nodes[n].p
        issues.append(
            Issue(
                "crossing",
                f"{c.r1} x {c.r2} at node {n}"
                f" ({'-'.join(by_eid[c.e1])}, {'-'.join(by_eid[c.e2])})",
                f"n:{n}",
                (x - 60, y - 60, x + 60, y + 60),
            )
        )
    for k in cycles:
        a, b = by_eid[k]
        (x1, y1), (x2, y2) = g.nodes[a].p, g.nodes[b].p
        issues.append(
            Issue(
                "cycle",
                f"edge {a}-{b}: cycle broken in {', '.join(slots[k])}",
                None,
                (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
            )
        )
    return issues


def offsets(order: dict[EdgeKey, list[str]], pitch: float) -> dict:
    """(edge key, route) -> offset, slot 0 leftmost facing a to b."""
    out = {}
    for key, routes in order.items():
        n = len(routes)
        for k, r in enumerate(routes):
            out[(key, r)] = (k - (n - 1) / 2) * pitch
    return out


def side(g: Graph, a: str, b: str, off: float) -> tuple[Xy, Xy]:
    """The segment a to b moved off m to the left of the edge's a to b."""
    key = (min(a, b), max(a, b))
    pa, pb = g.nodes[key[0]].p, g.nodes[key[1]].p
    d = math.dist(pa, pb) or 1.0
    nx, ny = (pa[1] - pb[1]) / d, (pb[0] - pa[0]) / d
    p, q = g.nodes[a].p, g.nodes[b].p
    return (p[0] + nx * off, p[1] + ny * off), (q[0] + nx * off, q[1] + ny * off)


def meet(s1: tuple[Xy, Xy], s2: tuple[Xy, Xy], node: Xy, limit: float) -> Xy:
    """Where segment lines s1 (into the node) and s2 (out of it) cross,
    else the mean of s1's end and s2's start."""
    (a, b), (c, d) = s1, s2
    rx, ry = b[0] - a[0], b[1] - a[1]
    qx, qy = d[0] - c[0], d[1] - c[1]
    den = rx * qy - ry * qx
    if abs(den) > 1e-9:
        t = ((c[0] - a[0]) * qy - (c[1] - a[1]) * qx) / den
        p = (a[0] + rx * t, a[1] + ry * t)
        if math.dist(p, node) <= limit:
            return p
    return (b[0] + c[0]) / 2, (b[1] + c[1]) / 2


def line(g: Graph, seq: list[str], route: str, off: dict, limit: float) -> list[Xy]:
    segs = [
        side(g, a, b, off[((min(a, b), max(a, b)), route)]) for a, b in pairwise(seq)
    ]
    pts = [segs[0][0]]
    for (s1, s2), n in zip(pairwise(segs), seq[1:-1], strict=True):
        pts.append(meet(s1, s2, g.nodes[n].p, limit))
    pts.append(segs[-1][1])
    return pts


def pieces(seq: list[str], route: str, off: dict) -> list[list[str]]:
    """The run with out-and-backs on one edge dropped (as `graph_walks`),
    split at any edge where the route has no slot."""
    flat: list[str] = []
    for n in seq:
        if len(flat) > 1 and flat[-2] == n:
            flat.pop()
        elif not flat or flat[-1] != n:
            flat.append(n)
    out = [[flat[0]]]
    for a, b in pairwise(flat):
        if ((min(a, b), max(a, b)), route) in off:
            out[-1].append(b)
        else:
            out.append([b])
    return [p for p in out if len(p) > 1]


def d(pts: list[Xy]) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def run(params: dict, raw: Raw, graph_skel: Graph, style: Styled) -> Result:
    sp = style.params
    width, casing = sp["width"], sp["casing"]
    pitch = width + casing
    g, _ = contract(graph_skel, params["snap"], params["walk"])
    g = stations(g, params["station"], pitch)
    by_id = {p.id: p for p in raw.patterns}
    trips: Counter[str] = Counter()
    for pid, runs in g.walks.items():
        if runs:
            trips[by_id[pid].name] += by_id[pid].trips
    rank = {r: k for k, r in enumerate(sorted(trips, key=lambda r: (-trips[r], r)))}
    for e in g.edges.values():
        for r in e.routes:
            rank.setdefault(r, len(rank))
    edges, eid, ws, slots, cycles = slot_order(g, raw)
    by_eid = dict(zip(eid.values(), eid, strict=True))
    crossed = crossings(edges, slots, ws)
    ranked = {k: sorted(o, key=lambda r: rank[r]) for k, o in slots.items()}
    off = offsets({by_eid[k]: o for k, o in slots.items()}, pitch)
    color_of = colors(sorted({p.route_id for p in raw.patterns}))
    color = {p.name: color_of[p.route_id] for p in raw.patterns}

    paths: dict[str, list[list[Xy]]] = defaultdict(list)
    stop_dots: list[tuple[Xy, str]] = []
    seen = set()
    for pid, runs in sorted(g.walks.items()):
        route = by_id[pid].name
        for run_ in runs:
            for seq in pieces(run_, route, off):
                key = (route, tuple(sorted([tuple(seq), tuple(reversed(seq))])[0]))
                if key in seen:
                    continue
                seen.add(key)
                pts = line(g, seq, route, off, 3 * pitch)
                paths[route].append(pts)
                for n, p in zip(seq, pts, strict=True):
                    if g.nodes[n].stops:
                        stop_dots.append((p, n))

    order = sorted(paths, key=lambda r: -rank[r])
    parts = [
        f'<g fill="none" stroke-linejoin="round" stroke-linecap="round">'
        f'<g stroke="#fff" stroke-width="{width + 2 * casing}">'
    ]
    for r in order:
        parts += [f'<path d="{d(pts)}"/>' for pts in paths[r]]
    parts.append(f'</g><g stroke-width="{width}">')
    for r in order:
        tip = escape(f"route {r}")
        parts += [
            f'<path data-id="r:{escape(r)}" data-tip="{tip}" stroke="{color[r]}"'
            f' d="{d(pts)}"/>'
            for pts in paths[r]
        ]
    parts.append(f'</g></g><g fill="#fff" stroke="{STOP}" stroke-width="{casing}">')
    for (x, y), n in sorted(set(stop_dots)):
        tip = escape(f"{n}: stops {', '.join(g.nodes[n].stops)}")
        parts.append(
            f'<circle data-id="n:{escape(n)}" data-tip="{tip}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{width * 0.3:.1f}"/>'
        )
    parts.append("</g>")

    stats = {
        "nodes": len(g.nodes),
        "nodes merged away": len(graph_skel.nodes) - len(g.nodes),
        "edges": len(g.edges),
        "routes drawn": len(paths),
        "widest edge": max((len(e.routes) for e in g.edges.values()), default=0),
        "cycles": len(cycles),
        "crossings": len(crossed),
        "crossings global rank": len(crossings(edges, ranked, ws)),
    }
    issues = order_issues(g, eid, slots, cycles, crossed)
    key = [
        Key(
            line_swatch(color[order[-1]] if order else "#888", 4),
            "route",
            "one route in its slot along straight edges, miter joins at nodes",
        ),
        Key(dot_swatch("#fff", STOP), "stop", "a line at a node holding stops"),
    ]
    return Result(
        {"preview": "".join(parts)},
        stats,
        issues,
        g,
        raw.frame,
        key={"preview": key},
    )


STAGE = Stage(
    "graph_preview",
    PARAMS,
    ("raw", "graph_skel", "style"),
    run,
    __doc__,
    branch="graph",
)
