"""graph_corr's corridors drawn in the agreed line style; graph_layout
runs it on each layout. No stage of its own.

# Meaning
The corridor graph as a map in the style stage's look: lines with white
casings in their slots, concentric turns, stop markers and termini. Nodes
stay at their real positions and corridors straight, so what is left to
fix shows as Built's issues and as the shapes of the turns.

# Calculation
- Scene: a corridor per graph_corr corridor with routes in its slot
  order (one only walked out and back has none and is left out),
  straight between its kept nodes; a line per route with a lane on each
  corridor in its slot from graph_corr's order (slot 0 leftmost facing a
  to b), trips the sum over its patterns; links from each pattern's walk
  as the slot order reads it (an out-and-back on one corridor dropped),
  where it goes from one corridor to the next at a node; an end no walk
  links, at a node where the route has other corridors, links to the
  straightest of them (a line ends only at its last corridor).
- Stops: each stop along a corridor at its fraction of the length. A
  kept stop node gets a stop at each corridor end there where a line
  ends. If one end's bar crosses every route there, a stop on it. Else a
  transfer: of the minimal sets of ends whose bars cross every route,
  the one with the fewest lines on two bars, then the fewest ends inside
  a curve's turn, then the nearest farthest bar, then two ends closest to
  90 deg apart. Each curve from the busiest bar is an arc about where the
  two bars' near lanes cross, radius at least `transfer_r`, its bars that
  far along those lanes, so it leaves and enters each bar along it; each
  bar where every lane of its end runs, a marker clear of the cuts, and
  on a corridor whose other end needs a transfer too, in the half nearer
  its node (so the two ends' bars never pass; none there: the cover is
  out). With
  no such spot (lanes shrunk by `room`), bars in the middle of their
  lanes and a `connector` curve (`transfer` issue). No cover at all (an
  end's lanes share no point, or two near lanes are parallel): a stop on
  the busiest end of the node instead (`transfer` issue). The transfer replaces
  the stops on the node's ends up to its farthest bar. A line ending at a
  kept stop node ends at its marker on that end: the bar, else the stop
  where it slid out of the cuts (not on a corridor shrunk by `room`).
  A kept stop node
  whose corridors are all left out has no stop (node stops unmarked).
- Nodes of 3 or more ends are free: every end's lanes stop together, at
  the most any line through that end needs for a concentric turn (radius
  of the larger corridor, less the line's mean offset to the inside) plus
  an S between its two offsets; each line then turns by one arc-line-arc
  connector from its lane in to its lane out. Bends keep the style
  stage's rule.
- Z-order: lines by trips, the busiest on top, so where lines cross at a
  node or where corridors cross the busier line's casing cuts the other.
- Issues: Built's (`connector` for a cubic, `slide`, `corner`);
  `transfer` for no clean spot, a line on two bars, or an end inside a
  curve's turn.
- Panel: the style stage's drawing; graph_corr's real paths and the real
  stop positions faint underneath.

# Example
At a T where route 1 goes straight on a 3-line corridor and route 47
turns 90 deg onto a 1-line corridor, every lane at the three ends stops
at the turn's tangent (corner + 14 m) plus any S, and route 47 turns on
an arc concentric with its neighbors.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import combinations, pairwise

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import draw
from sandbox.maps.built import Built
from sandbox.maps.geo import Xy
from sandbox.maps.geom import End, Placed, Slot, dot, neg, slot_reach
from sandbox.maps.graph_contract import slot_order
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.match import colors
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.scene import (
    END,
    Corridor,
    Lane,
    Line,
    Node,
    Scene,
    Stop,
    Transfer,
)
from sandbox.maps.stages import Issue, Result
from sandbox.maps.style import Styled
from sandbox.maps.style_svg import key, svg

PARAMS = (
    Param(
        "transfer_r",
        "float",
        30.0,
        0,
        500,
        unit="m",
        help="smallest radius of a junction transfer's curve",
        doc="""
        # Meaning
        The smallest circle a junction transfer's curve may follow. Its
        bars sit this far or more from where their near lanes cross.

        # Calculation
        - Radius: the most of transfer_r and what puts each bar where all
          its end's lanes run, a marker clear of the cuts.

        # Example
        At 30 m, a T whose cuts are 5 m from the node still gets bars
        about 30 m out on each end, joined by a quarter circle.
        """,
    ),
)


def cid(key: tuple[str, str]) -> str:
    return f"{key[0]}-{key[1]}"


def scene(
    cs: Corridors,
    feed: Feed,
    raw: Raw,
    paths: dict[tuple[str, str], list[Xy]] | None = None,
    under: Corridors | None = None,
) -> tuple[Scene, int, dict[str, list[list[End]]]]:
    """graph_corr's corridors with lanes as a scene, how many kept stop
    nodes have no line ending there, and per node needing a transfer the
    minimal sets of ends whose bars cross every route there. paths gives
    each corridor's points a to b (default straight); under gives the real
    paths and stops drawn faint (default cs)."""
    g, real = cs.graph, cs.real
    under = under or cs
    by_id = {p.id: p for p in raw.patterns}
    _, eid, ws, slots, _ = slot_order(g, raw)
    by_eid = dict(zip(eid.values(), eid, strict=True))
    used = sorted(by_eid[k] for k in slots)
    deg: dict[str, int] = defaultdict(int)
    for a, b in used:
        deg[a] += 1
        deg[b] += 1
    pts = {
        k: tuple(paths[k]) if paths else (g.nodes[k[0]].p, g.nodes[k[1]].p)
        for k in used
    }
    corridors = tuple(
        Corridor(
            cid(k),
            pts[k],
            k[0] if deg[k[0]] > 1 else None,
            k[1] if deg[k[1]] > 1 else None,
        )
        for k in used
    )
    nodes = tuple(Node(n, g.nodes[n].p) for n in sorted(g.nodes) if deg[n] > 1)
    lanes: dict[str, list[Lane]] = defaultdict(list)
    for k, order in sorted(slots.items()):
        for slot, route in enumerate(order):
            lanes[route].append(Lane(cid(by_eid[k]), slot))

    trips: dict[str, int] = defaultdict(int)
    links: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for pid, runs in g.walks.items():
        if runs:
            trips[by_id[pid].name] += by_id[pid].trips
    for w in ws:
        for (e1, _), (e2, _) in pairwise(w.steps):
            x, y = cid(by_eid[e1]), cid(by_eid[e2])
            if x != y and (y, x) not in links[w.route_id]:
                links[w.route_id].add((x, y))
    ends = {cid(k): k for k in used}

    # a route's line is the union of its corridors: it ends only where it
    # has no other corridor at the node; an end no walk links joins the
    # route's straightest other end there
    def heading(c: str, n: str) -> float:
        p = pts[ends[c]]
        (x0, y0), (x1, y1) = (p[0], p[1]) if ends[c][0] == n else (p[-1], p[-2])
        return math.atan2(y1 - y0, x1 - x0)

    def turn(x: str, y: str, n: str) -> float:
        d = abs(heading(x, n) - heading(y, n)) % (2 * math.pi)
        return math.pi - min(d, 2 * math.pi - d)

    for r, ls in lanes.items():
        at: dict[str, list[str]] = defaultdict(list)
        for ln in ls:
            for n in ends[ln.corridor]:
                at[n].append(ln.corridor)
        for n, here in sorted(at.items()):
            if len(here) < 2:
                continue
            for x in here:
                if any(
                    x in (a, b) and n in ends[a] and n in ends[b] for a, b in links[r]
                ):
                    continue
                y = min((c for c in here if c != x), key=lambda c: (turn(x, c, n), c))
                links[r].add((x, y))
    ending: dict[tuple[str, int], set[str]] = defaultdict(set)
    for r, ls in lanes.items():
        for ln in ls:
            for end in (0, 1):
                n = ends[ln.corridor][end]
                if not any(
                    ln.corridor in (x, y) and n in ends[x] and n in ends[y]
                    for x, y in links[r]
                ):
                    ending[(ln.corridor, end)].add(r)
        # Built draws from the first lane, which needs an end with no link.
        ls.sort(
            key=lambda ln: r not in ending[(ln.corridor, 0)] | ending[(ln.corridor, 1)]
        )
    color_of = colors(sorted({p.route_id for p in raw.patterns}))
    color = {p.name: color_of[p.route_id] for p in raw.patterns}
    lines = tuple(
        Line(r, r, color[r], tuple(lanes[r]), trips[r], tuple(sorted(links[r])))
        for r in sorted(lanes, key=lambda r: (trips[r], r))
    )

    stops: list[Stop] = []
    for k in used:
        c = cs.corridors[k]
        length = sum(math.dist(p, q) for p, q in pairwise(pts[k]))
        for f, n in c.stops:
            stops.append(Stop(n, name(feed, real.nodes[n].stops), cid(k), f * length))
    on: dict[str, set[str]] = defaultdict(set)
    for r, ls in lanes.items():
        for ln in ls:
            on[ln.corridor].add(r)
    unmarked = 0
    options: dict[str, list[list[End]]] = {}
    for n in sorted(g.nodes):
        if not g.nodes[n].stops:
            continue
        here = [
            (c, end) for c, k in sorted(ends.items()) for end in (0, 1) if k[end] == n
        ]
        # every corridor at the node left out: no line to put the stop on
        if not here:
            unmarked += 1
            continue
        found = minimal_covers(here, on)
        marked = [e for e in here if ending[e]]
        if len(found[0]) == 1:
            one = max(found, key=lambda es: sum(trips[r] for r in on[es[0][0]]))
            if one[0] not in marked:
                marked.append(one[0])
        else:
            options[n] = found
        if not marked and len(found[0]) < 2:
            unmarked += 1
        for c, end in marked:
            stops.append(
                Stop(f"{n}@{c}", name(feed, g.nodes[n].stops), c, END if end else 0.0)
            )
    real_stops = {raw.stops[s] for v in under.real.nodes.values() for s in v.stops}
    sc = Scene(
        "graph",
        "graph_corr in the agreed style",
        (0.0, 0.0),
        corridors,
        lines,
        tuple(stops),
        nodes=nodes,
        refs=tuple(
            tuple(under.real.nodes[n].p for n in c.path)
            for _, c in sorted(under.corridors.items())
        ),
        ref_stops=tuple(sorted(real_stops)),
    )
    return sc, unmarked, options


def minimal_covers(here: list[End], on: dict[str, set[str]]) -> list[list[End]]:
    """Every set of ends whose bars cross every route at the node and that
    no smaller one of them does, fewest ends first."""
    want = set().union(*(on[c] for c, _ in here))
    out: list[list[End]] = []
    for size in range(1, len(here) + 1):
        for es in combinations(here, size):
            if set().union(*(on[c] for c, _ in es)) != want:
                continue
            if any(set(x) < set(es) for x in out):
                continue
            out.append(list(es))
    return out


@dataclass
class Bars:
    """A cover's transfer: each bar's distance from the node, and per curve
    from the hub bar its center, radius and the two near lanes. Not fits:
    bars in the middle of their lanes, curves by `connector`."""

    cover: list[End]
    at: dict[End, float]
    curves: list[tuple[Xy, float, tuple[End, Line], tuple[End, Line]]]
    fits: bool
    key: tuple[bool, int, int, float, float]


def bars(
    b: Built, n: str, cover: list[End], r_min: float, twin: frozenset[str] = frozenset()
) -> Bars | None:
    """The cover's bars at the smallest circle that fits: each curve an arc
    about where its two near lanes cross, of radius at least r_min, its
    ends on bars that far along the lanes, so it leaves and enters each bar
    along it; each bar where every lane of its end runs, a marker clear of
    the cuts. Ranked by lines on two bars, ends inside a curve's turn, then
    the farthest bar, then two ends closest to 90 deg apart. None when two
    near lanes are within 5 deg of parallel, or an end's lanes share no
    point, or on a corridor in twin (a transfer at its other end too) no
    such point in the half nearer n. A cover with no such spot
    (lanes too short, after `room`) does not fit."""
    prm = b.params
    reach = slot_reach(prm)
    lanes: dict[End, list[tuple[Line, float]]] = {}
    clear: dict[End, tuple[float, float]] = {}
    for c, k in cover:
        tr = b.tracks[c]
        here = [
            (line, o, sa, sb)
            for line in b.scene.lines
            for cid, o, sa, sb in b.spans[line.id]
            if cid == c
        ]
        lo, hi = max(h[2] for h in here), min(h[3] for h in here)
        if lo > hi:
            return None  # no point where every lane of the end runs
        span = (lo + reach, hi - reach)
        if span[0] > span[1]:
            span = ((lo + hi) / 2, (lo + hi) / 2)
        clear[c, k] = (tr.length - span[1], tr.length - span[0]) if k else span
        if c in twin:
            # the other end's bar keeps to its half: this one to the near half
            if clear[c, k][0] > tr.length / 2:
                return None
            clear[c, k] = (clear[c, k][0], min(clear[c, k][1], tr.length / 2))
        lanes[c, k] = [(line, o) for line, o, _, _ in here]

    def point(e: End, d: float, o: float) -> Xy:
        tr = b.tracks[e[0]]
        return tr.point(tr.length - d if e[1] else d, o)

    def near(e: End, f: End) -> tuple[Line, float, Xy]:
        """e's lane on the side facing f, its point at the node."""
        hf = b.heading(f)
        line, o = max(lanes[e], key=lambda lo: dot(point(e, 0, lo[1]), hf))
        return line, o, point(e, 0, o)

    by_trips = sorted(cover, key=lambda e: -sum(ln.trips for ln, _ in lanes[e]))
    hub, rest = by_trips[0], by_trips[1:]
    pairs = []
    for f in rest:
        (lh, _, ph), (lf, _, pf) = near(hub, f), near(f, hub)
        hh, hf = b.heading(hub), b.heading(f)
        cr = hh[0] * hf[1] - hh[1] * hf[0]
        if abs(cr) < math.sin(math.radians(5)):
            return None
        v = (pf[0] - ph[0], pf[1] - ph[1])
        th = (v[0] * hf[1] - v[1] * hf[0]) / cr
        tf = (v[0] * hh[1] - v[1] * hh[0]) / cr
        x = (ph[0] + hh[0] * th, ph[1] + hh[1] * th)
        pairs.append((f, x, th, tf, (hub, lh), (f, lf)))
    # The hub bar as near as every curve's radius and other bar allow.
    dh = max(
        [clear[hub][0]]
        + [th + max(r_min, clear[f][0] - tf) for f, _, th, tf, _, _ in pairs]
    )
    at = {hub: dh}
    curves = []
    for f, x, th, tf, nh, nf in pairs:
        r = dh - th
        at[f] = tf + r
        curves.append((x, r, nh, nf))
    fits = all(clear[e][0] - 1e-6 <= d <= clear[e][1] + 1e-6 for e, d in at.items())
    if not fits:
        at = {e: min(max(d, clear[e][0]), clear[e][1]) for e, d in at.items()}
    on = defaultdict(int)
    for e in cover:
        for line, _ in lanes[e]:
            on[line.id] += 1
    twice = sum(v - 1 for v in on.values())
    ends = [e for e in b.junctions[n].ends if e not in cover]
    inside = 0
    for f in rest:
        hh, hf = b.heading(hub), b.heading(f)
        a = draw.turn(hh, hf)
        for e in ends:
            t = draw.turn(hh, b.heading(e))
            inside += 0 < t / a < 1 if a else 0
    apart = max(
        abs(abs(draw.turn(b.heading(x), b.heading(y))) - math.pi / 2)
        for x, y in combinations(cover, 2)
    )
    far = round(max(at.values()), 1)
    return Bars(
        cover, at, curves, fits, (not fits, twice, inside, far, round(apart, 3))
    )


def junction_transfer(b: Built, n: str, plan: Bars, label: str) -> list[Placed]:
    """A bar across each cover end's lines at its distance from the node,
    and from the hub bar an arc to each other bar about where their near
    lanes cross."""
    slots = {}
    for (c, k), d in plan.at.items():
        tr = b.tracks[c]
        s = tr.length - d if k else d
        p, dd = tr.frame(s)
        lines = b.through(c, s)
        if not lines:
            raise ValueError(f"graph/{n}: no lane on {c} at {s:.1f} m for a bar")
        slots[c, k] = Slot(c, p, dd, lines)
    out = []
    for i, (x, r, (eh, lh), (ef, lf)) in enumerate(plan.curves):
        hh, hf = b.heading(eh), b.heading(ef)
        th = abs(draw.turn(hh, hf))
        if plan.fits:
            a = (x[0] + hh[0] * r, x[1] + hh[1] * r)
            b_ = (x[0] + hf[0] * r, x[1] + hf[1] * r)
            side = 1 if draw.turn(hh, hf) > 0 else -1
            arc = draw.arc(a, b_, x, r, side, th)
        else:
            a = lane_at(b, eh, plan.at[eh], lh)
            b_ = lane_at(b, ef, plan.at[ef], lf)
            ab = (b_[0] - a[0], b_[1] - a[1])
            da, db = draw.nl(hh), draw.nl(hf)
            da = da if dot(da, ab) >= 0 else neg(da)
            db = db if dot(db, ab) >= 0 else neg(db)
            arc, _ = draw.connector(
                a, da, b_, db, math.dist(a, b_), b.params["arc"], 180
            )
        out.append(
            Placed(
                Transfer(f"x:{n}:{i}", label),
                None,
                {},
                "hand",
                arc,
                (a, b_),
                (lh.color, lf.color),
                [slots[eh], slots[ef]] if i == 0 else [slots[ef]],
            )
        )
    return out


def terminate(b: Built, sc: Scene, plans: dict[str, Bars]) -> Scene:
    """sc with each line ending at a kept stop node ending at the node's
    marker on that end: the transfer's bar if the end has one, else the
    node's stop where b slid it. A corridor whose cuts were shrunk (`room`)
    is left as it is: it has no lane to end on."""
    at: dict[End, float] = {}
    stops = []
    for st in sc.stops:
        n, sep, c = st.id.partition("@")
        if sep and c not in b.short:
            tr = b.tracks[c]
            e = (c, 0 if st.s == 0.0 else 1)
            plan = plans.get(n)
            if plan is not None and e in plan.at:
                d = plan.at[e]
                at[e] = tr.length - d if e[1] else d
                st = replace(st, s=at[e], transfer=True)
            else:
                at[e] = b.stop_s(st)
        stops.append(st)

    def ends(line: Line, e: End) -> bool:
        return e in at and not any(e in (x, y) for x, y, _ in b.links[line.id])

    lines = []
    for line in sc.lines:
        lanes = []
        for ln in line.lanes:
            a, z = (ln.corridor, 0), (ln.corridor, 1)
            lanes.append(
                replace(
                    ln,
                    start=at[a] if ends(line, a) else ln.start,
                    end=at[z] if ends(line, z) else ln.end,
                )
            )
        lines.append(replace(line, lanes=tuple(lanes)))
    return replace(sc, lines=tuple(lines), stops=tuple(stops))


def lane_at(b: Built, e: End, d: float, line: Line) -> Xy:
    """The line's lane on e's corridor, d from the node."""
    tr = b.tracks[e[0]]
    return tr.point(tr.length - d if e[1] else d, b.off(line, e[0]))


def name(feed: Feed, stops: tuple[str, ...]) -> str:
    return " / ".join(sorted({feed.stops[s].name for s in stops}))


def run(
    params: dict,
    feed: Feed,
    raw: Raw,
    graph_corr: Corridors,
    style: Styled,
    paths: dict[tuple[str, str], list[Xy]] | None = None,
    under: Corridors | None = None,
    transfers: bool = True,
) -> Result:
    """The drawing of graph_corr; paths and under as for scene. Without
    transfers, a node needing one gets a stop on its busiest end."""
    sp = style.params
    sc, unmarked, options = scene(graph_corr, feed, raw, paths, under)
    b = Built(sc, sp, free=True)
    g = graph_corr.graph
    gap = 2 * sp["marker"] + sp["border"]
    plans: dict[str, Bars] = {}
    nofit: list[Issue] = []
    extra: list[Stop] = []
    twin = frozenset(c.id for c in sc.corridors if c.a in options and c.b in options)
    for n, found in sorted(options.items()):
        if transfers:
            plan = [bars(b, n, c, params["transfer_r"], twin) for c in found]
            if fits := [p for p in plan if p]:
                plans[n] = min(fits, key=lambda p: p.key)
                continue
        # no cover fits: a stop on the busiest end instead
        ends = sorted({e for es in found for e in es})
        c, k = max(
            ends,
            key=lambda e: sum(
                ln.trips for ln in sc.lines for cid, *_ in b.spans[ln.id] if cid == e[0]
            ),
        )
        if all(st.id != f"{n}@{c}" for st in sc.stops):
            stop = Stop(f"{n}@{c}", name(feed, g.nodes[n].stops), c, END if k else 0.0)
            extra.append(stop)
        x, y = g.nodes[n].p
        if not transfers:
            continue
        nofit.append(
            Issue(
                "transfer",
                f"graph/{n}: no cover's bars fit, a stop on {c}",
                None,
                (x - 80, y - 80, x + 80, y + 80),
            )
        )
    if extra:
        sc = replace(sc, stops=sc.stops + tuple(extra))
        b = Built(sc, sp, free=True)
    # A transfer stands for the node's stops: stops on its ends up to the
    # farthest bar are dropped.
    drop = set()
    for n, plan in plans.items():
        far = max(plan.at.values()) + gap
        for e in b.junctions[n].ends:
            c, k = e
            length = b.tracks[c].length
            for st in sc.stops:
                if st.corridor != c or st.id.startswith(f"{n}@"):
                    continue
                if (length - st.s if k else st.s) <= far:
                    drop.add(st.id)
    sc = replace(sc, stops=tuple(st for st in sc.stops if st.id not in drop))
    sc = terminate(b, sc, plans)
    b = Built(sc, sp, free=True)
    apex, radii = [], []
    for n, plan in sorted(plans.items()):
        placed = junction_transfer(b, n, plan, name(feed, g.nodes[n].stops))
        b.placed += placed
        c = b.node_p[n]
        for pl in placed:
            apex.append(min(math.dist(q, c) for q, _ in draw.sample(pl.arc, 1)))
        radii += [r for _, r, _, _ in plan.curves]
        if not plan.fits or plan.key[1] or plan.key[2]:
            x, y = c
            b.issues.append(
                Issue(
                    "transfer",
                    f"graph/{n}: {'fits' if plan.fits else 'no clean spot'},"
                    f" {plan.key[1]} lines on two bars, curve turns past"
                    f" {plan.key[2]} ends",
                    None,
                    (x - 80, y - 80, x + 80, y + 80),
                )
            )
    radii.sort()
    apex.sort()
    kinds: dict[str, int] = defaultdict(int)
    for j in b.junctions.values():
        kinds[j.kind] += 1
    stats = {
        "corridors": len(sc.corridors),
        "corridors without lanes": len(graph_corr.corridors) - len(sc.corridors),
        "lines": len(sc.lines),
        "stops": len(sc.stops),
        "node stops unmarked": unmarked,
        "junction transfers": len(plans),
        "stops dropped for transfers": len(drop),
        "transfer radius median": round(radii[len(radii) // 2], 1) if radii else 0.0,
        "transfer radius max": round(radii[-1], 1) if radii else 0.0,
        "transfer curves": len(apex),
        "curve apex to node median": round(apex[len(apex) // 2], 1) if apex else 0.0,
        "curve apex to node max": round(apex[-1], 1) if apex else 0.0,
        **{f"{k} nodes": v for k, v in sorted(kinds.items())},
        "cubic connectors": sum(i.kind == "connector" for i in b.issues),
        "slid stops": len(b.slid),
        "slide issues": sum(i.kind == "slide" for i in b.issues),
        "corner issues": sum(i.kind == "corner" for i in b.issues),
    }
    panel = svg([b], sp)
    issues = list(b.issues) + nofit
    for line, k, end in sorted(b.open):
        x, y = b.pts[k][-1 if end else 0]
        issues.append(
            Issue(
                "open",
                f"{line} ends at {k} end {'ab'[end]}, no stop there",
                b.line_id(next(ln for ln in sc.lines if ln.id == line)),
                (x - 60, y - 60, x + 60, y + 60),
            )
        )
    stats["open ends"] = len(b.open)
    stats["room issues"] = len(b.short)
    return Result(
        {"style": panel},
        stats,
        issues,
        b,
        raw.frame,
        key={"style": key(sp)},
    )
