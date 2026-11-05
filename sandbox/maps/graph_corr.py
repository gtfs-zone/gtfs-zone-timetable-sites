"""Stage `graph_corr`: graph_contract's graph as junctions
joined by corridors, stops as positions along them.

# Meaning
The contracted graph with every pass-through node folded into the edge it
sits on: a node remains only where routes meet, part or end. Each edge is
a corridor drawn straight between its two end nodes, the nodes a layout
would move; the stops along it are fractions of its length. The real path
through the folded nodes shows faint underneath, to see how far straight
corridors are from it.

# Calculation
- Folded: a node with exactly two edges carrying the same routes. Every
  other node is kept.
- Corridors: from each kept node along each of its edges, through folded
  nodes, to the next kept node. Corridors that join the same two nodes, or
  a node to itself, each keep their middle folded node, until no two
  corridors share both ends.
- A corridor's routes are those of its edges, patterns their union, trips
  their max. Its stops: each folded node holding stops, at its arc length
  along the path through the folded nodes over the path's length.
- Deviation: each folded node's distance from its corridor's straight
  line; the largest per corridor in its tip, over all as stats.
- Walks: each pattern's runs with folded nodes left out.
- Straight corridors crossing away from a shared node raise: the real
  graph is noded, so such a crossing comes from straightening, a case no
  feed has shown yet.
- Issues: graph.py's `short`, `angle` and `parallel` on the straight
  corridors, from this stage's params; `crossing` and `cycle` as
  graph_contract, with order.py's slots per corridor.
- Panel: the real path in light gray, the corridors and nodes as
  graph.py draws them, the stops as small white dots at their fractions.

# Example
Washington St between two junctions with five stops on it and the same
routes all along is one corridor; its stops sit at 0.1, 0.3 ... of a
straight line between the junctions.
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import graph as plain
from sandbox.maps.geo import foot
from sandbox.maps.graph import Edge, Graph, Node
from sandbox.maps.graph_contract import order_issues, slot_order
from sandbox.maps.order import crossings
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Key, Result, Stage, dot_swatch, line_swatch

PATH = "#ccc"


@dataclass(frozen=True)
class Corridor:
    a: str
    b: str
    path: tuple[str, ...]  # a, the folded nodes in order, b
    stops: tuple[tuple[float, str], ...]  # (fraction a to b, folded node)
    deviation: float  # largest folded node distance from the straight a-b


@dataclass(frozen=True)
class Corridors:
    graph: Graph  # kept nodes, one edge per corridor
    corridors: dict[tuple[str, str], Corridor]
    real: Graph  # graph_contract's graph, for the folded nodes


def chains(g: Graph, kept: set[str], adj: dict[str, list[str]]) -> list[list[str]]:
    """Each path from a kept node through folded nodes to the next kept
    node, once."""
    out, seen = [], set()
    for n in sorted(kept):
        for m in adj[n]:
            path = [n, m]
            while path[-1] not in kept:
                path.append(next(x for x in adj[path[-1]] if x != path[-2]))
            key = min(tuple(path), tuple(reversed(path)))
            if key not in seen:
                seen.add(key)
                out.append(list(key))
    if left := set(g.nodes) - kept - {n for p in out for n in p}:
        raise ValueError(f"a ring of folded nodes with no kept node: {sorted(left)}")
    return out


def corridors(g: Graph) -> tuple[Corridors, int]:
    """g's corridors, and how many folded nodes were kept to split them."""
    adj: dict[str, list[str]] = defaultdict(list)
    for a, b in g.edges:
        adj[a].append(b)
        adj[b].append(a)

    def edge(a: str, b: str) -> Edge:
        return g.edges[(min(a, b), max(a, b))]

    kept = {
        n
        for n in g.nodes
        if len(adj[n]) != 2 or edge(n, adj[n][0]).routes != edge(n, adj[n][1]).routes
    }
    split = 0
    while True:
        paths = chains(g, kept, adj)
        ends: dict[tuple[str, str], list[list[str]]] = defaultdict(list)
        for p in paths:
            ends[(min(p[0], p[-1]), max(p[0], p[-1]))].append(p)
        extra = {
            p[len(p) // 2]
            for (a, b), ps in ends.items()
            if a == b or len(ps) > 1
            for p in ps
            if len(p) > 2
        }
        if not extra:
            break
        kept |= extra
        split += len(extra)

    nodes = {
        n: Node(n, g.nodes[n].p, g.nodes[n].stops, set(g.nodes[n].routes))
        for n in sorted(kept)
    }
    edges: dict[tuple[str, str], Edge] = {}
    out: dict[tuple[str, str], Corridor] = {}
    for p in paths:
        key = (min(p[0], p[-1]), max(p[0], p[-1]))
        if p[0] != key[0]:
            p = p[::-1]
        parts = [edge(a, b) for a, b in pairwise(p)]
        e = Edge(*key, set(parts[0].routes))
        for part in parts:
            e.patterns |= part.patterns
            e.trips = max(e.trips, part.trips)
        edges[key] = e
        pts = [g.nodes[n].p for n in p]
        run = [0.0]
        for u, v in pairwise(pts):
            run.append(run[-1] + math.dist(u, v))
        total = run[-1] or 1.0
        stops = tuple(
            (s / total, n)
            for s, n in zip(run[1:-1], p[1:-1], strict=True)
            if g.nodes[n].stops
        )
        dev = max((foot(q, pts[0], pts[-1])[0] for q in pts[1:-1]), default=0.0)
        out[key] = Corridor(*key, tuple(p), stops, dev)
    # a run starting or ending at a folded node still runs on its corridor
    ends_of = {n: (p[0], p[-1]) for p in paths for n in p[1:-1]}

    def beyond(n: str, k: str) -> str:
        a, b = ends_of[n]
        return b if a == k else a

    walks = {}
    for pid, runs in g.walks.items():
        kept_runs = []
        for run_ in runs:
            seq: list[str] = []
            for n in run_:
                if n in kept and (not seq or seq[-1] != n):
                    seq.append(n)
            if seq and run_[0] not in kept:
                seq.insert(0, beyond(run_[0], seq[0]))
            if seq and run_[-1] not in kept:
                seq.append(beyond(run_[-1], seq[-1]))
            if len(seq) > 1:
                kept_runs.append(seq)
        walks[pid] = kept_runs
    return Corridors(Graph(nodes, edges, walks), out, g), split


def panel(cs: Corridors, feed: Feed, params: dict, flagged: set[str]) -> str:
    g, real = cs.graph, cs.real
    parts = [f'<g fill="none" stroke="{PATH}" stroke-linejoin="round">']
    for key, c in sorted(cs.corridors.items()):
        d = "M" + "L".join(
            f"{x:.1f} {y:.1f}" for x, y in (real.nodes[n].p for n in c.path)
        )
        w = params["w_route"] * len(g.edges[key].routes)
        parts.append(f'<path stroke-width="{w:.1f}" d="{d}"/>')
    parts.append("</g>")
    parts.append(plain.svg(g, feed, params, flagged))
    parts.append(f'<g fill="#fff" stroke="{plain.NODE}" stroke-width="0.5">')
    for _, c in sorted(cs.corridors.items()):
        (ax, ay), (bx, by) = g.nodes[c.a].p, g.nodes[c.b].p
        for f, n in c.stops:
            names = sorted({feed.stops[s].name for s in real.nodes[n].stops})
            tip = (
                f"{' / '.join(names)} ({n}) at {f:.2f} of {c.a} - {c.b},"
                f" {c.deviation:.0f} m max off the straight line"
            )
            x, y = ax + (bx - ax) * f, ay + (by - ay) * f
            parts.append(
                f'<circle data-id="s:{escape(n)}" data-tip="{escape(tip)}"'
                f' cx="{x:.1f}" cy="{y:.1f}" r="2"/>'
            )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, feed: Feed, raw: Raw, graph_contract: Graph) -> Result:
    cs, split = corridors(graph_contract)
    g = cs.graph
    issues = plain.measure(g, params)
    if crossed := [i.text for i in issues if i.kind == "cross"]:
        raise ValueError(
            "straight corridors cross where their real paths meet at no node: "
            + "; ".join(crossed)
        )
    edges, eid, ws, slots, cycles = slot_order(g, raw)
    crossed = crossings(edges, slots, ws)
    issues += order_issues(g, eid, slots, cycles, crossed)
    flagged = {i.target for i in issues if i.target}
    devs = sorted(c.deviation for c in cs.corridors.values())
    stats = {
        "nodes": len(g.nodes),
        "nodes folded": len(graph_contract.nodes) - len(g.nodes),
        "folded kept to split": split,
        "corridors": len(cs.corridors),
        "stops along": sum(len(c.stops) for c in cs.corridors.values()),
        "deviation max": round(devs[-1], 1) if devs else 0.0,
        "deviation median": round(devs[len(devs) // 2], 1) if devs else 0.0,
        "corridors over 30 m off": sum(d > 30 for d in devs),
        "cycles": len(cycles),
        "crossings": len(crossed),
    } | {k: sum(i.kind == k for i in issues) for k in plain.KINDS}
    key = [
        Key(
            line_swatch(PATH, 4),
            "real path",
            "the corridor's path through its folded nodes",
        ),
        Key(
            line_swatch(plain.EDGE, 4),
            "corridor",
            "straight between its end nodes; w_route m wide per route",
        ),
        Key(
            dot_swatch("#fff", plain.NODE),
            "stop node",
            "a kept node holding stops; larger with more routes",
        ),
        Key(
            dot_swatch(plain.NODE, plain.NODE, r=2.5),
            "junction",
            "a kept node without stops",
        ),
        Key(
            dot_swatch("#fff", plain.NODE, r=2),
            "stop along",
            "a folded stop node at its fraction of the corridor",
        ),
        Key(
            line_swatch(plain.ISSUE, 4),
            "issue",
            "an edge or node with a short, angle, cross or parallel issue",
        ),
    ]
    return Result(
        {"corridors": panel(cs, feed, params, flagged)},
        stats,
        issues,
        cs,
        raw.frame,
        key={"corridors": key},
    )


STAGE = Stage(
    "graph_corr",
    plain.PARAMS,
    ("feed", "raw", "graph_contract"),
    run,
    __doc__,
)
