"""Stage `merge`: graph_corr's graph with the nodes cuts names merged, worst
first, until every clearance passes.

# Meaning
Clean before accuracy: where a node and a passing corridor are too close
for their widths, the node and the corridor's nearer end become one node.
Positions are given up, not topology rules or widths. Each merge lowers
the node count, so the repair always ends (one node is clean). `cuts`
stays the measure of the unmerged graph.

# Calculation
- Start: graph_corr's graph and cuts' test at cuts' pitch and casing.
- Worst: of the failing node-corridor pairs, the one most short (need -
  length). It merges the node with the corridor's end nearer to it.
- Drags: a merge keeps which side of every node each corridor passes. If
  a member's segment to the merged position crosses a corridor not at the
  merge, that corridor's end nearer the position joins; if a member's
  corridor, moved to the position, sweeps a node (inside the triangle
  member, position, far end), that node joins. Repeated until nothing is
  dragged (graph.grow, shared with graph_contract).
- Merged node: named by its graph_corr members joined by `+`, at their
  mean position weighted by each member's lines (the routes on its
  corridors in graph_corr). Its stops and routes are the members' union.
  Corridors between members are dropped; corridors to one other node are
  one corridor, routes and patterns their union, trips their max. Walks
  follow the new names. Corridors are not refolded.
- Retest after each merge: cuts' test on the whole graph.
- Raises if a new corridor crosses another away from a shared node.
- Issues: one `merge` per merged node, zooming to its members.
- Panel: the merged graph's corridors as gray bands at their width and
  nodes, each merged node's members with a red line to where it sits.

# Example
At zoom 1, clearance j188-(j174-j189) merges j188 with j189, the end of
the 9-line corridor nearer it, at their line-weighted mean.
"""

from dataclasses import dataclass

import numpy as np
from markupsafe import escape

from sandbox.maps import cuts as cut
from sandbox.maps.cuts import Cuts
from sandbox.maps.draw import cross
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.graph import ISSUE, NODE, Edge, Graph, Node, grow, pad
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

type Seg = tuple[str, str]


@dataclass(frozen=True)
class Step:
    a: str
    b: str
    short: float  # m, need - length
    dragged: tuple[str, ...]  # nodes joined because a part was dragged across


@dataclass(frozen=True)
class Merged:
    graph: Graph
    cuts: Cuts  # cuts' test on graph, passing
    members: dict[str, tuple[str, ...]]  # merged node -> graph_corr nodes
    steps: list[Step]


def worst(g: Graph, pitch: float, cas: float) -> tuple[float, str, str] | None:
    """(short, a, b) of the most short failing clearance: a and b the nodes
    to merge, or None if every clearance passes."""
    clear, _ = cut.test(g, pitch, cas)
    out = []
    for c in clear:
        n, (a, b) = c.node, c.corridor
        p = g.nodes[n].p
        end = min((a, b), key=lambda m: (np.hypot(*np.subtract(g.nodes[m].p, p)), m))
        out.append((c.need - c.length, *sorted((n, end))))
    return min(out, key=lambda f: (-f[0], f[1], f[2]), default=None)


def merged(g: Graph, parts: set[str], name: str, p: Xy) -> Graph:
    """g with the nodes parts replaced by node `name` at p."""
    nodes = {n: v for n, v in g.nodes.items() if n not in parts}
    olds = [g.nodes[n] for n in sorted(parts)]
    nodes[name] = Node(
        name,
        p,
        tuple(sorted({s for o in olds for s in o.stops})),
        set().union(*(o.routes for o in olds)),
    )
    edges = {k: e for k, e in g.edges.items() if not set(k) & parts}
    joined: dict[Seg, Edge] = {}
    for k, e in g.edges.items():
        if not set(k) & parts:
            continue
        w = [n for n in k if n not in parts]
        if not w:
            continue
        key = tuple(sorted((name, w[0])))
        f = joined.setdefault(key, Edge(*key))
        f.routes |= e.routes
        f.patterns |= e.patterns
        f.trips = max(f.trips, e.trips)
    if clash := set(joined) & set(edges):
        raise ValueError(f"merged corridors already exist: {sorted(clash)}")
    edges |= joined
    walks = {
        pid: [rename(run, parts, name) for run in runs] for pid, runs in g.walks.items()
    }
    out = Graph(dict(sorted(nodes.items())), dict(sorted(edges.items())), walks)
    check_crossings(out, sorted(joined))
    return out


def check_crossings(g: Graph, keys: list[Seg]) -> None:
    """Raises if a new corridor crosses a corridor sharing no node with it."""
    seg = {k: (g.nodes[k[0]].p, g.nodes[k[1]].p) for k in g.edges}
    for k in keys:
        for f, q in seg.items():
            if not set(k) & set(f) and cross(seg[k], q):
                raise ValueError(f"merged corridor {k[0]}-{k[1]} crosses {f[0]}-{f[1]}")


def rename(run: list[str], parts: set[str], name: str) -> list[str]:
    out = [name if n in parts else n for n in run]
    return [n for i, n in enumerate(out) if i == 0 or n != out[i - 1]]


def weights(g: Graph) -> dict[str, int]:
    """Each node's lines: the routes on its corridors."""
    routes: dict[str, set[str]] = {n: set() for n in g.nodes}
    for (a, b), e in g.edges.items():
        routes[a] |= e.routes
        routes[b] |= e.routes
    return {n: len(r) for n, r in routes.items()}


def contract(g: Graph, pitch: float, cas: float) -> tuple[Graph, dict, list[Step]]:
    """Merges worst first until nothing fails."""
    real = g
    w = weights(real)
    members = {n: (n,) for n in real.nodes}
    steps = []
    while fail := worst(g, pitch, cas):
        short, a, b = fail

        def place(parts: set[str]) -> Xy:
            group = sorted(m for n in parts for m in members[n])
            total = sum(w[m] for m in group)
            return tuple(
                float(sum(w[m] * real.nodes[m].p[i] for m in group) / total)
                for i in (0, 1)
            )

        pos = {n: v.p for n, v in g.nodes.items()}
        parts, p, dragged = grow(pos, g.edges, {a, b}, place)
        group = tuple(sorted(m for n in parts for m in members[n]))
        name = "+".join(group)
        g = merged(g, parts, name, p)
        for n in parts:
            del members[n]
        members[name] = group
        steps.append(Step(a, b, short, tuple(dragged)))
    return g, members, steps


def panel(g: Graph, real: Graph, members: dict, pitch: float, cas: float) -> str:
    parts = cut.bands(g, pitch, cas)
    parts.append(f'<g stroke="{ISSUE}" stroke-width="2" stroke-linecap="round">')
    for n, group in members.items():
        if len(group) < 2:
            continue
        x, y = g.nodes[n].p
        for m in group:
            mx, my = real.nodes[m].p
            parts.append(f'<path d="M{mx:.1f} {my:.1f}L{x:.1f} {y:.1f}"/>')
    parts.append(f'</g><g fill="{NODE}">')
    for n, v in g.nodes.items():
        r = 4 if len(members[n]) > 1 else 2
        parts.append(
            f'<circle data-id="n:{escape(n)}" data-tip="{escape(n)}"'
            f' cx="{v.p[0]:.1f}" cy="{v.p[1]:.1f}" r="{r}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, raw: Raw, graph_corr: Corridors, cuts: Cuts) -> Result:
    real = graph_corr.graph
    g, members, steps = contract(real, cuts.pitch, cuts.cas)
    found, moves = [], []
    for n, group in sorted(members.items()):
        if len(group) < 2:
            continue
        p = g.nodes[n].p
        move = max(float(np.hypot(*np.subtract(real.nodes[m].p, p))) for m in group)
        moves.append(move)
        pts = [real.nodes[m].p for m in group] + [p]
        found.append(
            Issue(
                "merge",
                f"{n}: {len(group)} nodes, {move:.0f} m largest move",
                f"n:{n}",
                pad(bounds(pts)),
            )
        )
    stats = {
        "merges": len(steps),
        "nodes joined by drags": sum(len(st.dragged) for st in steps),
        "merged nodes": len(moves),
        "largest merge": max((len(m) for m in members.values()), default=1),
        "move max": round(max(moves, default=0.0), 1),
        "move median": round(float(np.median(moves)) if moves else 0.0, 1),
        "nodes": len(g.nodes),
        "corridors": len(g.edges),
    }
    key = [
        Key(line_swatch(cut.BAND, 8), "corridor", "straight, N x pitch + casing wide"),
        Key(line_swatch(ISSUE, 2), "move", "a merged member to where its node sits"),
        Key(dot_swatch(NODE, NODE, r=4), "merged node", "two or more graph_corr nodes"),
        Key(dot_swatch(NODE, NODE, r=2), "node", "a graph_corr node, not merged"),
    ]
    return Result(
        {"merged": panel(g, real, members, cuts.pitch, cuts.cas)},
        stats,
        found,
        Merged(g, Cuts([], cuts.pitch, cuts.cas), members, steps),
        raw.frame,
        key={"merged": key},
    )


STAGE = Stage("merge", (), ("raw", "graph_corr", "cuts"), run, __doc__)
