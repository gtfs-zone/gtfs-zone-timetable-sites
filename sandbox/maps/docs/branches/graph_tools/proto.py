"""Variants of graph_preview.contract for box 12, patched in by junctions.py."""

import math
from itertools import combinations

from sandbox.maps import graph_preview
from sandbox.maps.graph import Edge, Graph, Node

ORIG = graph_preview.contract
FORCED: list[tuple[str, str]] = []  # graph_skel id pairs merged up to CAP
MODE = {"w_route": 0.0, "cap": 0.0}


def contract(g: Graph, snap: float, walk: float):
    root = {n: n for n in g.nodes}
    members = {n: [n] for n in g.nodes}
    routes_at: dict[str, set] = {n: set() for n in g.nodes}
    for e in g.edges.values():
        routes_at[e.a] |= e.routes
        routes_at[e.b] |= e.routes

    def find(n):
        while root[n] != n:
            root[n] = root[root[n]]
            n = root[n]
        return n

    def place(ids):
        js = [g.nodes[i].p for i in ids if not g.nodes[i].stops] or [
            g.nodes[i].p for i in ids
        ]
        return sum(x for x, _ in js) / len(js), sum(y for _, y in js) / len(js)

    def dist(a, b):
        return math.dist(g.nodes[a].p, g.nodes[b].p)

    def lim(a, b, base):
        w = MODE["w_route"]
        if not w:
            return base
        return max(base, w * max(len(routes_at[a]), len(routes_at[b])))

    pairs = [(dist(e.a, e.b), e.a, e.b, lim(e.a, e.b, snap)) for e in g.edges.values()]
    pairs = [c for c in pairs if c[0] < c[3]]
    stops = sorted(n for n, v in g.nodes.items() if v.stops)
    pairs += [(d, a, b, walk) for a, b in combinations(stops, 2) if (d := dist(a, b)) < walk]
    pairs += [(dist(a, b), a, b, MODE["cap"]) for a, b in FORCED if a in g.nodes and b in g.nodes]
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

    nodes = {}
    for ids in members.values():
        st = tuple(s for i in ids for s in g.nodes[i].stops)
        nid = min(ids, key=lambda i: (not i.startswith("j"), i))
        nodes[nid] = Node(nid, place(ids), st)
    new = {n: next(i for i in nodes if find(i) == find(n)) for n in g.nodes}
    edges = {}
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
            seq = []
            for n in run:
                if not seq or seq[-1] != new[n]:
                    seq.append(new[n])
            if len(seq) > 1:
                out_runs.append(seq)
        walks[pid] = out_runs
    return Graph(nodes, edges, walks), new


graph_preview.contract = contract

from sandbox.maps import graph_style

SKIP: set[str] = set()  # kept nodes whose transfer is left out (no cover fits)
_scene = graph_style.scene


def scene(cs, feed, raw):
    sc, unmarked, options = _scene(cs, feed, raw)
    return sc, unmarked, {n: v for n, v in options.items() if n not in SKIP}


graph_style.scene = scene
