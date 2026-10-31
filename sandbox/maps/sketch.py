"""Stage `sketch`: one area of the map drawn by hand as strings around pegs,
with no disk and no stop circle (sketch_jfk: the JFK/UMass area).

# Meaning
A hand drawing to compare with nocut_map at real coordinates: which turns,
nestings and loops a person draws for a junction, as input to a junction
model on the skeleton instead of disks. Each route is one or more strings
pulled round pegs; strings on the same stretch lie at pitch, and a stop is
one bar across its routes' strings. Real shapes show faint underneath.
Nothing outside the area box is drawn.

# Calculation
- A peg is a point; each wrap of it has a side (the string turns left or
  right round it) and a rank k, so its radius is style corner + width / 2
  + k x pitch (concentric, as R7 / R8).
- Loop pegs (sketch_jfk.LOOP) follow a real loop's corners: each sits
  on its corner's bisector so the rank LOOP_MID line's arc touches both
  streets, at radius `loop_r` or less where an edge is short. Corners
  whose arcs meet share one circle.
- A string runs from an area end to an area end, or is a closed loop,
  or ends where it reaches its last peg ("join", a route ending on its
  loop), through its pegs in order: straights are the circles' common
  tangents, each peg an arc between its tangents.
- An area end is a route's corridor lane (hub_arms' corridors) at a
  distance out on an arm, heading into the area. The string leaves it on
  an end circle tangent to the lane, of radius corner + width / 2 + k x
  pitch with k the rank from the inside of the turn among the routes at
  that end, so parallel lanes turn concentrically. The turn side is the
  one with the smaller largest turn over the routes at that end; a route
  that side would wrap past 180 deg turns the other way.
- A stop inside the box (a pair group at its merged point) gets one bar
  across the strings of the routes serving it: at the point of the
  nearest of them closest to the stop, across to the others' points
  closest to it. A bar farther than `far` from its stop is a `bead` issue.
- Per route, casings then colors, routes with fewer trips first.

# Example
JFK: the busway loop round its four corners (8 inside at 13 m, 41 at
24 m, 16 at 35 m with loop_r 24, width 10, casing 1), 8 along its top
from Columbia Rd to Mt Vernon St, 41 from Columbia Rd joining its loop,
16 down Old Colony Ave round peg old_colony onto its top; JFK/UMass is
one bar on the loop's west side.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import draw, sketch_jfk
from sandbox.maps.corridors import Corridors
from sandbox.maps.draw import Seg, nl, path_d, turn, unit
from sandbox.maps.geo import Xy
from sandbox.maps.geom import darker
from sandbox.maps.lanes import CASING_COLOR
from sandbox.maps.match import colors
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.rings import Arms
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

REAL_COLOR = "#777777"
PEG_COLOR = "#333333"
BOX_COLOR = "#999999"

PARAMS = (
    Param(
        "real",
        "float",
        0.35,
        0,
        1,
        help="opacity of the real shapes under the sketch",
        doc="""
        # Meaning
        The routes' real shapes, thin and gray under the strings, to see how
        far the hand drawing moves each street.

        # Calculation
        - Each pattern of a sketched route, its points inside the area box,
          as a 1.5 m gray line at this opacity. 0 hides them.

        # Example
        0.35: the real busway shows 5 to 20 m east of the loop's drawn west
        side.
        """,
    ),
    Param(
        "far",
        "float",
        40.0,
        0,
        500,
        unit="m",
        help="a stop bar farther than this from its stop is a bead issue",
        doc="""
        # Meaning
        Flags a stop the strings have moved far from, so its bar sits on a
        different street than the stop.

        # Calculation
        - The distance from the stop (a pair group's merged point) to its
          bar's point on the nearest serving string.
        - Over far: a `bead` issue.

        # Example
        40 m: JFK/UMass (1211, 1835) on the loop's west side at x 1198 is
        13 m off, no issue.
        """,
    ),
    Param(
        "loop_r",
        "float",
        24.0,
        0,
        100,
        unit="m",
        help="largest radius of the busway loop's middle line at its corners",
        doc="""
        # Meaning
        How soft the busway loop's corners are. The loop follows the real
        loop's corners (sketch_jfk.LOOP), each rounded by an arc; smaller
        keeps it on the streets, larger smooths it toward an oval.

        # Calculation
        - The middle line (rank LOOP_MID) gets the smallest of: the style
          corner + width / 2 + LOOP_MID x pitch, this cap, and per edge its
          length / (tan(turn / 2) at both its corners), so arcs never
          overlap.
        - Each corner's peg sits on its bisector, r / cos(turn / 2) inside
          the vertex; rank k has radius r + (k - LOOP_MID) x pitch.
        - Corners whose arcs meet (no straight left between them) share
          one circle and one wrap.

        # Example
        24: x 1180 to 1293 against the real 1190 to 1282, a 30 m straight
        along the top. 36 is the most the mouth to Mt Vernon edge (86 m,
        turns 125 and 50 deg) holds: the top two corners become one arc.
        Under about 20 the old_colony peg overlaps the mouth's outer circle
        and the stage fails.
        """,
    ),
)


@dataclass(frozen=True)
class Circle:
    c: Xy
    r: float
    side: int  # 1: the string turns left round c, -1 right
    name: str


@dataclass(frozen=True)
class Peg:
    c: Xy
    r0: float  # radius at rank 0
    what: str


@dataclass(frozen=True)
class Drawn:
    route: str
    segs: list[Seg]
    wraps: list[tuple[str, float]]  # circle name, turn in degrees


@dataclass(frozen=True)
class Bead:
    stop: str
    name: str
    p: Xy  # on the reference string
    d: Xy  # that string's direction
    lines: list[tuple[str, float]]  # route, offset left of d
    shift: float  # m from the stop


@dataclass(frozen=True)
class Sketched:
    name: str
    strings: list[Drawn]
    beads: list[Bead]


def tangent(a: Circle, b: Circle) -> tuple[Xy, Xy, Xy]:
    """The straight leaving circle a and reaching circle b on their sides:
    start, end, direction."""
    dx, dy = b.c[0] - a.c[0], b.c[1] - a.c[1]
    length = math.hypot(dx, dy)
    k = b.side * b.r - a.side * a.r
    if length < 1e-9 or abs(k) > length:
        raise ValueError(f"no tangent from {a.name} to {b.name}")
    u = (dx / length, dy / length)
    n = nl(u)
    sb = -k / length
    sa = math.sqrt(1 - sb * sb)
    t = (sa * u[0] + sb * n[0], sa * u[1] + sb * n[1])
    nt = nl(t)
    p = (a.c[0] - a.side * a.r * nt[0], a.c[1] - a.side * a.r * nt[1])
    q = (b.c[0] - b.side * b.r * nt[0], b.c[1] - b.side * b.r * nt[1])
    return p, q, t


def wrap(side: int, t_in: Xy, t_out: Xy) -> float:
    """The turn from t_in to t_out round a circle on side, 0 to 2 pi."""
    th = side * turn(t_in, t_out)
    if th < -1e-9:
        th += 2 * math.pi
    return 0.0 if th > 2 * math.pi - 1e-6 else max(th, 0.0)


def arc_segs(c: Circle, a: Xy, b: Xy, th: float) -> list[Seg]:
    return draw.arc(a, b, c.c, c.r, c.side, th)


def lay(route: str, circles: list[Circle], start: tuple[Xy, Xy] | None,
        finish: tuple[Xy, Xy] | None) -> Drawn:  # fmt: skip
    """The string round circles: open from start (point, heading in) to
    finish (point, heading out), whose end circles are the first and last
    circles; ending where it reaches the last circle when finish is None;
    closed when both are None."""
    closed = start is None

    # Corners whose arcs meet share one circle: one wrap.
    def same(a: Circle, b: Circle) -> bool:
        return math.dist(a.c, b.c) <= 0.5 and a.r == b.r

    circles = [c for i, c in enumerate(circles) if not i or not same(circles[i - 1], c)]
    if closed and len(circles) > 1 and same(circles[0], circles[-1]):
        circles.pop()
    nxt = circles[1:] + circles[:1] if closed else circles[1:]
    pairs = list(zip(circles, nxt, strict=False))
    tans = [tangent(a, b) for a, b in pairs]
    segs: list[Seg] = []
    wraps: list[tuple[str, float]] = []
    if not closed:
        p0, h0 = start
        th = wrap(circles[0].side, h0, tans[0][2])
        segs += arc_segs(circles[0], p0, tans[0][0], th)
        wraps.append((circles[0].name, math.degrees(th)))
    for i, (p, q, t) in enumerate(tans):
        segs.append((p, q, 0.0, 0, None))
        if closed or i + 1 < len(tans):
            nxt = tans[(i + 1) % len(tans)]
            c = circles[(i + 1) % len(circles)]
            th = wrap(c.side, t, nxt[2])
            segs += arc_segs(c, q, nxt[0], th)
            wraps.append((c.name, math.degrees(th)))
    if finish is not None:
        p1, h1 = finish
        th = wrap(circles[-1].side, tans[-1][2], h1)
        segs += arc_segs(circles[-1], tans[-1][1], p1, th)
        wraps.append((circles[-1].name, math.degrees(th)))
    return Drawn(route, segs, wraps)


def end_lanes(co: Corridors, name: str, routes: list[str]) -> dict[str, tuple[Xy, Xy]]:
    """Each route's lane point and heading into the area at end name."""
    cid, k, s = sketch_jfk.ENDS[name]
    tr = co.tracks[cid]
    at_s = tr.length - s if k else s
    _, t = tr.frame(at_s)
    inward = t if k else (-t[0], -t[1])
    out = {}
    for r in routes:
        if r not in co.slots[cid]:
            raise ValueError(f"end {name}: route {r} not on corridor {cid}")
        out[r] = (tr.point(at_s, co.offset(cid, r)), inward)
    return out


def loop_r(style: dict, cap: float) -> float:
    """Radius of the rank LOOP_MID line at the loop's corners: the style
    corner, cap, or less where an edge cannot hold both its corners' arcs."""
    w, pitch = style["width"], style["width"] + style["casing"]
    r = min(style["corner"] + w / 2 + sketch_jfk.LOOP_MID * pitch, cap)
    vs = [(x, y) for _, x, y, _ in sketch_jfk.LOOP]
    n = len(vs)
    half = []  # tan of half the turn at each corner
    for i in range(n):
        a, v, b = vs[i - 1], vs[i], vs[(i + 1) % n]
        th = abs(turn(unit(v[0] - a[0], v[1] - a[1]), unit(b[0] - v[0], b[1] - v[1])))
        half.append(math.tan(th / 2))
    for i in range(n):
        j = (i + 1) % n
        r = min(r, math.dist(vs[i], vs[j]) / (half[i] + half[j]))
    return r


def pegs(style: dict, cap: float) -> dict[str, Peg]:
    """Every peg: PEGS at the style corner, and one inside each LOOP corner
    on its bisector, loop_r from both streets at rank LOOP_MID."""
    w, pitch = style["width"], style["width"] + style["casing"]
    base = style["corner"] + w / 2
    out = {
        name: Peg((x, y), base, what) for name, (x, y, what) in sketch_jfk.PEGS.items()
    }
    r = loop_r(style, cap)
    vs = sketch_jfk.LOOP
    for i, (name, x, y, what) in enumerate(vs):
        _, ax, ay, _ = vs[i - 1]
        _, bx, by, _ = vs[(i + 1) % len(vs)]
        u1, u2 = unit(x - ax, y - ay), unit(bx - x, by - y)
        th = abs(turn(u1, u2))
        inward = unit(u2[0] - u1[0], u2[1] - u1[1])
        d = r / math.cos(th / 2)
        c = (x + d * inward[0], y + d * inward[1])
        out[name] = Peg(c, r - sketch_jfk.LOOP_MID * pitch, what)
    return out


def build(co: Corridors, style: dict, cap: float) -> list[Drawn]:
    w, pitch = style["width"], style["width"] + style["casing"]
    base = style["corner"] + w / 2
    all_pegs = pegs(style, cap)

    def peg(name: str, side: int, k: int) -> Circle:
        pg = all_pegs[name]
        return Circle(pg.c, pg.r0 + k * pitch, side, name)

    strings = sketch_jfk.STRINGS
    at_end: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for i, (route, a, _, b) in enumerate(strings):
        for e in (a, b):
            if e is not None and e != "join":
                at_end[e].append((i, route))

    # Per end and string: its end circle; per end the side with the smaller
    # largest turn.
    circle_at: dict[tuple[int, str], Circle] = {}
    for e, users in at_end.items():
        lanes = end_lanes(co, e, sorted({r for _, r in users}))
        (px, py), h = next(iter(lanes.values()))
        left = {r: (p[0] - px) * nl(h)[0] + (p[1] - py) * nl(h)[1]
                for r, (p, _) in lanes.items()}  # fmt: skip
        sides: dict[int, dict[tuple[int, str], tuple[Circle, float]]] = {}
        worst: dict[int, float] = {}
        for sigma in (1, -1):
            order = sorted(left, key=lambda r: -sigma * left[r])
            sides[sigma] = {}
            worst[sigma] = 0.0
            for i, route in users:
                p, h = lanes[route]
                r = base + order.index(route) * pitch
                c = (p[0] + sigma * r * nl(h)[0], p[1] + sigma * r * nl(h)[1])
                is_start = strings[i][1] == e
                side = sigma if is_start else -sigma
                circ = Circle(c, r, side, f"end {e}")
                _, a, wr, b = strings[i]
                if wr:
                    near = peg(*wr[0]) if is_start else peg(*wr[-1])
                else:
                    other = b if is_start else a
                    near = Circle(
                        end_lanes(co, other, [route])[route][0], 0.0, 1, other
                    )
                pair = (circ, near) if is_start else (near, circ)
                try:
                    t = tangent(*pair)[2]
                except ValueError:
                    worst[sigma] = math.inf
                    continue
                hd = h if is_start else (-h[0], -h[1])
                th = wrap(side, hd, t) if is_start else wrap(side, t, hd)
                worst[sigma] = max(worst[sigma], th)
                sides[sigma][i, e] = (circ, th)
        s = min(worst, key=lambda k: worst[k])
        for i, _ in users:
            # A route the shared side would wrap past 180 deg turns the other way.
            got = [x for x in (sides[s].get((i, e)), sides[-s].get((i, e))) if x]
            if not got:
                raise ValueError(f"end {e}: no tangent on either side")
            own = got[0] if (i, e) in sides[s] else None
            pick = own if own and own[1] <= math.pi else min(got, key=lambda x: x[1])
            circle_at[i, e] = pick[0]

    out = []
    for i, (route, a, wr, b) in enumerate(strings):
        circles = [peg(*x) for x in wr]
        if a is None:
            out.append(lay(route, circles, None, None))
            continue
        pa, ha = end_lanes(co, a, [route])[route]
        if b == "join":
            out.append(lay(route, [circle_at[i, a], *circles], (pa, ha), None))
            continue
        pb, hb = end_lanes(co, b, [route])[route]
        circles = [circle_at[i, a], *circles, circle_at[i, b]]
        out.append(lay(route, circles, (pa, ha), (pb, (-hb[0], -hb[1]))))
    return out


def inside(p: Xy, b: tuple[float, float, float, float]) -> bool:
    return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]


def beads(
    raw: Raw, co: Corridors, strings: list[Drawn], stop_names: dict[str, str]
) -> list[Bead]:
    m = co.ordered.matched
    group = {s: ids for ids, _ in m.groups for s in ids}
    serving: dict[str, set[str]] = defaultdict(set)
    for p in raw.patterns:
        for s in p.stop_ids:
            serving[s].add(p.route_id)
    pts: dict[str, list[Xy]] = defaultdict(list)
    for d in strings:
        pts[d.route] += [q for q, _ in draw.sample(d.segs, 1.0)]
    out = []
    seen: set[tuple[str, ...]] = set()
    for s, snap in sorted(m.stops.items()):
        if snap is None:
            continue
        ids = group.get(s, (s,))
        if ids in seen:
            continue  # one bar per pair group
        seen.add(ids)
        xy = snap.xy if s in group else raw.stops[s]
        if not inside(xy, sketch_jfk.BOX):
            continue
        routes = sorted(set().union(*(serving[i] for i in ids)) & set(pts))
        if not routes:
            continue
        near = {r: min(pts[r], key=lambda q: math.dist(q, xy)) for r in routes}
        ref = min(routes, key=lambda r: math.dist(near[r], xy))
        p0 = near[ref]
        i = pts[ref].index(p0)
        a, b = pts[ref][max(i - 1, 0)], pts[ref][min(i + 1, len(pts[ref]) - 1)]
        d = unit(b[0] - a[0], b[1] - a[1])
        n = nl(d)
        lines = []
        for r in routes:
            q = min(pts[r], key=lambda q: math.dist(q, p0))
            lines.append((r, (q[0] - p0[0]) * n[0] + (q[1] - p0[1]) * n[1]))
        lines.sort(key=lambda x: x[1])
        out.append(Bead(s, stop_names.get(s, s), p0, d, lines, math.dist(p0, xy)))
    return out


def bead_svg(b: Bead, k: int, color: dict[str, str], style: dict) -> list[str]:
    """A white round-ended bar across the bead's lines, its border in each
    line's darker color where it crosses that line (as style_svg.slot_svg)."""
    m, bw = style["marker"], style["border"]
    pitch = style["width"] + style["casing"]
    reach = m + bw
    out = []
    first, last = b.lines[0][1], b.lines[-1][1]
    a, e = draw.at(b.p, b.d, 0, first), draw.at(b.p, b.d, 0, last)
    d = f"M{a[0]:.2f} {a[1]:.2f}L{e[0]:.2f} {e[1]:.2f}"
    for i, (r, o) in enumerate(b.lines):
        lo = o - pitch / 2 if i else o - reach
        hi = o + pitch / 2 if i < len(b.lines) - 1 else o + reach
        box = [
            draw.at(b.p, b.d, u, v)
            for u, v in ((-reach, lo), (reach, lo), (reach, hi), (-reach, hi))
        ]
        clip = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in box) + "Z"
        out.append(f'<clipPath id="sk-{k}-{i}"><path d="{clip}"/></clipPath>')
        out.append(
            f'<path d="{d}" stroke="{darker(color[r], style["darken"])}"'
            f' stroke-width="{2 * m + bw}" stroke-linecap="round"'
            f' clip-path="url(#sk-{k}-{i})"/>'
        )
    tip = escape(f"{b.name} ({b.stop}), {b.shift:.0f} m from the stop")
    out.append(
        f'<path data-id="s:{escape(b.stop)}" data-tip="{tip}" d="{d}" stroke="#fff"'
        f' stroke-width="{max(0.0, 2 * m - bw)}" stroke-linecap="round"/>'
    )
    return out


def real_svg(raw: Raw, routes: set[str], opacity: float) -> list[str]:
    out = [f'<g fill="none" stroke="{REAL_COLOR}" stroke-width="1.5"'
           f' stroke-opacity="{opacity}" stroke-linejoin="round">']  # fmt: skip
    for p in raw.patterns:
        if p.route_id not in routes:
            continue
        run: list[Xy] = []
        for q in [*p.line, None]:
            if q is not None and inside(q, sketch_jfk.BOX):
                run.append(q)
                continue
            if len(run) > 1:
                d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in run)
                out.append(f'<path d="{d}"/>')
            run = []
    out.append("</g>")
    return out


def run(params: dict, feed: Feed, raw: Raw, style: Styled, hub_arms: Arms) -> Result:
    st = style.params
    co = hub_arms.corridors
    strings = build(co, st, params["loop_r"])
    names = {p.route_id: p.name for p in raw.patterns}
    color = colors(sorted(names))
    trips: dict[str, int] = defaultdict(int)
    for p in raw.patterns:
        trips[p.route_id] += p.trips
    bs = beads(raw, co, strings, {s: feed.stops[s].name for s in raw.stops})
    issues = [
        Issue("bead", f"{b.name}: bar {b.shift:.0f} m from the stop", f"s:{b.stop}",
              (b.p[0] - 60, b.p[1] - 60, b.p[0] + 60, b.p[1] + 60))
        for b in bs if b.shift > params["far"]
    ]  # fmt: skip

    w, cas = st["width"], st["casing"]
    x0, y0, x1, y1 = sketch_jfk.BOX
    routes = {d.route for d in strings}
    parts = [
        f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="none"'
        f' stroke="{BOX_COLOR}" stroke-width="1" stroke-dasharray="6 4"/>',
        *real_svg(raw, routes, params["real"]),
    ]
    by_route: dict[str, list[str]] = defaultdict(list)
    for d in strings:
        by_route[d.route].append(path_d(d.segs))
    for r in sorted(by_route, key=lambda r: (trips[r], r)):
        parts.append(
            f'<g fill="none" stroke="{CASING_COLOR}" stroke-width="{w + 2 * cas}">'
        )
        parts += [f'<path d="{d}"/>' for d in by_route[r]]
        parts.append(f'</g><g fill="none" stroke="{color[r]}" stroke-width="{w}">')
        tip = escape(names[r])
        parts += [f'<path data-id="r:{escape(r)}" data-tip="{tip}" d="{d}"/>'
                  for d in by_route[r]]  # fmt: skip
        parts.append("</g>")
    for k, b in enumerate(bs):
        parts += bead_svg(b, k, color, st)
    all_pegs = pegs(st, params["loop_r"])
    for name, pg in all_pegs.items():
        (x, y), what = pg.c, pg.what
        parts.append(
            f'<circle data-id="peg:{name}"'
            f' data-tip="peg {escape(name)}: {escape(what)}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{PEG_COLOR}"/>'
        )

    turns = [t for d in strings for _, t in d.wraps]
    stats = {
        "strings": len(strings),
        "pegs": len(all_pegs),
        "loop r m": round(loop_r(st, params["loop_r"]), 1),
        "beads": len(bs),
        "max bead shift m": round(max((b.shift for b in bs), default=0.0), 1),
        "length m": {
            r: round(
                sum(
                    L
                    for d in strings
                    if d.route == r
                    for _, L in draw.sample(d.segs, 5.0)
                )
            )
            for r in sorted(routes)
        },
        "max turn deg": round(max(turns, default=0.0), 1),
    }
    key = [
        *(Key(line_swatch(color[r], 6), names[r], "a string") for r in sorted(routes)),
        Key(line_swatch(REAL_COLOR, 1.5, opacity=0.6), "real shape"),
        Key(dot_swatch(PEG_COLOR, PEG_COLOR, 1, 2.5), "peg", "strings wrap it"),
        Key(line_swatch("#fff", 6), "stop bar", "one bar across its routes"),
        Key(line_swatch(BOX_COLOR, 1, dash="6 4"), "area", "outside is not drawn"),
    ]
    data = Sketched("jfk", strings, bs)
    return Result({"sketch": "".join(parts)}, stats, issues, data, key={"sketch": key})


STAGE = Stage("sketch", PARAMS, ("feed", "raw", "style", "hub_arms"), run, __doc__)
