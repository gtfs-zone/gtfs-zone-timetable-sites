"""Stage `merge`: graph_corr's graph with the nodes cuts names merged, worst
first, until every cut and clearance passes.

# Meaning
Clean before accuracy: where two nodes or a node and a passing corridor
are too close for the lines between them at cuts' widths, they become one
node. Positions are given up, not topology rules or widths. The result is
a graph whose cut test passes, which `bands` draws. `cuts` stays the
measure of the unmerged graph.

# Calculation
- Start: graph_corr's graph and cuts' test at cuts' pitch and casing.
- Worst: of the failing node pairs (at their worst cut) and failing
  node-corridor pairs (at their worst pin), the one most short (need -
  length). A cut or collision merges its two nodes; a clearance merges the
  node with the corridor's end nearer to it.
- Drags: a merge keeps which side of every node each corridor passes
  (topological routing moves a part only if no pin is dragged through a
  wire). If a member's segment to the merged position crosses a corridor
  not at the merge, that corridor's end nearer the position joins; if a
  member's corridor, moved to the position, sweeps a node (inside the
  triangle member, position, far end), that node joins. Repeated until
  nothing is dragged.
- Merged node: named by its graph_corr members joined by `+`, at their
  mean position weighted by each member's lines (the routes on its
  corridors in graph_corr). Its stops and routes are the members' union.
  Corridors between members are dropped; corridors to one other node are
  one corridor, routes and patterns their union, trips their max. Walks
  follow the new names. Corridors are not refolded.
- Retest after each merge, as cuts' test: pins on changed corridors (at
  either end) are rebuilt and their cuts recomputed; every other cut keeps
  its length and only loses the lines of removed corridors and gains those
  of new ones crossing it. Clearance is rerun whole.
- Raises if a new corridor still crosses another away from a shared node,
  or if cuts' full test on the final graph still fails.
- Issues: one `merge` per merged node, zooming to its members.
- Panel: the merged graph's corridors as gray bands at their width, pins
  and nodes, each merged node's members with a red line to where it sits.

# Example
At cuts.scale 1, collision 148-j426 (43 m apart, j426's 9-line pin is
100 m) merges them into 148+j426, nearer j426, which has more lines.
"""

import math
from dataclasses import dataclass

import numpy as np
import shapely
from markupsafe import escape

from sandbox.maps import cuts as cut
from sandbox.maps.cuts import BAND, Cuts, crossing_lines
from sandbox.maps.draw import cross
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.graph import ISSUE, NODE, Edge, Graph, Node, pad
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

type Seg = tuple[str, str]


@dataclass(frozen=True)
class Step:
    a: str
    b: str
    kind: str  # cut, collision or clearance
    short: float  # m, need - length
    dragged: tuple[str, ...]  # nodes joined because a part was dragged across


@dataclass(frozen=True)
class Merged:
    graph: Graph
    cuts: Cuts  # cuts' test on graph, passing
    members: dict[str, tuple[str, ...]]  # merged node -> graph_corr nodes
    steps: list[Step]


class State:
    """The current graph and its pin cuts, retested per merge."""

    def __init__(self, g: Graph, pitch: float, cas: float) -> None:
        self.pitch, self.cas = pitch, cas
        self.nodes = dict(g.nodes)
        self.edges = dict(g.edges)
        self.walks = g.walks
        self.ix = {n: i for i, n in enumerate(sorted(g.nodes))}
        self.pos = np.array([g.nodes[n].p for n in sorted(g.nodes)], dtype=float)
        # corridors: endpoints, lines, alive, by index
        self.cix: dict[Seg, int] = {}
        self.ea, self.eb, self.lines = (np.zeros(0, int) for _ in range(3))
        self.calive = np.zeros(0, bool)
        # pins: node, corridor index, ends, alive
        self.pn, self.pe = np.zeros(0, int), np.zeros(0, int)
        self.ends = np.zeros((0, 2, 2))
        self.palive = np.zeros(0, bool)
        # cuts: pin pair, length, ends, touching, lines crossing
        self.cu, self.cv = np.zeros(0, int), np.zeros(0, int)
        self.L, self.hit, self.N = np.zeros(0), np.zeros(0, bool), np.zeros(0)
        self.xy = np.zeros((0, 2, 2))
        self.add_corridors(sorted(g.edges))

    def node_index(self, n: str) -> int:
        if n not in self.ix:
            self.ix[n] = len(self.pos)
            self.pos = np.vstack([self.pos, [self.nodes[n].p]])
        return self.ix[n]

    def add_corridors(self, keys: list[Seg]) -> np.ndarray:
        """Appends corridors, their pins and those pins' cuts; the new
        corridors' indices."""
        start = len(self.ea)
        for i, k in enumerate(keys):
            self.cix[k] = start + i
        ea = np.array([self.node_index(a) for a, _ in keys], dtype=int)
        eb = np.array([self.node_index(b) for _, b in keys], dtype=int)
        lines = np.array([len(self.edges[k].routes) for k in keys], dtype=int)
        self.ea, self.eb = np.concatenate([self.ea, ea]), np.concatenate([self.eb, eb])
        self.lines = np.concatenate([self.lines, lines])
        self.calive = np.concatenate([self.calive, np.ones(len(keys), bool)])
        new = np.arange(start, len(self.ea))

        # pins as cuts.test builds them
        d = self.pos[eb] - self.pos[ea]
        d = d / np.hypot(*d.T)[:, None]
        normal = np.concatenate([np.stack([-d[:, 1], d[:, 0]], axis=1)] * 2)
        pn = np.concatenate([ea, eb])
        pe = np.concatenate([new, new])
        h = (self.lines[pe] * self.pitch + self.cas) / 2
        half = (normal * h[:, None])[:, None, :]
        ends = self.pos[pn][:, None, :] + np.concatenate([-half, half], axis=1)
        p0 = len(self.pn)
        self.pn, self.pe = np.concatenate([self.pn, pn]), np.concatenate([self.pe, pe])
        self.ends = np.concatenate([self.ends, ends])
        self.palive = np.concatenate([self.palive, np.ones(len(pn), bool)])

        # new pins against every older live pin and each other
        fresh = np.arange(p0, len(self.pn))
        old = np.flatnonzero(self.palive[:p0])
        iu, iv = np.triu_indices(len(fresh), 1)
        pu = np.concatenate([np.repeat(fresh, len(old)), fresh[iu]])
        pv = np.concatenate([np.tile(old, len(fresh)), fresh[iv]])
        other = self.pn[pu] != self.pn[pv]
        self.add_cuts(pu[other], pv[other])
        return new

    def add_cuts(self, pu: np.ndarray, pv: np.ndarray) -> None:
        bars = shapely.linestrings(self.ends[np.concatenate([pu, pv])])
        bu, bv = bars[: len(pu)], bars[len(pu) :]
        lines = shapely.shortest_line(bu, bv)
        xy = shapely.get_coordinates(lines).reshape(-1, 2, 2)
        live = np.flatnonzero(self.calive)
        N = crossing_lines(
            xy[:, 0],
            xy[:, 1],
            self.pos,
            self.ea[live],
            self.eb[live],
            self.lines[live],
            (self.pn[pu], self.pn[pv]),
        )
        self.cu, self.cv = np.concatenate([self.cu, pu]), np.concatenate([self.cv, pv])
        self.L = np.concatenate([self.L, shapely.length(lines)])
        self.hit = np.concatenate([self.hit, shapely.intersects(bu, bv)])
        self.N = np.concatenate([self.N, N])
        self.xy = np.concatenate([self.xy, xy])

    def crossing(self, corr: np.ndarray, keep: np.ndarray) -> np.ndarray:
        """Lines of corridors corr crossing the kept cuts."""
        return crossing_lines(
            self.xy[keep, 0],
            self.xy[keep, 1],
            self.pos,
            self.ea[corr],
            self.eb[corr],
            self.lines[corr],
            (self.pn[self.cu[keep]], self.pn[self.cv[keep]]),
        )

    def graph(self) -> Graph:
        return Graph(
            dict(sorted(self.nodes.items())),
            dict(sorted(self.edges.items())),
            self.walks,
        )

    def failing(self) -> list[tuple[float, str, str, str]]:
        """(short, kind, a, b) per failing node pair and node-corridor pair:
        a and b the nodes to merge."""
        need = np.where(self.N > 0, self.N * self.pitch + self.cas, 0)
        slack = np.where(self.hit, np.minimum(self.L - need, -1e-9), self.L - need)
        names = self.names
        worst: dict[Seg, tuple[float, bool]] = {}
        for j in np.flatnonzero(slack < 0).tolist():
            a, b = sorted((names[self.pn[self.cu[j]]], names[self.pn[self.cv[j]]]))
            s, hit = worst.get((a, b), (0.0, False))
            worst[(a, b)] = (min(s, float(slack[j])), hit or bool(self.hit[j]))
        out = [
            (-s, "collision" if hit else "cut", a, b)
            for (a, b), (s, hit) in worst.items()
        ]
        g = self.graph()
        clear, _ = cut.clearance(g, self.pins(), self.pitch, self.cas)
        for c in clear:
            n, (a, b) = c.node, c.corridor
            p = self.nodes[n].p
            end = min(
                (a, b), key=lambda m: (np.hypot(*np.subtract(self.nodes[m].p, p)), m)
            )
            out.append((c.need - c.length, "clearance", *sorted((n, end))))
        return sorted(out, key=lambda f: (-f[0], f[1], f[2], f[3]))

    @property
    def names(self) -> list[str]:
        out = [""] * len(self.pos)
        for n, i in self.ix.items():
            out[i] = n
        return out

    def pins(self) -> dict:
        live = np.flatnonzero(self.palive)
        names = self.names
        return {"node": [names[i] for i in self.pn[live]], "ends": self.ends[live]}

    def drags(self, parts: set[str], p: Xy) -> tuple[list[Seg], list[str]]:
        """Moving parts to p: the corridors a part is dragged across (its
        segment to p crosses them), and the nodes a part's corridor is
        dragged across (inside the triangle part, p, far end)."""
        seg = {k: (self.nodes[k[0]].p, self.nodes[k[1]].p) for k in self.edges}
        crossed = sorted(
            k
            for k, q in seg.items()
            if not set(k) & parts and any(cross((self.nodes[n].p, p), q) for n in parts)
        )
        swept = set()
        for k in seg:
            if len(set(k) & parts) != 1:
                continue
            u, w = k if k[0] in parts else k[::-1]
            tri = (self.nodes[u].p, p, self.nodes[w].p)
            swept |= {
                n
                for n, v in self.nodes.items()
                if n not in parts and n != w and inside(v.p, tri)
            }
        return crossed, sorted(swept)

    def merge(self, parts: set[str], name: str, p: Xy) -> None:
        """Replaces the nodes parts by node `name` at p, and retests."""
        olds = [self.nodes.pop(n) for n in sorted(parts)]
        self.nodes[name] = Node(
            name,
            p,
            tuple(sorted({s for o in olds for s in o.stops})),
            set().union(*(o.routes for o in olds)),
        )
        gone = [k for k in self.edges if set(k) & parts]
        joined: dict[Seg, Edge] = {}
        for k in gone:
            e = self.edges.pop(k)
            w = [n for n in k if n not in parts]
            if not w:
                continue
            key = tuple(sorted((name, w[0])))
            f = joined.setdefault(key, Edge(*key))
            f.routes |= e.routes
            f.patterns |= e.patterns
            f.trips = max(f.trips, e.trips)
        if clash := set(joined) & set(self.edges):
            raise ValueError(f"merged corridors already exist: {sorted(clash)}")
        self.edges |= joined
        self.walks = {
            pid: [rename(run, parts, name) for run in runs]
            for pid, runs in self.walks.items()
        }

        removed = np.array([self.cix.pop(k) for k in gone], dtype=int)
        self.calive[removed] = False
        self.palive[np.isin(self.pe, removed)] = False
        keep = self.palive[self.cu] & self.palive[self.cv]
        self.cu, self.cv, self.L, self.hit, self.N, self.xy = (
            v[keep] for v in (self.cu, self.cv, self.L, self.hit, self.N, self.xy)
        )
        everyone = np.ones(len(self.cu), bool)
        self.N -= self.crossing(removed, everyone)
        start = len(self.cu)
        added = self.add_corridors(sorted(joined))
        self.N[:start] += self.crossing(added, np.arange(start))
        self.check_crossings(sorted(joined))

    def check_crossings(self, keys: list[Seg]) -> None:
        """Raises if a new corridor crosses a corridor sharing no node with it."""
        seg = {k: (self.nodes[k[0]].p, self.nodes[k[1]].p) for k in self.edges}
        for k in keys:
            for f, q in seg.items():
                if not set(k) & set(f) and cross(seg[k], q):
                    raise ValueError(
                        f"merged corridor {k[0]}-{k[1]} crosses {f[0]}-{f[1]}"
                    )


def inside(q: Xy, tri: tuple[Xy, Xy, Xy]) -> bool:
    """q strictly inside triangle tri."""
    a, b, c = tri
    o = [
        (v[0] - u[0]) * (q[1] - u[1]) - (v[1] - u[1]) * (q[0] - u[0])
        for u, v in ((a, b), (b, c), (c, a))
    ]
    return all(x > 0 for x in o) or all(x < 0 for x in o)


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


def contract(g: Graph, pitch: float, cas: float) -> tuple[State, dict, list[Step]]:
    """Merges worst first until nothing fails."""
    s = State(g, pitch, cas)
    w = weights(g)
    members = {n: (n,) for n in g.nodes}
    steps = []
    while fails := s.failing():
        short, kind, a, b = fails[0]
        parts, dragged = {a, b}, []
        while True:
            group = tuple(sorted(m for n in parts for m in members[n]))
            total = sum(w[m] for m in group)
            p = tuple(
                float(sum(w[m] * g.nodes[m].p[i] for m in group) / total)
                for i in (0, 1)
            )
            crossed, swept = s.drags(parts, p)
            ends = {
                min(k, key=lambda n: (math.dist(s.nodes[n].p, p), n)) for k in crossed
            }
            more = sorted((ends | set(swept)) - parts)
            if not more:
                break
            parts |= set(more)
            dragged += more
        name = "+".join(group)
        s.merge(parts, name, p)
        for n in parts:
            del members[n]
        members[name] = group
        steps.append(Step(a, b, kind, short, tuple(dragged)))
    return s, members, steps


def panel(
    g: Graph, real: Graph, pins: dict, members: dict, pitch: float, cas: float
) -> str:
    parts = [f'<g fill="none" stroke="{BAND}" stroke-linecap="butt">']
    for (a, b), e in g.edges.items():
        (ax, ay), (bx, by) = g.nodes[a].p, g.nodes[b].p
        w = len(e.routes) * pitch + cas
        tip = f"{a} - {b}: {len(e.routes)} lines, {w:.0f} m wide"
        parts.append(
            f'<path data-id="e:{escape(a)}|{escape(b)}" data-tip="{escape(tip)}"'
            f' stroke-width="{w:.1f}" d="M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}"/>'
        )
    parts.append(f'</g><g stroke="{NODE}" stroke-width="1.5" stroke-linecap="butt">')
    for (x0, y0), (x1, y1) in pins["ends"]:
        parts.append(f'<path d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/>')
    parts.append(f'</g><g stroke="{ISSUE}" stroke-width="2" stroke-linecap="round">')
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
    s, members, steps = contract(real, cuts.pitch, cuts.cas)
    g = s.graph()
    pins, failing, stats = cut.test(g, cuts.pitch, cuts.cas)
    clear, more = cut.clearance(g, pins, cuts.pitch, cuts.cas)
    if failing or clear:
        left = [f"{f.a}-{f.b}" for f in failing] + [
            f"{c.node}-({c.corridor[0]}-{c.corridor[1]})" for c in clear
        ]
        raise ValueError(f"cuts still fail after merging: {', '.join(left)}")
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
    kinds = [st.kind for st in steps]
    stats = {
        "merges": len(steps),
        "merges by cut": kinds.count("cut"),
        "merges by collision": kinds.count("collision"),
        "merges by clearance": kinds.count("clearance"),
        "nodes joined by drags": sum(len(st.dragged) for st in steps),
        "merged nodes": len(moves),
        "largest merge": max((len(m) for m in members.values()), default=1),
        "move max": round(max(moves, default=0.0), 1),
        "move median": round(float(np.median(moves)) if moves else 0.0, 1),
        "nodes": len(g.nodes),
        "corridors": len(g.edges),
        "pin cuts": stats["pin cuts"],
        "pin-corridor cuts": more["pin-corridor cuts"],
    }
    key = [
        Key(line_swatch(BAND, 8), "corridor", "straight, N x pitch + casing wide"),
        Key(line_swatch(NODE, 2), "pin", "cuts' bar across a corridor at its node"),
        Key(line_swatch(ISSUE, 2), "move", "a merged member to where its node sits"),
        Key(dot_swatch(NODE, NODE, r=4), "merged node", "two or more graph_corr nodes"),
        Key(dot_swatch(NODE, NODE, r=2), "node", "a graph_corr node, not merged"),
    ]
    return Result(
        {"merged": panel(g, real, pins, members, cuts.pitch, cuts.cas)},
        stats,
        found,
        Merged(g, Cuts(pins, [], [], cuts.pitch, cuts.cas), members, steps),
        raw.frame,
        key={"merged": key},
    )


STAGE = Stage("merge", (), ("raw", "graph_corr", "cuts"), run, __doc__)
