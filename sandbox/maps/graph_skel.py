"""Stage `graph_skel`: the skeleton as a graph of junctions and stops,
straight edges.

# Meaning
The topology of the network from the shapes: the skeleton graph with
every stop on it as a node. Edges are
straight between consecutive nodes, at their real positions; nothing is
moved yet. The same style rules as graph.py's are measured as issues.

# Calculation
- From stage match: every pattern's matched runs on stage skeleton's
  graph and each stop's snap; a pair group shares one snap.
- Nodes: the skeleton's junctions and ends (id `j<n>`), and each snap (id
  the first stop id at it). A snap at a skeleton edge's end (within 1 mm)
  is not a node of its own: its stops are on that junction or end.
- Edges: each skeleton edge cut at the snaps on it; a piece carries the
  routes whose matched runs cover its middle. Pieces with no route are
  dropped, and so are nodes left without an edge. A piece is kept when
  either end is inside raw.box. Pieces joining the same two nodes are one
  edge; a piece from a node to itself is dropped (`loops` stat).
- Walks: each pattern's matched runs as the node sequences they pass,
  split where a step leaves the graph. A run passes a piece when it
  covers the piece's middle, the same test as the edges' routes.
- Issues and panel as graph.py's, with junctions as small dark dots.

# Example
Routes 1 and SL5 share Washington St with different stops: here they share
the skeleton edge along it, so their stops are nodes of one chain instead
of two parallel chains.
"""

from collections import defaultdict
from itertools import pairwise

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import graph as plain
from sandbox.maps.graph import Edge, Graph, Node
from sandbox.maps.match import Matched, Net
from sandbox.maps.raw import Raw
from sandbox.maps.skeleton import (
    Skeleton,
)
from sandbox.maps.stages import Key, Result, Stage, dot_swatch, line_swatch

END = 1e-3  # m: a snap this close to an edge end is at that end


def build(raw: Raw, m: Matched) -> tuple[Graph, int]:
    """The junction and stop graph, and how many self loops were dropped."""
    sk, net, matches, snaps = m.skeleton, m.net, m.matches, m.stops

    # Per skeleton edge: each route's covered s intervals, and its trips.
    cover: dict[int, list[tuple[float, float, str, str, int]]] = defaultdict(list)
    for p in raw.patterns:
        for run in matches[p.id].runs:
            for pc in run:
                lo, hi = sorted((pc.s0, pc.s1))
                cover[pc.edge].append((lo, hi, p.name, p.id, p.trips))

    # Stop nodes per skeleton edge, by snap.
    at: dict[tuple[int, float], list[str]] = defaultdict(list)
    for stop, snap in snaps.items():
        at[(snap.edge, round(snap.s, 3))].append(stop)
    on_edge: dict[int, list[tuple[float, str]]] = defaultdict(list)
    nodes: dict[str, Node] = {}
    at_end: dict[str, list[str]] = defaultdict(list)
    for (edge, s), stops in at.items():
        e = sk.edges[edge]
        # a snap at an edge end is on that end's junction
        if s <= END:
            at_end[f"j{e.a}"] += stops
            continue
        if s >= net.length[edge] - END:
            at_end[f"j{e.b}"] += stops
            continue
        nid = min(stops)
        nodes[nid] = Node(nid, snaps[nid].xy, tuple(sorted(stops)))
        on_edge[edge].append((s, nid))

    x0, y0, x1, y1 = raw.box

    def inside(n: str) -> bool:
        x, y = nodes[n].p
        return x0 <= x <= x1 and y0 <= y <= y1

    for n in sk.nodes.values():
        j = f"j{n.id}"
        nodes[j] = Node(j, n.xy, tuple(sorted(at_end[j])))
    edges: dict[tuple[str, str], Edge] = {}
    loops = 0
    for e in sk.edges.values():
        cuts = [(0.0, f"j{e.a}"), *sorted(on_edge[e.id]), (net.length[e.id], f"j{e.b}")]
        for (s0, a), (s1, b) in pairwise(cuts):
            mid = (s0 + s1) / 2
            on = [c for c in cover[e.id] if c[0] <= mid <= c[1]]
            if not on or not (inside(a) or inside(b)):
                continue
            if a == b:
                loops += 1
                continue
            key = (min(a, b), max(a, b))
            edge = edges.setdefault(key, Edge(*key))
            for _, _, name, pid, trips in on:
                edge.routes.add(name)
                if pid not in edge.patterns:
                    edge.patterns.add(pid)
                    edge.trips += trips
    used = {n for k in edges for n in k}
    nodes = {n: v for n, v in nodes.items() if n in used}
    for e in edges.values():
        nodes[e.a].routes |= e.routes
        nodes[e.b].routes |= e.routes
    walks = {
        p.id: walk(matches[p.id].runs, sk, net, on_edge, edges) for p in raw.patterns
    }
    return Graph(nodes, edges, walks), loops


def walk(
    runs: list, sk: Skeleton, net: Net, on_edge: dict, edges: dict
) -> list[list[str]]:
    """A pattern's matched runs as node sequences, split where a step is not
    an edge of the graph (outside the bbox)."""
    out: list[list[str]] = []
    for run in runs:
        seq: list[str] = []
        for pc in run:
            e = sk.edges[pc.edge]
            cuts = [
                (0.0, f"j{e.a}"),
                *sorted(on_edge[pc.edge]),
                (net.length[pc.edge], f"j{e.b}"),
            ]
            lo, hi = sorted((pc.s0, pc.s1))
            # the pieces whose middle the run covers, as build's edges
            hit: list[str] = []
            for (s0, a), (s1, b) in pairwise(cuts):
                if lo <= (s0 + s1) / 2 <= hi:
                    if not hit or hit[-1] != a:
                        hit.append(a)
                    hit.append(b)
            if pc.s1 < pc.s0:
                hit.reverse()
            for n in hit:
                if not seq or seq[-1] != n:
                    seq.append(n)
        part: list[str] = []
        for a, b in pairwise(seq):
            if (min(a, b), max(a, b)) in edges:
                part = part or [a]
                part.append(b)
            elif part:
                out.append(part)
                part = []
        if part:
            out.append(part)
    return out


def run(params: dict, feed: Feed, raw: Raw, match: Matched) -> Result:
    g, loops = build(raw, match)
    issues = plain.measure(g, params)
    flagged = {i.target for i in issues if i.target}
    stats = {
        "nodes": len(g.nodes),
        "junctions": sum(not n.stops for n in g.nodes.values()),
        "stop nodes": sum(bool(n.stops) for n in g.nodes.values()),
        "edges": len(g.edges),
        "loops": loops,
        "routes": len({r for e in g.edges.values() for r in e.routes}),
    } | {k: sum(i.kind == k for i in issues) for k in plain.KINDS}
    key = [
        Key(
            line_swatch(plain.EDGE, 4),
            "edge",
            "a piece of the plain skeleton between two nodes, drawn straight;"
            " w_route m wide per route",
        ),
        Key(
            dot_swatch("#fff", plain.NODE),
            "stop node",
            "a stop's snap on the skeleton (a pair group shares one); larger"
            " with more routes",
        ),
        Key(
            dot_swatch(plain.NODE, plain.NODE, r=2.5),
            "junction",
            "a junction or end of the skeleton",
        ),
        Key(
            line_swatch(plain.ISSUE, 4),
            "issue",
            "an edge or node with a short, angle, cross or parallel issue",
        ),
    ]
    return Result(
        {"graph": plain.svg(g, feed, params, flagged)},
        stats,
        issues,
        g,
        raw.frame,
        key={"graph": key},
    )


STAGE = Stage(
    "graph_skel",
    plain.PARAMS,
    ("feed", "raw", "match"),
    run,
    __doc__,
)
