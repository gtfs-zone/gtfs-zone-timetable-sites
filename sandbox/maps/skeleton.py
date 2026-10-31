"""Stage `skeleton`: the centerlines of all pattern shapes, as a graph.

Every pattern's shape is drawn into a raster covering the bbox padded by
`margin`, at `res` m per px, with a round brush `brush` m wide, so the two
directions on one street and overlapping routes become one blob. Thinning
leaves 1 px wide centerlines (the skeleton), traced into nodes and edges:

- node: a group of touching skeleton px with other than 2 neighbors (ends
  have 1, junctions 3 or more), at the group's centroid
- edge: the chain of 2-neighbor px between two nodes, as a polyline from node
  to node through the px centers

Thinning leaves short side branches where the blob has a bump: dead-end
edges under `spur` are pruned, in rounds. Two shapes that pass within brush
of each other without meeting fuse at a neck, and thinning puts a bridge
across it: an edge between two junctions that no shape runs along and no
pattern links within `bridge` x its length. Bridges are removed, then spurs
pruned again. After both, a node with exactly two edges is dissolved and its
edges joined.

Every junction is then a hub: a disk of radius r = style.corner + routes x
(style.width + style.casing), where routes are the distinct routes whose
shapes pass within brush / 2 of it, so r is the room its widest turn needs
(param `arm_r`: routes on its widest arm, style.corner m out). Two hubs
whose disks overlap are merged, the most overlapping pair first, into one
at their members' mean position with the union of their routes and r
recomputed, until no two disks overlap (param `busiest`: then placed at
its members carrying the most routes). Inside a disk shapes are ignored:
edges with both ends in one hub and dead ends that never leave its disk are
removed, and every other edge at a hub becomes a spoke, a straight run from
the hub's center to where it first leaves the disk (the traced line it
replaces is kept per hub, junction out to that point). Two hubs joined by
2 or more edges, under `split` apart between their disks, keep only the
shortest edge, so lines too close to split again share one corridor; a
hub left with under 3 edges is dissolved. A hub with more than 4
arms is zipped: the two neighboring arms (or groups) with the smallest angle
between them are joined until 4 are left, and each group of 2 or more gets a
fork node at r along its mean heading, a straight trunk from the center, and
its arms reattached there; a group whose lines share points out past r
(a far member's spokes, with `busiest`) forks at the last of them instead.

Thinning also pulls a T's junction into its stem, so the through edges dip
toward it: a junction with two ends within `straight` of opposite is moved
onto their fitted line (a 4-way node to where its two straight pairs cross)
and its edges' dips straightened; a moved hub's disk moves with it. Shapes
are cut at the raster edge; nothing outside it is in the graph.
"""

import base64
import io
import math
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise

import numpy as np
from markupsafe import escape
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage.draw import line as draw_line
from skimage.morphology import skeletonize

from sandbox.maps.geo import Box, Xy, bounds
from sandbox.maps.params import Param
from sandbox.maps.raw import Pattern, Raw, path_d
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

PARAMS = (
    Param(
        "margin",
        "float",
        1000.0,
        0,
        5000,
        unit="m",
        help="raster extent past the bbox on each side",
        doc="""
        # Meaning
        How far past raw.bbox the raster reaches. Shapes outside it are cut
        off, so the graph only covers the bbox and this band around it.

        # Calculation
        - The raster box is raw.bbox in m grown by margin on all four sides.
        - Its size in px is ceil(width / res) x ceil(height / res).
        - A shape segment is drawn only where its px fall inside; a route
          leaving the raster ends at its edge, a dead end there.

        # Example
        The default bbox is 2715 x 5566 m; margin 1000 makes the raster
        4715 x 7566 m, 2358 x 3783 px at res 2.
        """,
    ),
    Param(
        "res",
        "float",
        2.0,
        0.5,
        20,
        unit="m/px",
        help="raster px size",
        doc="""
        # Meaning
        The size of one raster px in m: the precision of the skeleton.

        # Calculation
        - px (row r, col c) covers x0 + c res .. x0 + (c + 1) res and the
          same down from y0; its center stands for it in edge polylines.
        - Px count, and so time and memory, grows with 1 / res^2.
        - brush and spur stay in m; in px they are value / res.

        # Example
        res 2 on the default raster is 6.7M px in 1.3 s; res 1 is 26.8M px
        in 7 s; res 4 is 1.7M px with stair steps 4 m tall.
        """,
    ),
    Param(
        "brush",
        "float",
        20.0,
        0,
        200,
        unit="m",
        help="width each shape is drawn with",
        doc="""
        # Meaning
        Shapes within about brush of each other merge into one blob and get
        one centerline. Wide enough to merge the two directions of one
        street and slightly offset shapes of different routes; narrow
        enough to keep parallel streets apart.

        # Calculation
        - Each shape segment is drawn 1 px wide (skimage.draw.line) between
          its points' px.
        - A px is in the mask when its center is within brush / 2 of a drawn
          px (scipy distance_transform_edt), a round brush.
        - Two parallel shapes merge when their gap is under about brush.

        # Example
        brush 20 at res 2: px within 5 px (10 m) of a shape are filled, so
        a blob is 21 px wide around one shape and two shapes 15 m apart make
        one blob about 35 m (18 px) wide. Streets of a one-way pair 60 m
        apart stay separate.
        """,
    ),
    Param(
        "spur",
        "float",
        30.0,
        0,
        500,
        unit="m",
        help="dead-end edges shorter than this are pruned",
        doc="""
        # Meaning
        Removes the short side branches thinning grows at bumps and corners
        of the blob, while keeping real dead ends (termini, the raster edge)
        that are longer.

        # Calculation
        - In rounds: every edge with a node of degree 1 at one end and a
          length (polyline, m) under spur is removed, then nodes left with
          degree 0 are removed and nodes with degree 2 dissolved (their two
          edges joined). Rounds repeat until none is removed.
        - An edge with both ends degree 1 under spur (a small piece) goes too.
        - A self-loop is never a spur.
        - Removed edges are drawn red in the graph panel.

        # Example
        A 12 m branch off a curve's outside is pruned in round 1; its junction
        then has degree 2 and the two halves of the curve become one edge. A
        terminus stub of 80 m stays.
        """,
    ),
    Param(
        "bridge",
        "float",
        1.5,
        0,
        10,
        help="an edge no shape runs along is removed when no pattern links its"
        " ends within this many times its length",
        doc="""
        # Meaning
        Removes bridges: where two shapes pass within brush of each other
        without meeting, their blobs touch at a neck and thinning joins
        them with an edge across it. Short links between the two junctions
        of a real crossing look alike but are kept, since a pattern runs
        from one end to the other.

        # Calculation
        - Runs after spur pruning, on edges between two different nodes of
          degree 3 or more.
        - Every pattern's shape is resampled every res m; each point gets
          its heading (mod 180 deg) between the points 8 m before and after.
          Each edge is resampled and headed the same way.
        - An edge point is covered when a shape point within brush / 2 has a
          heading within 30 deg of it. An edge with under 5% of its points
          covered is one no shape runs along.
        - Such an edge is a bridge unless one pattern has points within
          brush / 2 of node a and of node b that are under bridge x the
          edge's length apart along its shape.
        - Bridges are removed (drawn purple), degree-2 nodes dissolved and
          spurs pruned again.

        # Example
        Where a route turns up to a street it never joins, the 32 m edge
        across the neck has 0% covered and the nearest pattern linking its
        ends runs 6.8 x its length around a loop: removed. A 15 m link at a
        crossing also has 0% covered, but a pattern links its ends 0 m
        apart: kept.
        """,
    ),
    Param(
        "split",
        "float",
        90.0,
        0,
        1000,
        unit="m",
        help="two hubs joined by 2+ edges keep only the shortest when their"
        " disks are under this apart",
        doc="""
        # Meaning
        Where lines go between two hubs on two streets (a one-way pair, a
        loop) and the hubs are too close for them to split and join again,
        they share one corridor. One 45 deg S at style.corner 45 takes
        about 64 m, a split and rejoin about 128 m.

        # Calculation
        - Runs after hubs, before zips, on hubs joined by 2 or more edges.
        - Gap = distance between the hub centers - both r.
        - Gap under split: the shortest edge is kept and the others are
          removed (drawn brown); routes on them match onto the kept one.
        - A hub left with under 3 edges is no longer a hub and is dissolved.

        # Example
        856 / 880: 501 and 504 run west on one street and east on another,
        159 m apart; gap 83 m, so only the 190 m street is kept. 20 / 739
        (gap 100 m) keep both streets.
        """,
    ),
    Param(
        "busiest",
        "bool",
        False,
        help="a merged hub sits at its member junctions carrying the most"
        " routes, not at their mean",
        doc="""
        # Meaning
        A hub merged from two crossings at their mean sits between them,
        where no routes meet. At the busiest crossing, the lines there run
        straight through its stop.

        # Calculation
        - Merging is unchanged: overlap is tested at the members' mean.
        - Then each hub of 2+ junctions moves to the mean of its members
          with the most routes within brush / 2; r is unchanged, so a far
          member can end up outside the disk.

        # Example
        1102 (207 / 211, 208 m apart, 5 / 6 routes): off, at (-640, 304) on
        the avenue between them; on, at 211 (-571, 382), the lower crossing,
        with 207 outside its disk.
        """,
    ),
    Param(
        "arm_r",
        "bool",
        False,
        help="a hub's r counts the routes on its widest arm, not all routes near it",
        doc="""
        # Meaning
        At a crossing, all routes near the junction add both streets'
        bundles, but a turn only carries one arm's bundle across the other
        street. Counting the widest arm keeps two nearby crossings from
        merging over a few m of overlap.

        # Calculation
        - Per junction: for each edge, the point style.corner m out along
          it; its routes are those with shapes within brush / 2 of that
          point that are also near the junction. k = the most on one edge.
        - r = style.corner + k x pitch. A merged hub takes the largest k of
          its members.

        # Example
        207 (5 routes, widest arm 4) r 100 -> 89; 211 (6, widest 5) 111 ->
        100. 89 + 100 = 189 < 208 m apart: two crossings, not one hub with a
        zip fork on 207.
        """,
    ),
    Param(
        "straight",
        "float",
        20.0,
        0,
        90,
        unit="deg",
        help="a junction with two ends within this of straight is moved onto"
        " their line",
        doc="""
        # Meaning
        Thinning pulls a T's junction into its stem: the largest disk inside
        the blob there touches the far wall and the two inner corners, so it
        sits about blob width / 8 off the through street, and the through
        edges dip toward it for about width / 2 on each side. This moves the
        junction back onto the line its straight ends run along, and
        straightens the dips.

        # Calculation
        - Runs after hubs and zips, on nodes of degree 3 or 4 without
          self-loops; a moved hub's disk center moves with it.
        - Each end gets a line fitted (SVD) to its edge points from
          brush / 2 to 2 x brush out, cut at its length - brush / 2; an end
          with under 3 points there has no fit.
        - Ends a and b are straight when their fitted directions out of the
          node are within straight deg of opposite. Their line goes through
          the mean of the two fits' centers along the mean direction.
        - Degree 4 with both pairs of a split straight: the node moves to
          where the two lines cross. Otherwise, with a straight pair (the
          straightest), to the foot of the node on its line.
        - A move over brush / 2 is a real offset, not a dip: the node is
          left and counted as skipped.
        - Each straight end's edge at a moved node drops its points under
          brush from it and starts with a straight run from the new
          position; other ends, and edges no longer than brush, only have
          their end point moved.
        - Moves are drawn green, from the old position to the new.

        # Example
        At stop 143 (9 / 55 east-west, the 39 turning south) the traced node
        sits 6.5 m off the 9 / 55 shapes, its two through ends 3 deg off
        straight: it moves 5.5 m north onto their line and edges 366 / 382
        lose their dips. On the default bbox 93 such T nodes are a median
        5.5 m off their line, worst 14.6 m.
        """,
    ),
    Param(
        "line",
        "float",
        3.0,
        0,
        50,
        unit="m",
        help="graph edge stroke width",
        doc="""
        # Meaning
        Drawing only: the stroke width of edges, spurs and removed edges in the
        graph panel.

        # Calculation
        SVG stroke-width in m, scaling with zoom.

        # Example
        3 m at 2 m/px is 1.5 px on the phone.
        """,
    ),
    Param(
        "node",
        "float",
        4.0,
        0,
        50,
        unit="m",
        help="graph node radius",
        doc="""
        # Meaning
        Drawing only: the radius of node dots in the graph panel.

        # Calculation
        SVG r in m, scaling with zoom; hubs of several junctions get a
        thicker ring.

        # Example
        4 m at 2 m/px is a 4 px wide dot on the phone.
        """,
    ),
)

MASK_RGB = (60, 120, 200)
GRAY = "#888"
EDGE_COLOR = "#1f4e9a"
SPUR_COLOR = "#d62728"
MERGED_COLOR = "#ff8c00"
BRIDGE_COLOR = "#9467bd"
PARALLEL_COLOR = "#8c564b"
REFIT_COLOR = "#2ca02c"
HUB_COLOR = "#e377c2"
FORK_COLOR = "#17becf"
NODE_PX_RGB = (214, 39, 40)
EXTENT_COLOR = "#555"
# px offsets of the 8 neighbors.
AROUND = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
# Bridge test: heading taken over +-HEADING_WIN m, a shape point within
# PARALLEL deg covers an edge point, an edge under BARE covered is bare.
HEADING_WIN = 8.0
PARALLEL = 30.0
BARE = 0.05
# The three ways to split a 4-way node's ends into two pairs.
SPLITS = (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2)))

type Px = tuple[int, int]


@dataclass(frozen=True)
class Grid:
    x0: float
    y0: float
    res: float
    rows: int
    cols: int

    def xy(self, r: float, c: float) -> Xy:
        return self.x0 + (c + 0.5) * self.res, self.y0 + (r + 0.5) * self.res

    def px(self, p: Xy) -> tuple[float, float]:
        """(row, col) of point p, fractional."""
        return (p[1] - self.y0) / self.res - 0.5, (p[0] - self.x0) / self.res - 0.5

    def box(self) -> Box:
        return (
            self.x0,
            self.y0,
            self.x0 + self.cols * self.res,
            self.y0 + self.rows * self.res,
        )


@dataclass
class Node:
    id: int
    xy: Xy
    members: int = 1  # traced nodes merged into it
    ring: bool = False  # placed on a ring that had no node
    old: Xy | None = None  # position before refit moved it


@dataclass
class Edge:
    id: int
    a: int
    b: int
    line: list[Xy]  # m, from a to b
    px: int  # chain px


@dataclass
class Graph:
    nodes: dict[int, Node] = field(default_factory=dict)
    edges: dict[int, Edge] = field(default_factory=dict)
    inc: dict[int, list[int]] = field(default_factory=dict)  # node -> edge ids
    next_id: int = 0

    def add_node(self, xy: Xy, members: int = 1, ring: bool = False) -> int:
        n = self.next_id
        self.next_id += 1
        self.nodes[n] = Node(n, xy, members, ring)
        self.inc[n] = []
        return n

    def add_edge(self, a: int, b: int, line: list[Xy], px: int) -> int:
        e = self.next_id
        self.next_id += 1
        self.edges[e] = Edge(e, a, b, line, px)
        self.inc[a].append(e)
        self.inc[b].append(e)
        return e

    def remove_edge(self, e: int) -> Edge:
        edge = self.edges.pop(e)
        self.inc[edge.a].remove(e)
        self.inc[edge.b].remove(e)
        return edge

    def remove_node(self, n: int) -> None:
        del self.nodes[n]
        del self.inc[n]

    def degree(self, n: int) -> int:
        return len(self.inc[n])

    def dissolve(self) -> None:
        """Remove degree-0 nodes; join the two edges of each degree-2 node."""
        for n in list(self.nodes):
            if self.degree(n) == 0:
                self.remove_node(n)
            elif self.degree(n) == 2 and len(set(self.inc[n])) == 2:
                e1, e2 = (self.remove_edge(e) for e in list(self.inc[n]))
                l1 = e1.line if e1.b == n else e1.line[::-1]
                l2 = e2.line if e2.a == n else e2.line[::-1]
                a = e1.a if e1.b == n else e1.b
                b = e2.b if e2.a == n else e2.a
                self.remove_node(n)
                self.add_edge(a, b, l1 + l2[1:], e1.px + e2.px + 1)


@dataclass(frozen=True)
class Skeleton:
    grid: Grid
    nodes: dict[int, Node]
    edges: dict[int, Edge]
    spurs: list[list[Xy]]
    bridges: list[list[Xy]]
    merged: list[list[Xy]]  # edges removed inside hub disks
    hubs: dict[int, "Hub"]
    forks: dict[int, int]  # zip fork node -> its hub
    rings: list[int]  # artificial node ids on rings
    params: dict  # resolved skeleton params
    # hub -> its edges' lines inside the disk, junction out to the first
    # point past r, as traced (before zip and refit)
    inner: dict[int, list[list[Xy]]]
    parallel: list[list[Xy]]  # edges removed beside a kept one between two hubs


def length(line: list[Xy]) -> float:
    return sum(math.dist(p, q) for p, q in pairwise(line))


def grid(box: Box, margin: float, res: float) -> Grid:
    x0, y0, x1, y1 = box
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    return Grid(x0, y0, res, math.ceil((y1 - y0) / res), math.ceil((x1 - x0) / res))


def rasterize(patterns: tuple[Pattern, ...], g: Grid, brush: float) -> np.ndarray:
    """Mask of px within brush / 2 of any pattern's shape."""
    drawn = np.zeros((g.rows, g.cols), dtype=bool)
    for p in patterns:
        pts = [g.px(q) for q in p.line]
        for (r0, c0), (r1, c1) in pairwise(pts):
            if (
                max(r0, r1) < 0
                or min(r0, r1) >= g.rows
                or max(c0, c1) < 0
                or min(c0, c1) >= g.cols
            ):
                continue
            rr, cc = draw_line(round(r0), round(c0), round(r1), round(c1))
            inside = (rr >= 0) & (rr < g.rows) & (cc >= 0) & (cc < g.cols)
            drawn[rr[inside], cc[inside]] = True
    if not drawn.any():
        raise ValueError("no pattern shape inside the raster")
    return ndimage.distance_transform_edt(~drawn) <= brush / 2 / g.res


def neighbors(skel: np.ndarray) -> np.ndarray:
    """Count of 8-neighbors in the skeleton, per skeleton px (0 elsewhere)."""
    kernel = np.ones((3, 3), dtype=np.uint8)
    kernel[1, 1] = 0
    return ndimage.convolve(skel.astype(np.uint8), kernel, mode="constant") * skel


def trace(skel: np.ndarray, g: Grid) -> Graph:
    """Nodes at groups of non-2-neighbor px, edges along the chains between."""
    on = {(int(r), int(c)) for r, c in zip(*np.nonzero(skel), strict=True)}
    count = neighbors(skel)
    node_px = skel & (count != 2)
    labels, n = ndimage.label(node_px, structure=np.ones((3, 3)))
    graph = Graph()
    centers = ndimage.center_of_mass(node_px, labels, range(1, n + 1))
    ids = [graph.add_node(g.xy(r, c)) for r, c in centers]
    group: dict[Px, int] = {
        (int(r), int(c)): ids[labels[r, c] - 1]
        for r, c in zip(*np.nonzero(node_px), strict=True)
    }

    def around(p: Px) -> list[Px]:
        return [q for dr, dc in AROUND if (q := (p[0] + dr, p[1] + dc)) in on]

    seen: set[Px] = set()

    def walk(start: Px, first: Px) -> tuple[list[Px], Px]:
        """Chain px from first away from start, and the px it stops at."""
        chain, prev, cur = [first], start, first
        seen.add(first)
        while True:
            nxt = next(q for q in around(cur) if q != prev)
            if nxt in group or nxt in seen:
                return chain, nxt
            chain.append(nxt)
            seen.add(nxt)
            prev, cur = cur, nxt

    for p, a in group.items():
        for q in around(p):
            if q in group or q in seen:
                continue
            chain, end = walk(p, q)
            if end not in group:
                raise ValueError(f"chain from px {p} runs into a traced chain at {end}")
            b = group[end]
            if a == b and len(chain) <= 2:
                continue
            line = [graph.nodes[a].xy, *(g.xy(*c) for c in chain), graph.nodes[b].xy]
            graph.add_edge(a, b, line, len(chain))
    for p in sorted(on - seen - group.keys()):
        if p in seen:
            continue
        seen.add(p)
        a = graph.add_node(g.xy(*p), ring=True)
        chain, _ = walk(p, around(p)[0])
        line = [g.xy(*p), *(g.xy(*c) for c in chain), g.xy(*p)]
        graph.add_edge(a, a, line, len(chain) + 1)
    graph.dissolve()
    return graph


def prune(graph: Graph, spur: float) -> list[list[Xy]]:
    """Remove dead-end edges under spur in rounds; their lines."""
    spurs = []
    while True:
        cut = [
            e.id
            for e in graph.edges.values()
            if e.a != e.b
            and min(graph.degree(e.a), graph.degree(e.b)) == 1
            and length(e.line) < spur
        ]
        if not cut:
            return spurs
        spurs.extend(graph.remove_edge(e).line for e in cut)
        graph.dissolve()


def headings(
    line: list[Xy] | tuple[Xy, ...], step: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points every step m along line, their m along it and their heading
    (deg mod 180) between the points HEADING_WIN before and after."""
    pts = np.asarray(line, dtype=float)
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
    s = np.arange(0.0, along[-1] + 1e-9, step)

    def at(t: np.ndarray) -> np.ndarray:
        t = np.clip(t, 0.0, along[-1])
        return np.c_[np.interp(t, along, pts[:, 0]), np.interp(t, along, pts[:, 1])]

    dx, dy = (at(s + HEADING_WIN) - at(s - HEADING_WIN)).T
    return at(s), s, np.degrees(np.arctan2(dy, dx)) % 180


@dataclass(frozen=True)
class ShapePoints:
    """Every pattern's shape resampled every res m, with each point's m along
    its shape, heading and pattern index, in a KD-tree."""

    s: np.ndarray
    heading: np.ndarray
    owner: np.ndarray
    tree: cKDTree


def shape_points(patterns: tuple[Pattern, ...], res: float) -> ShapePoints:
    xy, s, heading, owner = [], [], [], []
    for k, p in enumerate(patterns):
        q, sq, hq = headings(p.line, res)
        xy.append(q)
        s.append(sq)
        heading.append(hq)
        owner.append(np.full(len(sq), k))
    xy_, s_, heading_, owner_ = (np.concatenate(a) for a in (xy, s, heading, owner))
    return ShapePoints(s_, heading_, owner_, cKDTree(xy_))


def bridges(
    graph: Graph, pts: ShapePoints, res: float, brush: float, ratio: float
) -> list[list[Xy]]:
    """Remove edges between junctions that no shape runs along and no
    pattern links within ratio x their length; their lines."""
    s_, heading_, owner_, tree = pts.s, pts.heading, pts.owner, pts.tree
    r = brush / 2

    def bare(line: list[Xy]) -> bool:
        q, _, hq = headings(line, res)
        covered = sum(
            bool(near) and np.abs((heading_[near] - h + 90) % 180 - 90).min() < PARALLEL
            for near, h in zip(tree.query_ball_point(q, r), hq, strict=True)
        )
        return covered < BARE * len(q)

    def linked(e: Edge) -> bool:
        """Whether one pattern passes near both ends within ratio x length."""
        near_a, near_b = (
            tree.query_ball_point(graph.nodes[n].xy, r) for n in (e.a, e.b)
        )
        at_b: dict[int, list[float]] = {}
        for i in near_b:
            at_b.setdefault(owner_[i], []).append(s_[i])
        limit = ratio * length(e.line)
        return any(
            abs(s_[i] - sb) < limit for i in near_a for sb in at_b.get(owner_[i], [])
        )

    cut = [
        e.id
        for e in graph.edges.values()
        if e.a != e.b
        and min(graph.degree(e.a), graph.degree(e.b)) >= 3
        and bare(e.line)
        and not linked(e)
    ]
    lines = [graph.remove_edge(e).line for e in cut]
    graph.dissolve()
    return lines


@dataclass(frozen=True)
class Hub:
    xy: Xy
    r: float
    members: tuple[int, ...]  # traced junction ids merged into it
    routes: frozenset[str]


def hubs(
    graph: Graph,
    pts: ShapePoints,
    patterns: tuple[Pattern, ...],
    brush: float,
    corner: float,
    pitch: float,
    busiest: bool,
    arm_r: bool,
) -> tuple[dict[int, Hub], list[list[Xy]], dict[int, list[list[Xy]]]]:
    """Merge junctions whose disks overlap, cut every edge at the disks;
    the hubs by node id, the lines of removed edges and each hub's cut-off
    lines (junction out to the first point past r)."""
    junctions = sorted(n for n in graph.nodes if graph.degree(n) >= 3)
    if not junctions:
        return {}, [], {}
    near = pts.tree.query_ball_point([graph.nodes[n].xy for n in junctions], brush / 2)
    groups = [
        ({n}, {patterns[pts.owner[i]].route_id for i in ix})
        for n, ix in zip(junctions, near, strict=True)
    ]

    def center(members: set[int]) -> np.ndarray:
        return np.mean([graph.nodes[m].xy for m in members], axis=0)

    load = {n: len(rs) for (ms, rs) in groups for n in ms}
    # Routes on each junction's widest arm, corner m out along its edges.
    widest = {}
    for (n,), rs in groups:
        ends = [point_at(out_of(graph.edges[e], n), corner) for e in graph.inc[n]]
        widest[n] = max(
            len({patterns[pts.owner[i]].route_id for i in ix} & rs)
            for ix in pts.tree.query_ball_point(ends, brush / 2)
        )

    def radius(members: set[int], rs: set[str]) -> float:
        k = max(widest[m] for m in members) if arm_r else len(rs)
        return corner + k * pitch

    xy = np.array([center(m) for m, _ in groups])
    r = np.array([radius(m, rs) for m, rs in groups])
    while True:
        gap = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1)) - r[:, None] - r
        np.fill_diagonal(gap, np.inf)
        i, j = np.unravel_index(np.argmin(gap), gap.shape)
        if gap[i, j] >= 0:
            break
        i, j = min(i, j), max(i, j)
        members, rs = groups[i][0] | groups[j][0], groups[i][1] | groups[j][1]
        groups[i] = (members, rs)
        xy[i], r[i] = center(members), radius(members, rs)
        del groups[j]
        xy, r = np.delete(xy, j, axis=0), np.delete(r, j)

    out: dict[int, Hub] = {}
    for (members, rs), c, rad in zip(groups, xy, r, strict=True):
        if busiest and len(members) > 1:
            top = max(load[m] for m in members)
            c = center({m for m in members if load[m] == top})
        p = (float(c[0]), float(c[1]))
        if len(members) == 1:
            (n,) = members
            node = graph.nodes[n]
        else:
            n = graph.add_node(p, sum(graph.nodes[m].members for m in members))
            node = graph.nodes[n]
            for e in {e for m in members for e in graph.inc[m]}:
                edge = graph.remove_edge(e)
                a = n if edge.a in members else edge.a
                b = n if edge.b in members else edge.b
                graph.add_edge(a, b, list(edge.line), edge.px)
            for m in members:
                graph.remove_node(m)
        node.xy = p
        out[n] = Hub(p, float(rad), tuple(sorted(members)), frozenset(rs))

    removed = []
    inner: dict[int, list[list[Xy]]] = {}
    for e in list(graph.edges.values()):
        ha, hb = out.get(e.a), out.get(e.b)
        if not ha and not hb:
            continue
        line = e.line
        i, j = 0, len(line)
        if ha:
            i = next((k for k, q in enumerate(line) if math.dist(q, ha.xy) >= ha.r), j)
        if hb:
            out_b = (k for k, q in enumerate(line[::-1]) if math.dist(q, hb.xy) >= hb.r)
            j -= next(out_b, j)
        middle = line[i:j]
        if e.a == e.b or (not middle and not (ha and hb)):
            # A link within one hub, or a dead end inside its disk.
            removed.append(graph.remove_edge(e.id).line)
            continue
        if ha and middle:
            inner.setdefault(e.a, []).append(list(line[: i + 1]))
        if hb and middle:
            inner.setdefault(e.b, []).append(list(line[j - 1 :][::-1]))
        e.line = [*([ha.xy] if ha else []), *middle, *([hb.xy] if hb else [])]
    graph.dissolve()
    for n in [n for n in out if n not in graph.nodes or graph.degree(n) < 3]:
        del out[n]
    return out, removed, {n: inner.get(n, []) for n in out}


def merge_parallel(
    graph: Graph,
    hub: dict[int, Hub],
    inner: dict[int, list[list[Xy]]],
    split: float,
) -> list[list[Xy]]:
    """Keep only the shortest of 2+ edges between two hubs whose disks are
    under split apart; drop hubs left under 3 edges. The removed lines."""
    between: dict[tuple[int, int], list[Edge]] = {}
    for e in graph.edges.values():
        if e.a != e.b and e.a in hub and e.b in hub:
            between.setdefault((min(e.a, e.b), max(e.a, e.b)), []).append(e)
    removed = []
    for (a, b), es in sorted(between.items()):
        gap = math.dist(hub[a].xy, hub[b].xy) - hub[a].r - hub[b].r
        if len(es) < 2 or gap >= split:
            continue
        keep = min(es, key=lambda e: length(e.line))
        removed += [graph.remove_edge(e.id).line for e in es if e is not keep]
    graph.dissolve()
    for n in [n for n in hub if n not in graph.nodes or graph.degree(n) < 3]:
        del hub[n]
        del inner[n]
    return removed


def zip_arms(graph: Graph, hub: dict[int, Hub], fork: float) -> dict[int, int]:
    """Join a hub's arms beyond 4 into forks at r, at most 3 arms each; fork
    node -> hub."""
    half = math.cos(math.radians(fork / 2))
    forks = {}
    for n, h in hub.items():
        es = graph.inc[n]
        if len(es) <= 4:
            continue
        if any(graph.edges[e].a == graph.edges[e].b for e in es):
            raise ValueError(f"hub {n}: a self-loop among more than 4 arms")
        c = np.asarray(h.xy)
        arms = [[e] for e in es]
        while len(arms) > 4:
            th = sorted((math.atan2(*arm_heading(graph, n, a)[::-1]), a) for a in arms)
            gaps = sorted(
                ((th[(k + 1) % len(th)][0] - th[k][0]) % math.tau, k)
                for k in range(len(th))
                if len(th[k][1]) + len(th[(k + 1) % len(th)][1]) <= 3
            )
            if not gaps:
                raise ValueError(f"hub {n}: {len(es)} arms do not zip into 4")
            k = gaps[0][1]
            a, b = th[k][1], th[(k + 1) % len(th)][1]
            arms = [x for _, x in th if x is not a and x is not b] + [a + b]
        for ids in arms:
            if len(ids) < 2:
                continue
            u = arm_heading(graph, n, ids)
            fp = c + u * h.r
            # Arms that share a run out past r fork where they part.
            shared = shared_run(graph, n, ids)
            along = bool(np.linalg.norm(shared[-1] - c) > h.r)
            if along:
                fp = shared[-1]
            f = graph.add_node((float(fp[0]), float(fp[1])))
            for e in ids:
                edge = graph.remove_edge(e)
                line = out_of(edge, n)
                k = len(shared) if along else branch_start(line, c, fp, u, h.r, half)
                pts = [graph.nodes[f].xy, *((float(x), float(y)) for x, y in line[k:])]
                far = edge.b if edge.a == n else edge.a
                graph.add_edge(f, far, pts, edge.px)
            trunk = [(float(x), float(y)) for x, y in shared[:-1]] if along else [h.xy]
            graph.add_edge(n, f, [*trunk, graph.nodes[f].xy], 0)
            forks[f] = n
    return forks


def shared_run(graph: Graph, n: int, ids: list[int]) -> np.ndarray:
    """The points the arms' lines share from node n before they part."""
    lines = [out_of(graph.edges[e], n) for e in ids]
    k = 1
    while all(len(ln) > k for ln in lines) and all(
        np.array_equal(ln[k], lines[0][k]) for ln in lines[1:]
    ):
        k += 1
    return lines[0][:k]


def arm_heading(graph: Graph, n: int, ids: list[int]) -> np.ndarray:
    """Unit heading from node n toward the mean of its arms' first points
    past the center (their points at r)."""
    c = np.asarray(graph.nodes[n].xy)
    u = sum(out_of(graph.edges[e], n)[1] - c for e in ids)
    return u / np.linalg.norm(u)


def branch_start(
    line: np.ndarray,
    c: np.ndarray,
    fp: np.ndarray,
    u: np.ndarray,
    r: float,
    half: float,
) -> int:
    """Index of a zipped arm's first point past r that lies ahead of its fork
    fp within acos(half) of the trunk heading u, or 2 r from the center c;
    else its last point."""
    for k, q in enumerate(line):
        d = np.linalg.norm(q - c)
        if d >= 2 * r or (d > r and np.dot(q - fp, u) >= half * np.linalg.norm(q - fp)):
            return k
    return len(line) - 1


def point_at(line: np.ndarray, d: float) -> np.ndarray:
    """The line's first point at least d m along it, else its last."""
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    return line[min(int(np.searchsorted(s, d)), len(line) - 1)]


def out_of(edge: Edge, n: int) -> np.ndarray:
    """The edge's points from node n."""
    return np.asarray(edge.line if edge.a == n else edge.line[::-1], dtype=float)


def fit(line: np.ndarray, brush: float) -> tuple[np.ndarray, np.ndarray] | None:
    """Center and unit direction (away from line[0]) of the line fitted to
    its points from brush / 2 to 2 x brush along, short of its far end."""
    s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
    on = (s >= brush / 2) & (s <= min(2 * brush, s[-1] - brush / 2))
    if on.sum() < 3:
        return None
    pts = line[on]
    c = pts.mean(axis=0)
    u = np.linalg.svd(pts - c)[2][0]
    return c, u if np.dot(u, pts[-1] - pts[0]) >= 0 else -u


def refit(graph: Graph, brush: float, straight: float) -> int:
    """Move junctions onto the line of their straight ends and straighten
    the dips thinning left there; the count of moves over brush / 2 skipped."""
    limit = math.cos(math.radians(straight))
    skipped = 0

    def through(f: list, i: int, j: int) -> tuple[np.ndarray, np.ndarray] | None:
        """The pair's mean line when its ends are within straight of opposite."""
        (ci, ui), (cj, uj) = f[i], f[j]
        if -np.dot(ui, uj) < limit:
            return None
        d = ui - uj
        return (ci + cj) / 2, d / np.linalg.norm(d)

    for n in list(graph.nodes):
        es = graph.inc[n]
        if len(es) not in (3, 4) or len(set(es)) != len(es):
            continue
        if any(graph.edges[e].a == graph.edges[e].b for e in es):
            continue
        f = [fit(out_of(graph.edges[e], n), brush) for e in es]
        p = np.asarray(graph.nodes[n].xy)
        new, ends = None, set()
        if len(es) == 4 and all(f):
            for (i, j), (k, m) in SPLITS:
                a, b = through(f, i, j), through(f, k, m)
                if a and b and abs(a[1][0] * b[1][1] - a[1][1] * b[1][0]) > 0.5:
                    # Where c_a + t d_a meets c_b + v d_b.
                    t = np.linalg.solve(np.c_[a[1], -b[1]], b[0] - a[0])[0]
                    new = a[0] + t * a[1]
                    ends = {i, j, k, m}
                    break
        if new is None:
            pairs = [
                (-np.dot(f[i][1], f[j][1]), i, j)
                for i, j in combinations(range(len(es)), 2)
                if f[i] and f[j]
            ]
            if pairs and (line := through(f, *max(pairs)[1:])):
                c, d = line
                new = c + d * np.dot(p - c, d)
                ends = set(max(pairs)[1:])
        if new is None:
            continue
        if math.dist(new, p) > brush / 2:
            skipped += 1
            continue
        xy = (float(new[0]), float(new[1]))
        for k, e in enumerate(es):
            edge = graph.edges[e]
            line = out_of(edge, n)
            s = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
            dip = k in ends and s[-1] > brush
            keep = line[1:][s[1:] >= brush] if dip else line[1:]
            pts = [xy, *((float(x), float(y)) for x, y in keep)]
            edge.line = pts if edge.a == n else pts[::-1]
        graph.nodes[n].old = graph.nodes[n].xy
        graph.nodes[n].xy = xy
    return skipped


def components(nodes: dict[int, Node], edges: dict[int, Edge]) -> list[list[int]]:
    """Edge ids per connected component, longest first."""
    root = {n: n for n in nodes}

    def find(n: int) -> int:
        while root[n] != n:
            root[n] = root[root[n]]
            n = root[n]
        return n

    for e in edges.values():
        root[find(e.a)] = find(e.b)
    out: dict[int, list[int]] = {}
    for e in edges.values():
        out.setdefault(find(e.a), []).append(e.id)
    return sorted(out.values(), key=lambda es: -sum(length(edges[e].line) for e in es))


def png(rgba: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def image(g: Grid, rgba: np.ndarray) -> str:
    x0, y0, x1, y1 = g.box()
    return (
        f'<image href="{png(rgba)}" x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}"'
        f' height="{y1 - y0:.1f}" preserveAspectRatio="none"'
        ' style="image-rendering: pixelated"/>'
    )


def layer(shape: tuple[int, int]) -> np.ndarray:
    return np.zeros((*shape, 4), dtype=np.uint8)


def paint(rgba: np.ndarray, where: np.ndarray, rgb: tuple, alpha: int) -> None:
    rgba[where] = (*rgb, alpha)


def extent(g: Grid) -> str:
    x0, y0, x1, y1 = g.box()
    return (
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}"'
        f' fill="none" stroke="{EXTENT_COLOR}" stroke-width="4"'
        ' stroke-dasharray="20 12"/>'
    )


def mask_panel(raw: Raw, g: Grid, mask: np.ndarray) -> str:
    rgba = layer(mask.shape)
    paint(rgba, mask, MASK_RGB, 120)
    parts = [
        image(g, rgba),
        f'<g fill="none" stroke="{GRAY}" stroke-width="1.5"'
        ' stroke-linejoin="round" stroke-linecap="round">',
    ]
    for p in raw.patterns:
        tip = f"{p.name} dir {p.direction_id}: {p.trips} trips"
        parts.append(
            f'<path data-id="{escape(p.id)}" data-tip="{escape(tip)}"'
            f' d="{path_d(p.line)}"/>'
        )
    parts.append("</g>")
    parts.append(extent(g))
    return "".join(parts)


def skeleton_panel(g: Grid, mask: np.ndarray, skel: np.ndarray) -> str:
    rgba = layer(mask.shape)
    paint(rgba, mask, MASK_RGB, 45)
    paint(rgba, skel, (0, 0, 0), 255)
    paint(rgba, skel & (neighbors(skel) != 2), NODE_PX_RGB, 255)
    return image(g, rgba) + extent(g)


def edge_tip(e: Edge) -> str:
    return f"edge {e.id}: {length(e.line):.0f} m, {e.px} px, nodes {e.a} - {e.b}"


def node_tip(sk: Skeleton, n: Node, degree: int) -> str:
    tip = f"node {n.id}: degree {degree}"
    if h := sk.hubs.get(n.id):
        tip += f", hub r {h.r:.0f} m, {len(h.routes)} routes"
        if len(h.members) > 1:
            tip += f", merged from {len(h.members)} junctions"
    if n.id in sk.forks:
        tip += f", zip fork of hub {sk.forks[n.id]}"
    if n.ring:
        tip += ", placed on a ring with no node"
    if n.old:
        tip += f", refit, moved {math.dist(n.old, n.xy):.1f} m"
    return tip


def graph_panel(sk: Skeleton, mask: np.ndarray, params: dict) -> str:
    rgba = layer(mask.shape)
    paint(rgba, mask, MASK_RGB, 35)
    w = params["line"]
    parts = [
        image(sk.grid, rgba),
        extent(sk.grid),
        f'<g fill="none" stroke-width="{w}" stroke-linejoin="round"'
        ' stroke-linecap="round">',
    ]
    for k, line in enumerate(sk.spurs):
        tip = f"pruned spur: {length(line):.0f} m"
        parts.append(
            f'<path data-id="sp:{k}" data-tip="{tip}" stroke="{SPUR_COLOR}"'
            f' d="{path_d(tuple(line))}"/>'
        )
    for k, line in enumerate(sk.bridges):
        tip = f"bridge: {length(line):.0f} m"
        parts.append(
            f'<path data-id="b:{k}" data-tip="{tip}" stroke="{BRIDGE_COLOR}"'
            f' d="{path_d(tuple(line))}"/>'
        )
    for k, line in enumerate(sk.merged):
        tip = f"edge removed inside a hub disk: {length(line):.0f} m"
        parts.append(
            f'<path data-id="m:{k}" data-tip="{tip}" stroke="{MERGED_COLOR}"'
            f' d="{path_d(tuple(line))}"/>'
        )
    for k, line in enumerate(sk.parallel):
        tip = f"parallel edge removed: {length(line):.0f} m"
        parts.append(
            f'<path data-id="pl:{k}" data-tip="{tip}" stroke="{PARALLEL_COLOR}"'
            f' d="{path_d(tuple(line))}"/>'
        )
    for n, h in sk.hubs.items():
        x, y = h.xy
        tip = f"hub {n}: r {h.r:.0f} m, routes {', '.join(sorted(h.routes))}"
        parts.append(
            f'<circle data-id="h:{n}" data-tip="{escape(tip)}" cx="{x:.1f}"'
            f' cy="{y:.1f}" r="{h.r:.1f}" stroke="{HUB_COLOR}" stroke-dasharray="6 4"/>'
        )
    for n in sk.nodes.values():
        if n.old:
            parts.append(
                f'<path data-id="rf:{n.id}" data-tip="refit node {n.id}: moved'
                f' {math.dist(n.old, n.xy):.1f} m"'
                f' stroke="{REFIT_COLOR}" d="{path_d((n.old, n.xy))}"/>'
            )
    for e in sk.edges.values():
        parts.append(
            f'<path data-id="e:{e.id}" data-tip="{escape(edge_tip(e))}"'
            f' stroke="{EDGE_COLOR}" d="{path_d(tuple(e.line))}"/>'
        )
    parts.append("</g>")
    degree = Counter(n for e in sk.edges.values() for n in (e.a, e.b))
    r = params["node"]
    for n in sk.nodes.values():
        d = degree[n.id]
        fill, stroke = ("#fff", "#222") if d == 1 else ("#222", "#fff")
        if n.members > 1:
            stroke = MERGED_COLOR
        if n.id in sk.forks:
            fill = FORK_COLOR
        x, y = n.xy
        parts.append(
            f'<circle data-id="n:{n.id}" data-tip="{escape(node_tip(sk, n, d))}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}"'
            f' stroke-width="{r / 2 if n.members > 1 else r / 4}"/>'
        )
    return "".join(parts)


def keys() -> dict[str, list[Key]]:
    mask = f"rgb{MASK_RGB}"
    extent_row = Key(
        line_swatch(EXTENT_COLOR, 2, "4 3"),
        "raster extent",
        "raw.bbox grown by margin; shapes are cut here",
    )
    return {
        "mask": [
            Key(
                line_swatch(mask, 10, opacity=0.5),
                "mask",
                "px within brush / 2 of a pattern shape",
            ),
            Key(line_swatch(GRAY, 1.5), "pattern", "each kept pattern's shape"),
            extent_row,
        ],
        "skeleton": [
            Key(line_swatch(mask, 10, opacity=0.2), "mask", "as in the mask panel"),
            Key(line_swatch("#000", 2), "chain px", "skeleton px with 2 neighbors"),
            Key(
                line_swatch(f"rgb{NODE_PX_RGB}", 2),
                "node px",
                "skeleton px with 1 neighbor (end) or 3 or more (junction);"
                " each touching group becomes one node",
            ),
            extent_row,
        ],
        "graph": [
            Key(line_swatch(EDGE_COLOR, 2), "edge", "kept edge between two nodes"),
            Key(
                line_swatch(SPUR_COLOR, 2),
                "pruned spur",
                "dead-end edge under spur, removed",
            ),
            Key(
                line_swatch(BRIDGE_COLOR, 2),
                "removed bridge",
                "edge across a neck where two blobs touch, no shape runs along it",
            ),
            Key(
                line_swatch(MERGED_COLOR, 2),
                "removed in disk",
                "edge between junctions of one hub, or a dead end inside its disk,"
                " removed",
            ),
            Key(
                line_swatch(PARALLEL_COLOR, 2),
                "removed parallel",
                "edge between two hubs under split apart, beside a shorter one,"
                " removed",
            ),
            Key(
                line_swatch(HUB_COLOR, 2, "4 3"),
                "hub disk",
                "radius corner + routes x pitch; lines are cut at its edge",
            ),
            Key(
                line_swatch(REFIT_COLOR, 2),
                "refit move",
                "junction moved from its traced position onto the line of its"
                " straight ends",
            ),
            Key(dot_swatch("#fff", "#222"), "end", "node of degree 1"),
            Key(dot_swatch("#222", "#fff"), "junction", "node of degree 3 or more"),
            Key(
                dot_swatch("#222", MERGED_COLOR, 2.5),
                "merged hub",
                "junctions whose disks overlapped, merged at their mean position",
            ),
            Key(
                dot_swatch(FORK_COLOR, "#fff"),
                "zip fork",
                "where arms of a hub with more than 4 were joined, r out",
            ),
            Key(line_swatch(mask, 10, opacity=0.15), "mask", "as in the mask panel"),
            extent_row,
        ],
    }


def issues(sk: Skeleton) -> list[Issue]:
    out = []
    for e in sk.edges.values():
        if e.a == e.b:
            n = sk.nodes[e.a]
            kind = "ring" if n.ring else "hub" if n.id in sk.hubs else "traced"
            out.append(
                Issue(
                    "loop",
                    f"edge {e.id}: self-loop of {length(e.line):.0f} m ({kind})",
                    f"e:{e.id}",
                    bounds(e.line),
                )
            )
    for es in components(sk.nodes, sk.edges)[1:]:
        lines = [sk.edges[e].line for e in es]
        out.append(
            Issue(
                "component",
                f"{len(es)} edges, {sum(map(length, lines)):.0f} m, apart from the"
                " main graph",
                f"e:{es[0]}",
                bounds([p for line in lines for p in line]),
            )
        )
    return out


def run(params: dict, raw: Raw, style: Styled) -> Result:
    ms = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t) * 1000)
        t = now

    g = grid(raw.frame.box(), params["margin"], params["res"])
    mask = rasterize(raw.patterns, g, params["brush"])
    lap("raster")
    skel = skeletonize(mask)
    lap("thin")
    graph = trace(skel, g)
    traced = (len(graph.nodes), len(graph.edges))
    lap("trace")
    spurs = prune(graph, params["spur"])
    pts = shape_points(raw.patterns, g.res)
    cut = bridges(graph, pts, g.res, params["brush"], params["bridge"])
    spurs += prune(graph, params["spur"])
    sp = style.params
    pitch = sp["width"] + sp["casing"]
    hub, merged, inner = hubs(
        graph, pts, raw.patterns, params["brush"], sp["corner"], pitch,
        params["busiest"], params["arm_r"],
    )  # fmt: skip
    parallel = merge_parallel(graph, hub, inner, params["split"])
    forks = zip_arms(graph, hub, sp["fork"])
    skipped = refit(graph, params["brush"], params["straight"])
    for n, h in hub.items():
        if graph.nodes[n].old:
            hub[n] = replace(h, xy=graph.nodes[n].xy)
    lap("prune, bridges, hubs, zip, refit")
    rings = [n.id for n in graph.nodes.values() if n.ring]
    sk = Skeleton(
        g, graph.nodes, graph.edges, spurs, cut, merged, hub, forks, rings, params,
        inner, parallel,
    )  # fmt: skip
    degree = Counter(n for e in sk.edges.values() for n in (e.a, e.b))
    moves = [math.dist(n.old, n.xy) for n in sk.nodes.values() if n.old]
    panels = {
        "mask": mask_panel(raw, g, mask),
        "skeleton": skeleton_panel(g, mask, skel),
        "graph": graph_panel(sk, mask, params),
    }
    lap("draw")
    stats = {
        "raster px": f"{g.cols} x {g.rows}",
        "mask px": int(mask.sum()),
        "skeleton px": int(skel.sum()),
        "traced nodes, edges": f"{traced[0]}, {traced[1]}",
        "spurs pruned": len(spurs),
        "bridges removed": len(cut),
        "hubs": len(hub),
        "hubs of 2+ junctions": sum(len(h.members) > 1 for h in hub.values()),
        "hub max junctions": max((len(h.members) for h in hub.values()), default=0),
        "hub max r": round(max((h.r for h in hub.values()), default=0.0)),
        "parallel edges removed": len(parallel),
        "zip forks": len(forks),
        "edges removed in disks": len(merged),
        "junctions refit": len(moves),
        "refit max m": round(max(moves, default=0.0), 1),
        "refit skipped": skipped,
        "ends": sum(1 for d in degree.values() if d == 1),
        "junctions": sum(1 for d in degree.values() if d >= 3),
        "edges": len(sk.edges),
        "edge km": round(sum(length(e.line) for e in sk.edges.values()) / 1000, 1),
    } | ms
    return Result(panels, stats, issues(sk), sk, key=keys())


STAGE = Stage("skeleton", PARAMS, ("raw", "style"), run, __doc__)
