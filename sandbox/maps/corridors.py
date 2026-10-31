"""Stage `corridors`: the skeleton edges with routes as corridors, their
slots, junction kinds and base offsets, untrimmed.

# Meaning
Applies the style stage's junction rules to the MBTA skeleton, before any
trimming or connecting: which nodes are bends, forks, T junctions or
crossings, which way their ends are drawn, and where each route sits on
each edge so lines going straight through a node keep their offset.
Shapes the scenes raise on are issues here.

# Calculation
- Corridor: each skeleton edge with routes in order.order, id = edge id.
  Its line is the edge simplified by tol, filleted into a track of
  centerline radius style.corner + bundle / 2. Its routes take slots 0
  (leftmost facing a to b) to n - 1 in order.order's order, pitch =
  style.width + style.casing apart around the centerline plus its base.
  A route on an edge in one direction only is a normal line there.
- Links: each walk (order stage) stepping from one edge to another at a
  node links the route from the first edge's end there to the second's.
  Trips of a link: the trips of the patterns taking it, either way.
- A route's line is the union of its patterns' paths and ends only at a
  dead end of it: a route whose merged spans reach exactly two corridor
  ends of a node (within skeleton.brush / 2 m of it, inside its blob) is
  linked across the node even when no walk steps between them (a
  terminus loop, the two directions on different streets). Trips: its
  patterns on either edge.
- Junction: a node with 2+ corridor ends, classified as in the style stage
  (style.fork, through pair by trips among the pairs within
  style.straight of the straightest, then routes, then length; forced
  directions for T and crossing). More than 4 ends, a through pair under
  90 deg or a crossing's other ends on one side of the axis are a
  `junction` issue and the node is `other`.
- Bases: corridors joined by T and crossing through pairs form chains; the
  corridor with most routes is centered and each next one gets the base
  that keeps the through routes' offset. Through routes that change order
  or spacing keep the busiest one's offset, and a chain meeting a corridor
  it already set keeps the first base; both are `offset` issues.
- A corner arc capped by a short segment is a `corner` issue per corridor.
- Drawing: each route's matched spans on each edge (scaled from edge to
  track length) as its lane: white casings of every route first, then
  colors, flat ends. A ring per junction colored by kind, and for T and
  crossing a tick per end along its forced direction.

# Example
style width 10, casing 1, corner 45: a 3-route edge is 32 m wide, its
centerline turns at radius 61 m, slots at +11, 0 and -11 m. A route going
straight through a T from that edge onto a 2-route edge, in slot 0 on both,
gives the 2-route edge base 11 - 5.5 = 5.5 m.
"""

import math
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.maps.svg import simplify
from sandbox.maps import draw
from sandbox.maps.draw import Track
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.geom import Conflict, End, Junction, bases, classify, neg
from sandbox.maps.match import colors, coverage, reaches, skeleton_layer
from sandbox.maps.order import COMPASS, Ordered, head, tail, walks
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

PARAMS = (
    Param(
        "tol",
        "float",
        5.0,
        0,
        100,
        unit="m",
        help="Douglas-Peucker tolerance for each corridor's line",
        doc="""
        # Meaning
        How far a corridor's drawn line may stray from its skeleton edge.
        Small keeps the pixel steps of the skeleton, large straightens
        curves and moves the headings out of junctions.

        # Calculation
        - The edge's line (2 m pixel chain) is simplified by Douglas-Peucker
          at tol m, then filleted at the corridor's radius.
        - Headings out of a node are the first segment of the simplified
          line, so tol also sets the angles junctions are classified by.

        # Example
        5 m: a 300 m edge that bows 4 m off its chord becomes one straight;
        one bowing 12 m keeps a vertex near its middle.
        """,
    ),
    Param(
        "mark",
        "float",
        8.0,
        0,
        100,
        unit="m",
        help="junction ring radius and forced direction tick length / 3",
        doc="""
        # Meaning
        Drawing only: the size of the junction rings and the ticks showing
        each end's forced direction.

        # Calculation
        - Ring: SVG r = mark m, stroke mark / 3, colored by kind.
        - T and crossing: a tick from the node 3 x mark m along each end's
          forced direction.

        # Example
        8 m at 2 m/px is a 8 px wide ring with 12 px ticks on the phone.
        """,
    ),
)

KIND_COLOR = {
    "bend": "#999999",
    "fork": "#1f77b4",
    "T": "#2ca02c",
    "crossing": "#9467bd",
    "other": "#d62728",
}
KINDS = tuple(KIND_COLOR)
CASING_COLOR = "#ffffff"
TICK = 3  # x mark


@dataclass(frozen=True)
class Corridors:
    ordered: Ordered
    params: dict  # resolved style params
    tracks: dict[str, Track]  # corridor id (edge id) -> track
    slots: dict[str, list[str]]  # route ids left to right facing a to b
    base: dict[str, float]
    radius: dict[str, float]
    at_node: dict[End, int]  # corridor end -> skeleton node
    junctions: dict[int, Junction]
    other: dict[int, str]  # node -> why it is not classified
    links: dict[int, list[tuple[str, int, End, End]]]  # node -> route links
    spans: dict[str, dict[str, list[tuple[float, float]]]]  # cid -> route -> s
    conflicts: list[Conflict]
    tol: float  # m, Douglas-Peucker tolerance of the tracks

    def offset(self, cid: str, route: str) -> float:
        o = self.slots[cid]
        pitch = self.params["width"] + self.params["casing"]
        return self.base[cid] + ((len(o) - 1) / 2 - o.index(route)) * pitch


def heading(tr: Track, end: int) -> Xy:
    """The track's direction out of its node at end (0 a, 1 b)."""
    return neg(tr.frame(tr.length)[1]) if end else tr.frame(0)[1]


def compass(d: Xy) -> str:
    bearing = math.degrees(math.atan2(d[0], -d[1])) % 360
    return COMPASS[round(bearing / 45) % 8]


def route_links(
    raw: Raw, ordered: Ordered, cover: dict[int, dict[str, list]]
) -> dict[int, list[tuple[str, int, End, End]]]:
    """Node -> (route, trips, end, end) per route and pair of corridor ends
    it goes between there, trips summed over its patterns either way. A
    route reaching exactly two ends of a node is linked across it even when
    no walk steps from one to the other."""
    m = ordered.matched
    edges = m.skeleton.edges
    trips = {p.id: p.trips for p in raw.patterns}
    seen: dict[tuple[int, str, End, End], set[str]] = defaultdict(set)
    for w in walks(raw, m):
        for s1, s2 in pairwise(w.steps):
            node = head(edges, s1)
            if s1[0] == s2[0] or tail(edges, s2) != node:
                continue
            x: End = (str(s1[0]), 1 if s1[1] else 0)
            y: End = (str(s2[0]), 0 if s2[1] else 1)
            x, y = sorted((x, y))
            seen[node, w.route_id, x, y].add(w.pattern_id)
    # Ends each route's merged coverage reaches inside the node's blob.
    reach = m.skeleton.params["brush"] / 2
    reached: dict[tuple[int, str], list[End]] = defaultdict(list)
    for edge, routes in ordered.order.items():
        e, length = edges[edge], m.net.length[edge]
        for r in routes:
            for end, node in ((0, e.a), (1, e.b)):
                if reaches(cover[edge][r], length, end, reach):
                    reached[node, r].append((str(edge), end))
    on_edge: dict[tuple[str, int], set[str]] = defaultdict(set)
    for p in raw.patterns:
        for run in m.matches[p.id].runs:
            for pc in run:
                on_edge[p.route_id, pc.edge].add(p.id)
    for (node, r), ends in reached.items():
        if len(ends) != 2 or ends[0][0] == ends[1][0]:
            continue
        x, y = sorted(ends)
        if not seen.get((node, r, x, y)):
            seen[node, r, x, y] = on_edge[r, int(x[0])] | on_edge[r, int(y[0])]
    out: dict[int, list[tuple[str, int, End, End]]] = defaultdict(list)
    for (node, route, x, y), pats in sorted(seen.items()):
        out[node].append((route, sum(trips[p] for p in pats), x, y))
    return out


def build(
    raw: Raw, ordered: Ordered, style: dict, tol: float
) -> tuple[Corridors, list[Issue]]:
    m = ordered.matched
    sk = m.skeleton
    w, c, corner = style["width"], style["casing"], style["corner"]
    issues: list[Issue] = []
    tracks, slots, radius, spans = {}, {}, {}, {}
    at_node: dict[End, int] = {}
    cover = coverage(raw, m.matches)
    for edge, routes in ordered.order.items():
        e = sk.edges[edge]
        cid = str(edge)
        n = len(routes)
        slots[cid] = list(routes)
        radius[cid] = corner + (n * w + (n - 1) * c) / 2
        tracks[cid] = tr = draw.track(simplify(e.line, tol), radius[cid])
        k = tr.length / (m.net.length[edge] or 1.0)
        spans[cid] = {
            r: [(lo * k, hi * k) for lo, hi in cover[edge][r] if hi - lo > 1e-6]
            for r in routes
        }
        at_node[cid, 0], at_node[cid, 1] = e.a, e.b
        if tr.capped:
            issues.append(
                Issue(
                    "corner",
                    f"edge {edge}: {len(tr.capped)} corner(s) capped, smallest"
                    f" {min(r for _, r in tr.capped):.0f} m of {radius[cid]:.0f} m",
                    None,
                    bounds(e.line),
                )
            )
    ends_at: dict[int, list[End]] = defaultdict(list)
    for end, node in at_node.items():
        ends_at[node].append(end)
    links = route_links(raw, ordered, cover)
    junctions: dict[int, Junction] = {}
    other: dict[int, str] = {}
    for node, ends in sorted(ends_at.items()):
        if len(ends) < 2:
            continue
        try:
            junctions[node] = classify(
                str(node),
                sk.nodes[node].xy,
                ends,
                {e: heading(tracks[e[0]], e[1]) for e in ends},
                links.get(node, []),
                {e: tracks[e[0]].length for e in ends},
                style["fork"],
                style["straight"],
            )
        except ValueError as err:
            other[node] = str(err)
            x, y = sk.nodes[node].xy
            issues.append(
                Issue("junction", f"node {node}: {err}", f"n:{node}", box(x, y, 80))
            )
    trips = {
        (route, frozenset((x, y))): t for ls in links.values() for route, t, x, y in ls
    }
    through = [
        (a, b, [r for r, _, x, y in links.get(node, []) if {x, y} == {a, b}])
        for node, j in junctions.items()
        for a, b in j.through
    ]
    base, conflicts = bases(
        through,
        {cid: len(o) for cid, o in slots.items()},
        {(r, cid): i for cid, o in slots.items() for i, r in enumerate(o)},
        w + c,
        lambda r, a, b: trips.get((r, frozenset((a, b))), 0),
    )
    data = Corridors(
        ordered, style, tracks, slots, base, radius, at_node, junctions, other,
        dict(links), spans, conflicts, tol,
    )  # fmt: skip
    return data, issues


def box(x: float, y: float, r: float) -> tuple[float, float, float, float]:
    return x - r, y - r, x + r, y + r


def conflict_issue(data: Corridors, cf: Conflict, names: dict[str, str]) -> Issue:
    node = data.at_node[cf.a]
    x, y = data.ordered.matched.skeleton.nodes[node].xy
    wants = ", ".join(
        f"{names[r]} {v:+.1f}" for r, v in zip(cf.lines, cf.want, strict=True)
    )
    what = (
        "through routes change order or spacing"
        if cf.kind == "spacing"
        else "chain meets an edge already set"
    )
    return Issue(
        "offset",
        f"node {node}: edge {cf.a[0]} -> {cf.b[0]}: {what}; base wanted"
        f" {wants}; kept {cf.base:+.1f} m",
        f"n:{node}",
        box(x, y, 120),
    )


def junction_tip(data: Corridors, node: int, names: dict[str, str]) -> str:
    j = data.junctions.get(node)
    ends = j.ends if j else [e for e, n in data.at_node.items() if n == node]
    kind = j.kind if j else "other"
    out = [f"node {node}: {kind}"]
    if j is None:
        out.append(data.other[node])
    for e in ends:
        d = heading(data.tracks[e[0]], e[1])
        line = (
            f"edge {e[0]}{'ab'[e[1]]} {compass(d)}, base {data.base[e[0]]:+.1f}:"
            f" {', '.join(names[r] for r in data.slots[e[0]])}"
        )
        if j and j.forced_kind:
            line += f" (drawn {compass(j.forced[e])})"
        out.append(line)
    links = data.links.get(node, [])
    for a, b in j.through if j else []:
        on = [(r, t) for r, t, x, y in links if {x, y} == {a, b}]
        out.append(
            f"through {a[0]} / {b[0]}: {sum(t for _, t in on)} trips,"
            f" {', '.join(names[r] for r, _ in on) or 'no routes'}"
        )
    if j and j.trunk:
        out.append(f"trunk {j.trunk[0]}")
    return "; ".join(out)


def panel(
    data: Corridors, raw: Raw, mark: float, names: dict[str, str]
) -> tuple[str, int]:
    sk = data.ordered.matched.skeleton
    w, c = data.params["width"], data.params["casing"]
    color = colors(sorted({p.route_id for p in raw.patterns}))
    paths: list[tuple[str, str]] = []  # route, path d
    broken = 0
    for cid, by_route in data.spans.items():
        tr = data.tracks[cid]
        for r, ivs in by_route.items():
            o = data.offset(cid, r)
            for lo, hi in ivs:
                try:
                    segs = draw.lane(tr, o, lo, hi)
                except ValueError:
                    broken += 1
                    continue
                if segs:
                    paths.append((r, draw.path_d(segs)))
    parts = [
        skeleton_layer(sk, 1.0, 0.5),
        f'<g fill="none" stroke="{CASING_COLOR}" stroke-width="{w + 2 * c}"'
        ' stroke-linecap="butt" stroke-linejoin="round">',
    ]
    parts += [f'<path d="{d}"/>' for _, d in paths]
    parts.append(
        f'</g><g fill="none" stroke-width="{w}" stroke-linecap="butt"'
        ' stroke-linejoin="round">'
    )
    parts += [
        f'<path data-id="r:{escape(r)}" data-tip="{escape(names[r])}"'
        f' stroke="{color[r]}" d="{d}"/>'
        for r, d in paths
    ]
    parts.append(f'</g><g fill="none" stroke-width="{mark / 3:.2f}">')
    nodes = sorted(set(data.junctions) | set(data.other))
    for node in nodes:
        x, y = sk.nodes[node].xy
        j = data.junctions.get(node)
        kind = j.kind if j else "other"
        tip = junction_tip(data, node, names)
        ticks = ""
        if j and j.forced_kind:
            ticks = "".join(
                f"M{x:.1f} {y:.1f}l{f[0] * TICK * mark:.1f} {f[1] * TICK * mark:.1f}"
                for f in j.forced.values()
            )
            ticks = f'<path d="{ticks}"/>'
        parts.append(
            f'<g data-id="n:{node}" data-tip="{escape(tip)}"'
            f' stroke="{KIND_COLOR[kind]}">{ticks}'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{mark}"/></g>'
        )
    parts.append("</g>")
    return "".join(parts), broken


def keys() -> dict[str, list[Key]]:
    return {
        "corridors": [
            Key(
                line_swatch("#c0392b", 6),
                "route",
                "a route's lane on each edge it is matched onto, in its slot,"
                " with a white casing; untrimmed, so lanes overlap at nodes",
            ),
            *(
                Key(
                    dot_swatch("none", KIND_COLOR[k], 2),
                    f"{k} junction",
                    "with ticks along each end's forced direction"
                    if k in ("T", "crossing")
                    else "",
                )
                for k in KINDS
            ),
            Key(line_swatch("#999", 1, opacity=0.5), "skeleton edge"),
        ]
    }


def run(params: dict, raw: Raw, order: Ordered, style: Styled) -> Result:
    ms = {}
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t) * 1000)
        t = now

    data, issues = build(raw, order, style.params, params["tol"])
    lap("build")
    names = {p.route_id: p.name for p in raw.patterns}
    issues += [conflict_issue(data, cf, names) for cf in data.conflicts]
    svg, broken = panel(data, raw, params["mark"], names)
    if broken:
        issues.append(Issue("lane", f"{broken} spans end inside a collapsed corner"))
    lap("draw")
    kinds = Counter(j.kind for j in data.junctions.values())
    counts = Counter(i.kind for i in issues)
    stats = {
        "corridors": len(data.tracks),
        "max routes on one": max((len(o) for o in data.slots.values()), default=0),
        **{f"{k} nodes": kinds[k] for k in KINDS if k != "other"},
        "other nodes": len(data.other),
        "offset issues": counts["offset"],
        "corner issues": counts["corner"],
        "lane spans broken": broken,
    } | ms
    return Result({"corridors": svg}, stats, issues, data, key=keys())


STAGE = Stage("corridors", PARAMS, ("raw", "order", "style"), run, __doc__)
