"""Stage `match`: each pattern's path through the skeleton graph, and stops
and pairs snapped onto it.

A pattern's shape is cut to the skeleton's raster and sampled every `step`
m. Each sample's candidates are the nearest point of every skeleton edge
within `radius`. Viterbi picks one candidate per sample, minimizing the sum
of candidate distances plus `detour` x the difference between the graph
distance and the shape distance of each step. A sample without a candidate
is unmatched and skipped: the run steps over it from its last matched
sample, until more than `jump` m of shape is unmatched; then, or at a step
with no graph path, the run ends and matching restarts. The picked
candidates are joined along shortest graph paths into pieces: stretches of
one edge, in the direction the pattern runs.

Every stop inside the raster snaps to the nearest point of the edges its
patterns' pieces use. Stops joined by pairs (pairs stage, shared stops join
their partners) move to one point, the mean of their positions along their
common edge; a group spread over several edges keeps its own snaps.
"""

import colorsys
import math
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from markupsafe import escape
from scipy.sparse.csgraph import csgraph_from_dense, dijkstra
from scipy.spatial import cKDTree

from gtfs_zone_timetable_sites.maps.svg import simplify
from sandbox.maps.geo import Box, Xy, bounds
from sandbox.maps.pairs import Pairs
from sandbox.maps.params import Param
from sandbox.maps.raw import Pattern, Raw, path_d
from sandbox.maps.skeleton import Skeleton, length
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

PARAMS = (
    Param(
        "step",
        "float",
        10.0,
        1,
        200,
        unit="m",
        help="shape sample spacing",
        doc="""
        # Meaning
        How often a pattern's shape is sampled for matching. Smaller follows
        the shape closer and takes longer.

        # Calculation
        - Each piece of the shape inside the raster is sampled at 0, step,
          2 step, ... m along it, and at its end.
        - Every sample gets candidates and one Viterbi state; time grows
          with 1 / step.
        - Unmatched and far stretches are measured in samples, so their
          lengths are multiples of about step.

        # Example
        A 6 km piece at step 10 has 601 samples; at step 5, 1201.
        """,
    ),
    Param(
        "radius",
        "float",
        30.0,
        1,
        500,
        unit="m",
        help="candidate search radius around each sample",
        doc="""
        # Meaning
        How far from a shape sample a skeleton edge may be and still be a
        candidate. A sample with no edge this close is unmatched.

        # Calculation
        - For each edge, the nearest point of its polyline to the sample
          (foot on the nearest segment) is a candidate when its distance
          d <= radius; one candidate per edge.
        - Segments are found with a KD-tree on their midpoints, searched
          radius plus half the longest segment around the sample.

        # Example
        With brush 20 the skeleton runs within about 10 m of each shape, so
        30 finds it with room; a shape cut away by spur pruning stays
        unmatched.
        """,
    ),
    Param(
        "detour",
        "float",
        2.0,
        0,
        100,
        help="weight of graph detours against candidate distance",
        doc="""
        # Meaning
        How much a step that runs a longer or shorter way through the graph
        than the shape costs, against being far from the shape. Higher
        keeps the path from jumping between nearby edges.

        # Calculation
        - Graph distance between two candidates: |s1 - s2| on one edge,
          else the shortest of: each candidate to either end of its edge
          plus the shortest node path (Dijkstra over edge lengths).
        - Step cost = detour x |graph distance - straight distance between
          the two samples|.
        - Viterbi minimizes sum of candidate d + sum of step costs.

        # Example
        Two samples 10 m apart: staying on one edge costs about 0; jumping
        to a parallel edge 25 m away through a junction 40 m back is about
        90 m of graph for 10 m straight, cost 2 x 80 = 160, so it only
        happens when staying is over 160 m worse in d.
        """,
    ),
    Param(
        "jump",
        "float",
        150.0,
        0,
        5000,
        unit="m",
        help="longest unmatched stretch a run carries across",
        doc="""
        # Meaning
        How much shape without candidates a run may skip and still go on,
        joined through the graph. Shorter gaps (a shape cutting a zip
        fork's corner) are bridged; longer ones end the run. 0 ends a run
        at every unmatched sample.

        # Calculation
        - A sample with no candidate is skipped while the shape length from
          the run's last matched sample to it is at most jump; past that
          the run ends.
        - The next matched sample steps from the last matched one: its
          straight distance is the shape length between them, so detour
          weighs the graph path against it.
        - Skipped samples stay unmatched (error panel, `unmatched`
          issues); the run's pieces go along the shortest graph path.

        # Example
        The 16 passes 44 m from hub 1160's zip fork 1423, beyond radius
        30, for 9 samples (about 100 m). At jump 150 its run goes on
        from trunk 1426 through 1423 onto 1425; at 0 it ends 64 m short
        of the fork and restarts 53 m past it.
        """,
    ),
    Param(
        "tol",
        "float",
        20.0,
        0,
        500,
        unit="m",
        help="largest error before a stretch or stop is an issue",
        doc="""
        # Meaning
        The match error a shape or a stop may have. Larger errors show as
        `far` and `stop` issues.

        # Calculation
        - A sample's error d is its distance to its picked candidate.
        - A run of consecutive samples with d > tol is one `far` issue.
        - A stop whose snap is more than tol from it is a `stop` issue.
        - The error panel bins d at tol / 4, tol / 2 and tol.

        # Example
        tol 20: d 4 m is green, 8 m light green, 15 m orange, 25 m red and
        part of a `far` stretch.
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
        Drawing only: the stroke width of each route in the routes panel
        and of the shapes in the error panel.

        # Calculation
        SVG stroke-width in m, scaling with zoom. The routes panel offsets
        neighbors by width + gap.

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
        Drawing only: the space between the strokes of routes on one edge
        in the routes panel.

        # Calculation
        - Pitch = width + gap.
        - The routes on an edge, sorted by route id, are offset to the left
          of the edge's a to b direction by (i - (n - 1) / 2) x pitch,
          i = 0 .. n - 1, along per-vertex normals of the edge simplified
          to res.

        # Example
        Three routes at width 5, gap 1 sit at -6, 0 and +6 m, 17 m wide.
        """,
    ),
    Param(
        "dot",
        "float",
        4.0,
        0,
        50,
        unit="m",
        help="stop dot radius",
        doc="""
        # Meaning
        Drawing only: the radius of stop dots in both panels.

        # Calculation
        SVG r in m, scaling with zoom.

        # Example
        4 m at 2 m/px is a 4 px wide dot on the phone.
        """,
    ),
)

SKELETON_COLOR = "#999"
STOP_BORDER = "#333"
GROUP_BORDER = "#000"
LINK_COLOR = "#555"
# Error bins: upper bound as a share of tol, color.
BINS = ((0.25, "#2a9d3a"), (0.5, "#a6c832"), (1.0, "#f08c00"), (math.inf, "#d62728"))
UNMATCHED_COLOR = "#d62728"
GOLDEN = 0.618033988749895


@dataclass(frozen=True)
class Piece:
    edge: int
    s0: float  # m along Edge.line from node a; s0 > s1 runs b to a
    s1: float


@dataclass(frozen=True)
class Sample:
    xy: Xy
    d: float | None  # distance to its picked candidate, None when unmatched


@dataclass(frozen=True)
class Match:
    pattern_id: str
    parts: list[list[Sample]]  # per shape piece inside the raster
    runs: list[list[Piece]]  # per unbroken stretch of matched samples
    bridged: list[float]  # m of shape per unmatched gap a run carries across


@dataclass(frozen=True)
class Snap:
    edge: int
    s: float
    xy: Xy
    d: float  # from the stop


@dataclass(frozen=True)
class Matched:
    skeleton: Skeleton
    matches: dict[str, Match]
    stops: dict[str, Snap]  # pair groups at their merged point
    groups: list[tuple[tuple[str, ...], Snap]]  # merged pair groups
    split: list[tuple[str, ...]]  # pair groups over several edges
    net: "Net"
    params: dict  # resolved match params


@dataclass(frozen=True)
class Cands:
    edge: np.ndarray  # (k,) edge ids
    s: np.ndarray  # (k,)
    d: np.ndarray  # (k,)


class Net:
    """The skeleton's edges as segment arrays and node distances."""

    def __init__(self, sk: Skeleton) -> None:
        self.sk = sk
        self.length = {e.id: length(e.line) for e in sk.edges.values()}
        self.cum: dict[int, np.ndarray] = {}
        a, b, seg_edge, seg_s, self.seg_range = [], [], [], [], {}
        for e in sk.edges.values():
            pts = np.asarray(e.line, dtype=float)
            steps = np.hypot(*np.diff(pts, axis=0).T)
            cum = np.concatenate([[0.0], np.cumsum(steps)])
            self.cum[e.id] = cum
            lo = len(seg_edge)
            a.extend(pts[:-1])
            b.extend(pts[1:])
            seg_edge.extend([e.id] * (len(pts) - 1))
            seg_s.extend(cum[:-1])
            self.seg_range[e.id] = (lo, len(seg_edge))
        self.a = np.asarray(a)
        self.b = np.asarray(b)
        self.seg_edge = np.asarray(seg_edge)
        self.seg_s = np.asarray(seg_s)
        self.tree = cKDTree((self.a + self.b) / 2)
        self.half = float(np.hypot(*(self.b - self.a).T).max()) / 2

        self.ix = {n: k for k, n in enumerate(sk.nodes)}
        self.node = list(sk.nodes)
        weights = np.full((len(self.ix), len(self.ix)), np.inf)
        self.hop: dict[tuple[int, int], int] = {}
        for e in sk.edges.values():
            if e.a == e.b:
                continue
            i, j, w = self.ix[e.a], self.ix[e.b], self.length[e.id]
            if w < weights[i, j]:
                weights[i, j] = weights[j, i] = w
                self.hop[(e.a, e.b)] = self.hop[(e.b, e.a)] = e.id
        graph = csgraph_from_dense(weights, null_value=np.inf)
        self.dist, self.pred = dijkstra(graph, directed=False, return_predecessors=True)

    def ends(self, c: Cands) -> tuple[np.ndarray, np.ndarray]:
        """(k, 2) node indices of each candidate's edge ends, and the
        distances to them."""
        edges = [self.sk.edges[int(e)] for e in c.edge]
        nodes = np.array([(self.ix[e.a], self.ix[e.b]) for e in edges])
        lens = np.array([self.length[e.id] for e in edges])
        return nodes, np.stack([c.s, lens - c.s], axis=1)

    def candidates(self, pts: np.ndarray, radius: float) -> list[Cands]:
        """Per point, the nearest point of every edge within radius."""
        hits = self.tree.query_ball_point(pts, radius + self.half)
        pi = np.concatenate([np.full(len(h), k) for k, h in enumerate(hits)])
        si = np.concatenate([np.asarray(h, dtype=int) for h in hits])
        out = [Cands(np.empty(0, int), np.empty(0), np.empty(0)) for _ in pts]
        if not len(si):
            return out
        p, a, b = pts[pi], self.a[si], self.b[si]
        ab = b - a
        n = (ab * ab).sum(axis=1)
        t = np.clip(((p - a) * ab).sum(axis=1) / np.where(n > 0, n, 1), 0, 1)
        q = a + t[:, None] * ab
        d = np.hypot(*(p - q).T)
        keep = d <= radius
        pi, si, d, t = pi[keep], si[keep], d[keep], t[keep]
        edge = self.seg_edge[si]
        s = self.seg_s[si] + t * np.sqrt(n[keep])
        # Nearest per (point, edge): sort by point, edge, d and keep firsts.
        order = np.lexsort((d, edge, pi))
        pi, edge, s, d = pi[order], edge[order], s[order], d[order]
        first = np.ones(len(pi), bool)
        first[1:] = (pi[1:] != pi[:-1]) | (edge[1:] != edge[:-1])
        pi, edge, s, d = pi[first], edge[first], s[first], d[first]
        cuts = np.searchsorted(pi, np.arange(len(pts) + 1))
        for k in range(len(pts)):
            lo, hi = cuts[k], cuts[k + 1]
            if hi > lo:
                out[k] = Cands(edge[lo:hi], s[lo:hi], d[lo:hi])
        return out

    def route(self, c1: Cands, c2: Cands) -> np.ndarray:
        """(k, m) graph distances between two candidate sets."""
        n1, o1 = self.ends(c1)
        n2, o2 = self.ends(c2)
        via = (
            o1[:, :, None, None]
            + self.dist[n1[:, :, None, None], n2[None, None, :, :]]
            + o2[None, None, :, :]
        ).min(axis=(1, 3))
        same = c1.edge[:, None] == c2.edge[None, :]
        return np.where(same, np.abs(c1.s[:, None] - c2.s[None, :]), via)

    def connect(self, e1: int, s1: float, e2: int, s2: float) -> list[Piece]:
        """Pieces from (e1, s1) to (e2, s2) along the shortest path."""
        if e1 == e2:
            return [Piece(e1, s1, s2)]
        x, y = self.sk.edges[e1], self.sk.edges[e2]
        l1, l2 = self.length[e1], self.length[e2]
        best = min(
            (o1 + self.dist[self.ix[u], self.ix[v]] + o2, u, v, t1, t2)
            for u, o1, t1 in ((x.a, s1, 0.0), (x.b, l1 - s1, l1))
            for v, o2, t2 in ((y.a, s2, 0.0), (y.b, l2 - s2, l2))
        )
        _, u, v, t1, t2 = best
        pieces = [Piece(e1, s1, t1)]
        path = [self.ix[v]]
        while path[-1] != self.ix[u]:
            path.append(int(self.pred[self.ix[u], path[-1]]))
        nodes = [self.node[k] for k in reversed(path)]
        for p, q in pairwise(nodes):
            e = self.hop[(p, q)]
            full = self.length[e]
            fwd = self.sk.edges[e].a == p
            pieces.append(Piece(e, 0.0 if fwd else full, full if fwd else 0.0))
        pieces.append(Piece(e2, t2, s2))
        return pieces

    def at(self, edge: int, s: float) -> Xy:
        line = self.sk.edges[edge].line
        cum = self.cum[edge]
        k = int(np.clip(np.searchsorted(cum, s) - 1, 0, len(line) - 2))
        span = cum[k + 1] - cum[k]
        t = (s - cum[k]) / span if span else 0.0
        (ax, ay), (bx, by) = line[k], line[k + 1]
        return ax + t * (bx - ax), ay + t * (by - ay)

    def nearest(self, p: Xy, edges: set[int]) -> Snap | None:
        """Nearest point to p on the given edges."""
        idx = np.concatenate(
            [np.arange(*self.seg_range[e]) for e in sorted(edges)] or [[]]
        ).astype(int)
        if not len(idx):
            return None
        a, b = self.a[idx], self.b[idx]
        ab = b - a
        n = (ab * ab).sum(axis=1)
        pt = np.asarray(p)
        t = np.clip(((pt - a) * ab).sum(axis=1) / np.where(n > 0, n, 1), 0, 1)
        q = a + t[:, None] * ab
        d = np.hypot(*(pt - q).T)
        k = int(d.argmin())
        s = float(self.seg_s[idx[k]] + t[k] * math.sqrt(n[k]))
        return Snap(
            int(self.seg_edge[idx[k]]), s, (float(q[k][0]), float(q[k][1])), float(d[k])
        )


def clip(line: tuple[Xy, ...], box: Box) -> list[list[Xy]]:
    """The line's pieces inside box (Liang-Barsky per segment)."""
    x0, y0, x1, y1 = box
    parts: list[list[Xy]] = []
    cur: list[Xy] = []
    for (ax, ay), (bx, by) in pairwise(line):
        dx, dy = bx - ax, by - ay
        t0, t1 = 0.0, 1.0
        inside = True
        for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
            if p == 0:
                if q < 0:
                    inside = False
                    break
                continue
            r = q / p
            if p < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
        if not inside or t0 > t1:
            if cur:
                parts.append(cur)
                cur = []
            continue
        start = (ax + t0 * dx, ay + t0 * dy)
        end = (ax + t1 * dx, ay + t1 * dy)
        if not cur:
            cur = [start]
        cur.append(end)
        if t1 < 1:
            parts.append(cur)
            cur = []
    if cur:
        parts.append(cur)
    return [p for p in parts if len(p) > 1 and length(p) > 0]


def resample(line: list[Xy], step: float) -> np.ndarray:
    """Points every step m along line, its end included."""
    pts = np.asarray(line, dtype=float)
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    at = np.append(np.arange(0, cum[-1], step), cum[-1])
    return np.stack([np.interp(at, cum, pts[:, 0]), np.interp(at, cum, pts[:, 1])], 1)


def viterbi(
    net: Net, pts: np.ndarray, cands: list[Cands], detour: float, jump: float
) -> list[list[tuple[int, int]]]:
    """Runs of (sample index, picked candidate index); samples without
    candidates are skipped up to jump m of shape, a longer gap or a step with
    no graph path ends a run."""
    cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    runs: list[list[tuple[int, int]]] = []
    cost: np.ndarray | None = None
    back: list[np.ndarray] = []
    seen: list[int] = []  # the run's matched sample indices

    def close() -> None:
        if cost is None:
            return
        pick = [int(cost.argmin())]
        for b in reversed(back):
            pick.append(int(b[pick[-1]]))
        pick.reverse()
        runs.append(list(zip(seen, pick, strict=True)))

    for k, c in enumerate(cands):
        if not len(c.edge):
            if cost is not None and cum[k] - cum[seen[-1]] > jump:
                close()
                cost = None
            continue
        if cost is None:
            cost, back, seen = c.d.copy(), [], [k]
            continue
        last = seen[-1]
        straight = float(cum[k] - cum[last])
        total = (
            cost[:, None]
            + detour * np.abs(net.route(cands[last], c) - straight)
            + c.d[None, :]
        )
        if not np.isfinite(total).any():
            close()
            cost, back, seen = c.d.copy(), [], [k]
            continue
        back.append(total.argmin(axis=0))
        cost = total.min(axis=0)
        seen.append(k)
    close()
    return runs


def join(pieces: list[Piece]) -> list[Piece]:
    """Drop empty pieces and merge neighbors running on along one edge."""
    out: list[Piece] = []
    for p in pieces:
        if abs(p.s1 - p.s0) < 1e-6:
            continue
        last = out[-1] if out else None
        if (
            last
            and last.edge == p.edge
            and abs(last.s1 - p.s0) < 1e-6
            and (last.s1 > last.s0) == (p.s1 > p.s0)
        ):
            out[-1] = Piece(p.edge, last.s0, p.s1)
        else:
            out.append(p)
    return out


def match(net: Net, pattern: Pattern, params: dict) -> Match:
    parts, runs, bridged = [], [], []
    for line in clip(pattern.line, net.sk.grid.box()):
        pts = resample(line, params["step"])
        cands = net.candidates(pts, params["radius"])
        d: list[float | None] = [None] * len(pts)
        for run in viterbi(net, pts, cands, params["detour"], params["jump"]):
            pieces = []
            for (k1, c1), (k2, c2) in pairwise(run):
                if k2 > k1 + 1:
                    bridged.append(
                        float(np.hypot(*np.diff(pts[k1 : k2 + 1], axis=0).T).sum())
                    )
                a, b = cands[k1], cands[k2]
                pieces += net.connect(
                    int(a.edge[c1]), float(a.s[c1]), int(b.edge[c2]), float(b.s[c2])
                )
            for k, c in run:
                d[k] = float(cands[k].d[c])
            if len(run) == 1:
                k, c = run[0]
                s = float(cands[k].s[c])
                pieces = [Piece(int(cands[k].edge[c]), s, s)]
            runs.append(join(pieces) or pieces[:1])
        parts.append(
            [
                Sample((float(x), float(y)), dk)
                for (x, y), dk in zip(pts, d, strict=True)
            ]
        )
    return Match(pattern.id, parts, runs, bridged)


def snap_stops(
    net: Net, raw: Raw, matches: dict[str, Match], found: Pairs
) -> tuple[dict[str, Snap], list, list, list[str]]:
    """Each stop's snap, merged pair groups, split groups, and stops with no
    matched edge."""
    edges: dict[str, set[int]] = defaultdict(set)
    for p in raw.patterns:
        used = {pc.edge for run in matches[p.id].runs for pc in run}
        for s in p.stop_ids:
            edges[s] |= used
    x0, y0, x1, y1 = net.sk.grid.box()
    stops: dict[str, Snap] = {}
    lost = []
    for stop_id, (x, y) in raw.stops.items():
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        snap = net.nearest((x, y), edges[stop_id])
        if snap is None:
            lost.append(stop_id)
        else:
            stops[stop_id] = snap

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
    for s in root:
        members[find(s)].append(s)
    groups, split = [], []
    for ids in members.values():
        ids = sorted(ids)
        if any(s not in stops for s in ids):
            continue
        on = {stops[s].edge for s in ids}
        if len(on) > 1:
            split.append(tuple(ids))
            continue
        edge = on.pop()
        s = sum(stops[k].s for k in ids) / len(ids)
        xy = net.at(edge, s)
        groups.append((tuple(ids), Snap(edge, s, xy, 0.0)))
        for k in ids:
            stops[k] = Snap(edge, s, xy, math.dist(raw.stops[k], xy))
    return stops, groups, split, lost


def substring(net: Net, edge: int, lo: float, hi: float) -> list[Xy]:
    """The part of the edge's line between s = lo and s = hi, a to b."""
    line, cum = net.sk.edges[edge].line, net.cum[edge]
    inner = [line[k] for k in range(len(line)) if lo < cum[k] < hi]
    return [net.at(edge, lo), *inner, net.at(edge, hi)]


def offset(line: list[Xy], by: float) -> list[Xy]:
    """The line moved by m to its left (y down), along per-vertex normals."""
    if by == 0 or len(line) < 2:
        return line
    out = []
    for k, (x, y) in enumerate(line):
        nx = ny = 0.0
        for (ax, ay), (bx, by_) in (
            (line[max(k - 1, 0)], line[k]),
            (line[k], line[min(k + 1, len(line) - 1)]),
        ):
            dx, dy = bx - ax, by_ - ay
            n = math.hypot(dx, dy)
            if n:
                nx, ny = nx + dy / n, ny - dx / n
        n = math.hypot(nx, ny) or 1.0
        out.append((x + by * nx / n, y + by * ny / n))
    return out


def colors(route_ids: list[str]) -> dict[str, str]:
    """A hue per route, golden-ratio spaced in sorted id order."""
    out = {}
    for k, r in enumerate(sorted(route_ids)):
        cr, cg, cb = colorsys.hls_to_rgb((k * GOLDEN) % 1, 0.45, 0.75)
        out[r] = f"#{round(cr * 255):02x}{round(cg * 255):02x}{round(cb * 255):02x}"
    return out


def coverage(raw: Raw, matches: dict[str, Match]) -> dict[int, dict[str, list]]:
    """Edge -> route id -> merged covered [lo, hi] intervals."""
    spans: dict[int, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for p in raw.patterns:
        for run in matches[p.id].runs:
            for pc in run:
                spans[pc.edge][p.route_id].append(sorted((pc.s0, pc.s1)))
    for by_route in spans.values():
        for r, ivs in by_route.items():
            merged: list[list[float]] = []
            for lo, hi in sorted(ivs):
                if merged and lo <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], hi)
                else:
                    merged.append([lo, hi])
            by_route[r] = merged
    return spans


def reaches(ivs: list, length: float, end: int, reach: float) -> bool:
    """Whether merged intervals come within reach m of the edge's node a
    (end 0) or b (end 1)."""
    if not ivs:
        return False
    return ivs[-1][1] >= length - reach if end else ivs[0][0] <= reach


def skeleton_layer(sk: Skeleton, width: float, opacity: float) -> str:
    parts = [
        f'<g fill="none" stroke="{SKELETON_COLOR}" stroke-width="{width}"'
        f' stroke-opacity="{opacity}" stroke-linejoin="round">'
    ]
    parts += [f'<path d="{path_d(tuple(e.line))}"/>' for e in sk.edges.values()]
    parts.append("</g>")
    return "".join(parts)


def route_tips(raw: Raw, matches: dict[str, Match]) -> dict[str, str]:
    by_route: dict[str, list[Pattern]] = defaultdict(list)
    for p in raw.patterns:
        by_route[p.route_id].append(p)
    tips = {}
    for r, ps in by_route.items():
        km = sum(
            abs(pc.s1 - pc.s0) for p in ps for run in matches[p.id].runs for pc in run
        )
        ds = [
            s.d
            for p in ps
            for part in matches[p.id].parts
            for s in part
            if s.d is not None
        ]
        err = f"max error {max(ds):.0f} m" if ds else "unmatched"
        tips[r] = f"{ps[0].name}: {len(ps)} patterns, {km / 1000:.1f} km matched, {err}"
    return tips


def routes_panel(
    raw: Raw, net: Net, data: Matched, params: dict, color: dict[str, str]
) -> str:
    w, pitch = params["width"], params["width"] + params["gap"]
    res = net.sk.grid.res
    tips = route_tips(raw, data.matches)
    parts = [
        skeleton_layer(net.sk, 1.0, 1.0),
        f'<g fill="none" stroke-width="{w}" stroke-linecap="butt"'
        ' stroke-linejoin="round">',
    ]
    for edge, by_route in coverage(raw, data.matches).items():
        ids = sorted(by_route)
        for i, r in enumerate(ids):
            by = (i - (len(ids) - 1) / 2) * pitch
            for lo, hi in by_route[r]:
                if hi - lo < 1e-6:
                    continue
                line = offset(simplify(substring(net, edge, lo, hi), res), by)
                parts.append(
                    f'<path data-id="r:{escape(r)}" data-tip="{escape(tips[r])}"'
                    f' stroke="{color[r]}" d="{path_d(tuple(line))}"/>'
                )
    parts.append("</g>")
    parts.append(stop_dots(raw, data, params))
    return "".join(parts)


def stop_dots(raw: Raw, data: Matched, params: dict) -> str:
    grouped = {s for ids, _ in data.groups for s in ids}
    parts = [f'<g fill="#fff" stroke-width="{params["dot"] / 3:.2f}">']
    done = set()
    for stop_id, snap in data.stops.items():
        if stop_id in grouped:
            ids = next(ids for ids, _ in data.groups if stop_id in ids)
            if ids in done:
                continue
            done.add(ids)
            tip = f"pair group {', '.join(ids)} on edge {snap.edge}"
            stroke = GROUP_BORDER
            data_id = f"s:{ids[0]}"
        else:
            tip = f"stop {stop_id} on edge {snap.edge}, {snap.d:.0f} m off"
            stroke = STOP_BORDER
            data_id = f"s:{stop_id}"
        x, y = snap.xy
        parts.append(
            f'<circle data-id="{escape(data_id)}" data-tip="{escape(tip)}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{params["dot"]}" stroke="{stroke}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def bin_color(d: float | None, tol: float) -> str:
    if d is None:
        return "unmatched"
    return next(c for share, c in BINS if d < share * tol or share == math.inf)


def error_panel(raw: Raw, net: Net, data: Matched, params: dict) -> str:
    tol, w = params["tol"], params["width"]
    parts = [
        skeleton_layer(net.sk, 1.0, 0.5),
        f'<g fill="none" stroke-width="{w}" stroke-linecap="round"'
        ' stroke-linejoin="round">',
    ]
    for p in raw.patterns:
        m = data.matches[p.id]
        ds = [s.d for part in m.parts for s in part if s.d is not None]
        tip = (
            f"{p.name} dir {p.direction_id}: mean error"
            f" {sum(ds) / len(ds):.1f} m, max {max(ds):.1f} m"
            if ds
            else f"{p.name} dir {p.direction_id}: unmatched"
        )
        for part in m.parts:
            # Consecutive segments with one bin form one path.
            runs: list[tuple[str, list[Xy]]] = []
            for s, t in pairwise(part):
                worst = None if s.d is None or t.d is None else max(s.d, t.d)
                c = bin_color(worst, tol)
                if runs and runs[-1][0] == c:
                    runs[-1][1].append(t.xy)
                else:
                    runs.append((c, [s.xy, t.xy]))
            for c, pts in runs:
                style = (
                    f'stroke="{UNMATCHED_COLOR}" stroke-dasharray="{w * 2} {w * 2}"'
                    if c == "unmatched"
                    else f'stroke="{c}"'
                )
                parts.append(
                    f'<path data-id="{escape(p.id)}" data-tip="{escape(tip)}"'
                    f' {style} d="{path_d(tuple(pts))}"/>'
                )
    parts.append(
        f'</g><g stroke="{LINK_COLOR}" stroke-width="{params["dot"] / 4:.2f}"'
        ' fill="#fff">'
    )
    for stop_id, snap in data.stops.items():
        (x, y), (sx, sy) = raw.stops[stop_id], snap.xy
        tip = escape(f"stop {stop_id}: {snap.d:.1f} m to its snap on edge {snap.edge}")
        parts.append(
            f'<line data-id="s:{escape(stop_id)}" data-tip="{tip}"'
            f' x1="{x:.1f}" y1="{y:.1f}" x2="{sx:.1f}" y2="{sy:.1f}"/>'
            f'<circle data-id="s:{escape(stop_id)}" data-tip="{tip}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{params["dot"] / 2}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def keys(params: dict) -> dict[str, list[Key]]:
    tol = params["tol"]
    skeleton_row = Key(
        line_swatch(SKELETON_COLOR, 1), "skeleton edge", "every edge of the graph"
    )
    bounds_text = ("0", f"{tol / 4:g}", f"{tol / 2:g}", f"{tol:g}")
    bins = [
        Key(
            line_swatch(c, 4),
            f"error {lo} - {hi} m" if share != math.inf else f"error over {lo} m",
            "sample segments whose worse end is this far from its picked candidate"
            + ("; over tol is a far issue" if share == math.inf else ""),
        )
        for (share, c), lo, hi in zip(
            BINS, bounds_text, (*bounds_text[1:], ""), strict=True
        )
    ]
    return {
        "routes": [
            Key(
                line_swatch("#c0392b", 4),
                "route",
                "the edges a route's patterns are matched onto, in the route's own"
                " color; routes on an edge sit side by side, sorted by route id",
            ),
            Key(
                dot_swatch("#fff", STOP_BORDER),
                "stop",
                "a stop at its snap on the edges its patterns use",
            ),
            Key(
                dot_swatch("#fff", GROUP_BORDER, 2.5),
                "pair group",
                "paired stops merged to one point on their common edge",
            ),
            skeleton_row,
        ],
        "error": [
            *bins,
            Key(
                line_swatch(UNMATCHED_COLOR, 4, "4 4"),
                "unmatched",
                "samples with no edge within radius, or no graph path between",
            ),
            Key(
                line_swatch(LINK_COLOR, 1.5),
                "snap link",
                "from a stop (small dot) to its snapped point",
            ),
            skeleton_row,
        ],
    }


def stretches(part: list[Sample], bad: Callable[[Sample], bool]) -> list[list[Sample]]:
    out, cur = [], []
    for s in part:
        if bad(s):
            cur.append(s)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def issues(raw: Raw, data: Matched, lost: list[str], params: dict) -> list[Issue]:
    tol, step = params["tol"], params["step"]
    out = []
    for p in raw.patterns:
        for part in data.matches[p.id].parts:
            for kind, bad in (
                ("unmatched", lambda s: s.d is None),
                ("far", lambda s: s.d is not None and s.d > tol),
            ):
                for st in stretches(part, bad):
                    pts = [s.xy for s in st]
                    text = f"{p.name} dir {p.direction_id}: {len(st) * step:.0f} m"
                    if kind == "far":
                        text += f", up to {max(s.d for s in st):.0f} m off"
                    out.append(Issue(kind, text, p.id, bounds(pts)))
    for stop_id, snap in data.stops.items():
        if snap.d > tol:
            out.append(
                Issue(
                    "stop",
                    f"stop {stop_id}: {snap.d:.0f} m from its snap",
                    f"s:{stop_id}",
                    bounds([raw.stops[stop_id], snap.xy]),
                )
            )
    for stop_id in lost:
        xy = raw.stops[stop_id]
        out.append(
            Issue(
                "stop", f"stop {stop_id}: no matched edge", f"s:{stop_id}", bounds([xy])
            )
        )
    for ids in data.split:
        edges = sorted({data.stops[s].edge for s in ids})
        out.append(
            Issue(
                "pair",
                f"pair group {', '.join(ids)} on edges {', '.join(map(str, edges))}",
                f"s:{ids[0]}",
                bounds([raw.stops[s] for s in ids]),
            )
        )
    return out


def run(params: dict, raw: Raw, pairs: Pairs, skeleton: Skeleton) -> Result:
    ms = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t) * 1000)
        t = now

    net = Net(skeleton)
    lap("net")
    matches = {p.id: match(net, p, params) for p in raw.patterns}
    lap("match")
    stops, groups, split, lost = snap_stops(net, raw, matches, pairs)
    data = Matched(skeleton, matches, stops, groups, split, net, params)
    lap("snap")
    color = colors(sorted({p.route_id for p in raw.patterns}))
    panels = {
        "routes": routes_panel(raw, net, data, params, color),
        "error": error_panel(raw, net, data, params),
    }
    lap("draw")
    samples = [s for m in matches.values() for part in m.parts for s in part]
    ds = [s.d for s in samples if s.d is not None]
    bridged = [b for m in matches.values() for b in m.bridged]
    stats = {
        "patterns": len(matches),
        "patterns with a gap": sum(
            1 for m in matches.values() if any(s.d is None for p in m.parts for s in p)
        ),
        "samples": len(samples),
        "unmatched km": round((len(samples) - len(ds)) * params["step"] / 1000, 2),
        "mean error m": round(sum(ds) / len(ds), 1) if ds else None,
        "max error m": round(max(ds), 1) if ds else None,
        "bridged gaps": len(bridged),
        "longest bridged m": round(max(bridged), 1) if bridged else None,
        "stops snapped": len(stops),
        "pair groups merged": len(groups),
        "pair groups split": len(split),
    } | ms
    return Result(
        panels, stats, issues(raw, data, lost, params), data, key=keys(params)
    )


STAGE = Stage("match", PARAMS, ("raw", "pairs", "skeleton"), run, __doc__)
