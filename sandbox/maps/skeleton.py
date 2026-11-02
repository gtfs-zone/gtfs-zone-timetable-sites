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

Shapes are cut at the raster edge; nothing outside it is in the graph.
"""

import base64
import io
import math
import time
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise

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
        - Removed edges are drawn red in the skeleton panel.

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
        skeleton panel.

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
        Drawing only: the radius of node dots in the skeleton panel.

        # Calculation
        SVG r in m, scaling with zoom; a node traced from several px
        groups gets a thicker ring.

        # Example
        4 m at 2 m/px is a 4 px wide dot on the phone.
        """,
    ),
)

MASK_RGB = (60, 120, 200)
GRAY = "#888"
EDGE_COLOR = "#1f4e9a"
SPUR_COLOR = "#d62728"
BRIDGE_COLOR = "#9467bd"
NODE_PX_RGB = (214, 39, 40)
EXTENT_COLOR = "#555"
# px offsets of the 8 neighbors.
AROUND = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
# Bridge test: heading taken over +-HEADING_WIN m, a shape point within
# PARALLEL deg covers an edge point, an edge under BARE covered is bare.
HEADING_WIN = 8.0
PARALLEL = 30.0
BARE = 0.05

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
    rings: list[int]  # artificial node ids on rings
    params: dict  # resolved skeleton params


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
    if n.ring:
        tip += ", placed on a ring with no node"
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
        "centerlines": [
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
        "skeleton": [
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
            Key(dot_swatch("#fff", "#222"), "end", "node of degree 1"),
            Key(dot_swatch("#222", "#fff"), "junction", "node of degree 3 or more"),
            Key(line_swatch(mask, 10, opacity=0.15), "mask", "as in the mask panel"),
            extent_row,
        ],
    }


def issues(sk: Skeleton) -> list[Issue]:
    out = []
    for e in sk.edges.values():
        if e.a == e.b:
            n = sk.nodes[e.a]
            kind = "ring" if n.ring else "traced"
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


def run(params: dict, raw: Raw) -> Result:
    ms = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t) * 1000)
        t = now

    g = grid(raw.box, params["margin"], params["res"])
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
    lap("prune, bridges")
    rings = [n.id for n in graph.nodes.values() if n.ring]
    sk = Skeleton(g, graph.nodes, graph.edges, spurs, cut, rings, params)
    degree = Counter(n for e in sk.edges.values() for n in (e.a, e.b))
    panels = {
        "mask": mask_panel(raw, g, mask),
        "centerlines": skeleton_panel(g, mask, skel),
        "skeleton": graph_panel(sk, mask, params),
    }
    lap("draw")
    stats = {
        "raster px": f"{g.cols} x {g.rows}",
        "mask px": int(mask.sum()),
        "skeleton px": int(skel.sum()),
        "traced nodes, edges": f"{traced[0]}, {traced[1]}",
        "spurs pruned": len(spurs),
        "bridges removed": len(cut),
        "ends": sum(1 for d in degree.values() if d == 1),
        "junctions": sum(1 for d in degree.values() if d >= 3),
        "edges": len(sk.edges),
        "edge km": round(sum(length(e.line) for e in sk.edges.values()) / 1000, 1),
    } | ms
    return Result(panels, stats, issues(sk), sk, key=keys())


STAGE = Stage("skeleton", PARAMS, ("raw",), run, __doc__)
