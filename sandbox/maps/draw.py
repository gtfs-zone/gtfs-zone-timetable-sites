"""Line geometry in m: polylines filleted into tracks of straights and arcs,
concentric lanes offset from a track, arc-line-arc connectors between lane
ends, and SVG path data.

Offsets are left of the direction of travel, left being (dy, -dx) on screen
(y down)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from sandbox.maps.geo import Xy

# start, end, arc radius (0: straight, -1: cubic), sweep; cubic controls
type Seg = tuple[Xy, Xy, float, int, tuple[Xy, Xy] | None]


def nl(d: Xy) -> Xy:
    return d[1], -d[0]


def unit(dx: float, dy: float) -> Xy:
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def turn(a: Xy, b: Xy) -> float:
    """Signed angle from direction a to b, left positive."""
    return math.atan2(-(a[0] * b[1] - a[1] * b[0]), a[0] * b[0] + a[1] * b[1])


def dot(a: Xy, b: Xy) -> float:
    return a[0] * b[0] + a[1] * b[1]


def at(p: Xy, d: Xy, along: float, left: float) -> Xy:
    """The point along d and left of it from p."""
    n = nl(d)
    return p[0] + d[0] * along + n[0] * left, p[1] + d[1] * along + n[1] * left


@dataclass
class Piece:
    s0: float
    s1: float
    # Straight: start point and direction. Arc: center, radius, side (+1
    # left turn), heading at s0, turn (radians, unsigned).
    a: Xy
    d: Xy = (0.0, 0.0)
    radius: float = 0.0
    side: int = 0
    h0: float = 0.0
    phi: float = 0.0
    corner: Xy = (0.0, 0.0)  # the vertex it rounds
    dn: tuple[Xy, Xy] = ((0.0, 0.0), (0.0, 0.0))  # directions in and out

    @property
    def arc(self) -> bool:
        return self.radius > 0

    def frame(self, s: float) -> tuple[Xy, Xy]:
        """Centerline point and tangent at s."""
        if not self.arc:
            x, y = self.a
            return (
                x + self.d[0] * (s - self.s0),
                y + self.d[1] * (s - self.s0),
            ), self.d
        f = (s - self.s0) / (self.s1 - self.s0)
        h = self.h0 - self.side * self.phi * f
        tx, ty = math.cos(h), math.sin(h)
        nx, ny = nl((tx, ty))
        cx, cy = self.a
        r = self.side * self.radius
        return (cx - r * nx, cy - r * ny), (tx, ty)


@dataclass
class Track:
    pieces: list[Piece]
    length: float
    # Vertices whose arc was capped below the radius by a short segment.
    capped: list[tuple[Xy, float]] = field(default_factory=list)
    pts: tuple[Xy, ...] = ()  # the polyline it was made from

    def piece(self, s: float) -> Piece:
        lo, hi = 0, len(self.pieces) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self.pieces[mid].s1 < s:
                lo = mid + 1
            else:
                hi = mid
        return self.pieces[lo]

    def frame(self, s: float) -> tuple[Xy, Xy]:
        return self.piece(s).frame(s)

    def point(self, s: float, o: float) -> Xy:
        p, t = self.frame(s)
        return at(p, t, 0, o)


def track(
    pts: Sequence[Xy], radius: float | Sequence[float], share: bool = True
) -> Track:
    """The polyline as straights and corner arcs, parametrized by its length.
    radius is one for every vertex, or one per vertex (ends ignored). An arc's
    tangent is capped at half of each segment beside it; with share False,
    at its share of the segment in proportion to the tangents the segment's
    two ends want (all of an end segment)."""
    radii = [radius] * len(pts) if isinstance(radius, int | float) else radius
    seg = [math.dist(a, b) for a, b in pairwise(pts)]
    dirs = [unit(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(pts)]
    want = [0.0] * len(pts)
    for i in range(1, len(pts) - 1):
        want[i] = radii[i] * math.tan(abs(turn(dirs[i - 1], dirs[i])) / 2)
    cum = [0.0]
    for x in seg:
        cum.append(cum[-1] + x)
    # Tangent length of each inner vertex's arc.
    cut = [0.0] * len(pts)
    corners: dict[int, Piece] = {}
    capped = []
    for i in range(1, len(pts) - 1):
        d1, d2 = dirs[i - 1], dirs[i]
        a = turn(d1, d2)
        phi = abs(a)
        if phi < 1e-3 or seg[i - 1] == 0 or seg[i] == 0:
            continue
        side = 1 if a > 0 else -1
        tan = math.tan(phi / 2)
        if share:
            t = min(radii[i] * tan, seg[i - 1] / 2, seg[i] / 2)
        else:
            t = min(
                want[i],
                seg[i - 1] * want[i] / (want[i] + want[i - 1]),
                seg[i] * want[i] / (want[i] + want[i + 1]),
            )
        r = t / tan
        if r < radii[i] - 1e-6:
            capped.append((pts[i], r))
        if r < 1e-6:
            continue
        cut[i] = t
        vx, vy = pts[i]
        n1 = nl(d1)
        sx, sy = vx - d1[0] * t, vy - d1[1] * t
        center = (sx + side * r * n1[0], sy + side * r * n1[1])
        h0 = math.atan2(d1[1], d1[0])
        corners[i] = Piece(
            cum[i] - t, cum[i] + t, center, (0.0, 0.0), r, side, h0, phi, (vx, vy),
            (d1, d2),
        )  # fmt: skip
    pieces = []
    for i, (a, d) in enumerate(zip(pts[:-1], dirs, strict=True)):
        if i in corners:
            pieces.append(corners[i])
        s0, s1 = cum[i] + cut[i], cum[i + 1] - cut[i + 1]
        start = (a[0] + d[0] * cut[i], a[1] + d[1] * cut[i])
        pieces.append(Piece(s0, max(s0, s1), start, d))
    return Track(pieces, cum[-1], capped, tuple(pts))


def flip(tr: Track) -> Track:
    """The same track run from its end to its start."""
    out = []
    for p in reversed(tr.pieces):
        s0, s1 = tr.length - p.s1, tr.length - p.s0
        if p.arc:
            h1 = p.h0 - p.side * p.phi + math.pi
            (d1, d2) = p.dn
            out.append(
                Piece(s0, s1, p.a, (0.0, 0.0), p.radius, -p.side, h1, p.phi,
                      p.corner, ((-d2[0], -d2[1]), (-d1[0], -d1[1])))
            )  # fmt: skip
        else:
            out.append(Piece(s0, s1, p.frame(p.s1)[0], (-p.d[0], -p.d[1])))
    return Track(out, tr.length, list(tr.capped), tuple(reversed(tr.pts)))


def part(tr: Track, s: float, e: float) -> Track:
    """The track from s to e, its length measured from s."""
    out = []
    for p in tr.pieces:
        if (p.s1 <= s and p.s1 < e) or p.s0 >= e:
            continue
        lo, hi = max(p.s0, s), min(p.s1, e)
        if p.arc:
            f, g = ((x - p.s0) / (p.s1 - p.s0) for x in (lo, hi))
            h0 = p.h0 - p.side * p.phi * f
            out.append(
                Piece(lo - s, hi - s, p.a, (0.0, 0.0), p.radius, p.side, h0,
                      p.phi * (g - f), p.corner, p.dn)
            )  # fmt: skip
        else:
            out.append(Piece(lo - s, hi - s, p.frame(lo)[0], p.d))
    return Track(out, e - s, [], ())


def lane(tr: Track, o: float, sa: float, sb: float) -> list[Seg]:
    """The track from sa to sb, offset o to the left: concentric arcs, or the
    meeting point of the two offset straights where an arc's radius would
    be 0 or less."""
    out: list[Seg] = []
    for p in tr.pieces:
        lo, hi = max(p.s0, sa), min(p.s1, sb)
        if hi <= lo:
            continue
        a, b = tr.point(lo, o), tr.point(hi, o)
        if not p.arc:
            out.append((a, b, 0.0, 0, None))
            continue
        r = p.radius - p.side * o
        th = p.phi * (hi - lo) / (p.s1 - p.s0)
        if r > 1e-6:
            out += arc(a, b, p.a, r, p.side, th)
            continue
        if (lo, hi) != (p.s0, p.s1):
            raise ValueError(f"lane at offset {o:g} ends inside a collapsed corner")
        (d1, d2), (vx, vy) = p.dn, p.corner
        n1, n2 = nl(d1), nl(d2)
        k = o / (1 + n1[0] * n2[0] + n1[1] * n2[1])
        v = (vx + (n1[0] + n2[0]) * k, vy + (n1[1] + n2[1]) * k)
        out += [(a, v, 0.0, 0, None), (v, b, 0.0, 0, None)]
    return out


def reverse(segs: Sequence[Seg]) -> list[Seg]:
    """The same path run from its end to its start."""
    return [
        (b, a, r, 1 - sw if r > 0 else sw, (ctrl[1], ctrl[0]) if ctrl else None)
        for a, b, r, sw, ctrl in reversed(segs)
    ]


def s_length(d: float, r: float) -> float:
    """Length along the line of an S of two arcs of radius r shifting d."""
    d = abs(d)
    cos = max(-1.0, 1 - d / (2 * r))
    return 2 * r * math.sqrt(1 - cos * cos)


def x_length(d: float, r: float, angle: float) -> float:
    """Length along the line of an S shifting d: arcs of radius r turning
    angle (radians) with a straight between, or two arcs alone when d is too
    small for angle."""
    d = abs(d)
    if d < 1e-9:
        return 0.0
    rise = 2 * r * (1 - math.cos(angle))
    if d <= rise:
        return s_length(d, r)
    return 2 * r * math.sin(angle) + (d - rise) / math.tan(angle)


def connector(
    p1: Xy, d1: Xy, p2: Xy, d2: Xy, rmax: float, rmin: float, loop: float = 60
) -> tuple[list[Seg], bool]:
    """Arc-line-arc from p1 heading d1 to p2 heading d2, radius rmax down to
    rmin: the one turning least beyond the heading change (in 15 degree
    steps), then the largest radius, then the shortest. Over loop degrees
    beyond, one cubic (True). Ends that meet need none; ends on one straight
    heading the same way need a straight."""
    if math.dist(p1, p2) < 1e-3:
        return [], False
    v = (p2[0] - p1[0], p2[1] - p1[1])
    if abs(turn(d1, d2)) < 1e-9 and abs(dot(nl(d1), v)) < 1e-6 and dot(d1, v) > 0:
        return [(p1, p2, 0.0, 0, None)], False
    net = abs(turn(d1, d2))
    best: tuple[tuple[int, float, float], list[Seg]] | None = None
    r = rmax
    while r >= rmin:
        for s1 in (1, -1):
            for s2 in (1, -1):
                path = csc(p1, d1, p2, d2, r, s1, s2)
                if path is None:
                    continue
                th1, th2, lam, segs = path
                extra = th1 + th2 - net
                if extra > math.radians(loop):
                    continue
                key = (round(extra / (math.pi / 12)), -r, r * (th1 + th2) + lam)
                if best is None or key < best[0]:
                    best = (key, segs)
        r *= 0.7
    if best:
        return best[1], False
    k = math.dist(p1, p2) / 3
    c1 = (p1[0] + d1[0] * k, p1[1] + d1[1] * k)
    c2 = (p2[0] - d2[0] * k, p2[1] - d2[1] * k)
    return [(p1, p2, -1.0, 0, (c1, c2))], True


def csc(
    p1: Xy, d1: Xy, p2: Xy, d2: Xy, r: float, s1: int, s2: int
) -> tuple[float, float, float, list[Seg]] | None:
    n1, n2 = nl(d1), nl(d2)
    c1 = (p1[0] + s1 * r * n1[0], p1[1] + s1 * r * n1[1])
    c2 = (p2[0] + s2 * r * n2[0], p2[1] + s2 * r * n2[1])
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    k = r * (s2 - s1)
    if s1 == s2:
        if d < 1e-9:
            return None
        lam = d
        u = (dx / d, dy / d)
    else:
        if d * d < k * k:
            return None
        lam = math.sqrt(d * d - k * k)
        ndx, ndy = nl((dx, dy))
        u = ((lam * dx - k * ndx) / (d * d), (lam * dy - k * ndy) / (d * d))
    nu = nl(u)
    t1 = (c1[0] - s1 * r * nu[0], c1[1] - s1 * r * nu[1])
    t2 = (c2[0] - s2 * r * nu[0], c2[1] - s2 * r * nu[1])
    th1 = (s1 * turn(d1, u)) % (2 * math.pi)
    th2 = (s2 * turn(u, d2)) % (2 * math.pi)
    segs = arc(p1, t1, c1, r, s1, th1)
    segs.append((t1, t2, 0.0, 0, None))
    segs += arc(t2, p2, c2, r, s2, th2)
    return th1, th2, lam, segs


def arc(a: Xy, b: Xy, c: Xy, r: float, side: int, th: float) -> list[Seg]:
    """The arc from a to b about c turning th to the side, in halves when
    over 90 degrees, so no piece needs SVG's large-arc flag."""
    if th < 1e-6:
        return []
    sweep = 0 if side > 0 else 1
    if th <= math.pi / 2:
        return [(a, b, r, sweep, None)]
    # Halfway: a's radius turned by th/2 (screen angles grow clockwise).
    h = -side * th / 2
    x, y = a[0] - c[0], a[1] - c[1]
    m = (
        c[0] + x * math.cos(h) - y * math.sin(h),
        c[1] + x * math.sin(h) + y * math.cos(h),
    )
    return arc(a, m, c, r, side, th / 2) + arc(m, b, c, r, side, th / 2)


def end_cap(
    p: Xy, d: Xy, v0: float, v1: float, reach: float, right: bool, left: bool
) -> list[Seg]:
    """Closed outline past an end at p heading d: the band from v0 to v1 left
    of d, reaching `reach` beyond p, its right and/or left far corner rounded
    with radius reach. Starts a hair behind p so it overlaps the line."""
    back = -0.2
    rr, rl = (reach if right else 0.0), (reach if left else 0.0)
    pts = [
        at(p, d, back, v0),
        at(p, d, reach - rr, v0),
        at(p, d, reach, v0 + rr),
        at(p, d, reach, v1 - rl),
        at(p, d, reach - rl, v1),
        at(p, d, back, v1),
    ]
    # Right corner turns left, left corner turns left too (counterclockwise
    # outline seen from above d), so both arcs are side +1.
    segs: list[Seg] = [(pts[0], pts[1], 0.0, 0, None)]
    if rr:
        segs += arc(pts[1], pts[2], at(p, d, reach - rr, v0 + rr), rr, 1, math.pi / 2)
    segs.append((pts[2], pts[3], 0.0, 0, None))
    if rl:
        segs += arc(pts[3], pts[4], at(p, d, reach - rl, v1 - rl), rl, 1, math.pi / 2)
    segs += [(pts[4], pts[5], 0.0, 0, None), (pts[5], pts[0], 0.0, 0, None)]
    return segs


def cross(p: Sequence[Xy], q: Sequence[Xy]) -> list[tuple[Xy, float, float]]:
    """Where polylines p and q meet: the point and the length along each to it."""
    out: list[tuple[Xy, float, float]] = []
    sp = 0.0
    for a, b in pairwise(p):
        rx, ry = b[0] - a[0], b[1] - a[1]
        sq = 0.0
        for c, d in pairwise(q):
            qx, qy = d[0] - c[0], d[1] - c[1]
            den = rx * qy - ry * qx
            if abs(den) > 1e-12:
                t = ((c[0] - a[0]) * qy - (c[1] - a[1]) * qx) / den
                u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den
                if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
                    pt = (a[0] + rx * t, a[1] + ry * t)
                    if all(math.dist(pt, o[0]) > 1e-6 for o in out):
                        out.append(
                            (pt, sp + t * math.hypot(rx, ry), sq + u * math.dist(c, d))
                        )
            sq += math.dist(c, d)
        sp += math.hypot(rx, ry)
    return out


def sample(segs: Sequence[Seg], step: float) -> list[tuple[Xy, float]]:
    """Points at most step apart along the segs, each with the length it
    stands for."""
    out: list[tuple[Xy, float]] = []
    for a, b, r, sw, ctrl in segs:
        if r == 0:
            n = max(1, math.ceil(math.dist(a, b) / step))
            ln = math.dist(a, b)
            for i in range(n):
                f = (i + 0.5) / n
                out.append(
                    ((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), ln / n)
                )
        elif r < 0:
            assert ctrl
            c1, c2 = ctrl
            ln = math.dist(a, c1) + math.dist(c1, c2) + math.dist(c2, b)
            n = max(1, math.ceil(ln / step))
            for i in range(n):
                f = (i + 0.5) / n
                g = 1 - f
                out.append(
                    (
                        (
                            g**3 * a[0] + 3 * g * g * f * c1[0] + 3 * g * f * f * c2[0]
                            + f**3 * b[0],
                            g**3 * a[1] + 3 * g * g * f * c1[1] + 3 * g * f * f * c2[1]
                            + f**3 * b[1],
                        ),
                        ln / n,
                    )
                )  # fmt: skip
        else:
            # Small arc: the center is right of a -> b on screen when sweep is 1.
            h = math.dist(a, b) / 2
            if h < 1e-9:
                continue
            k = math.sqrt(max(0.0, r * r - h * h))
            ux, uy = (b[0] - a[0]) / (2 * h), (b[1] - a[1]) / (2 * h)
            side = 1 if sw else -1
            cx = (a[0] + b[0]) / 2 - side * k * uy
            cy = (a[1] + b[1]) / 2 + side * k * ux
            th = 2 * math.asin(min(1.0, h / r))
            h0 = math.atan2(a[1] - cy, a[0] - cx)
            n = max(1, math.ceil(r * th / step))
            for i in range(n):
                g = h0 + side * th * (i + 0.5) / n
                out.append(((cx + r * math.cos(g), cy + r * math.sin(g)), r * th / n))
    return out


def path_d(segs: Sequence[Seg], close: bool = False) -> str:
    """'M x y' then absolute L, A and C commands."""

    def f(p: Xy) -> str:
        return f"{p[0]:.2f} {p[1]:.2f}"

    out = [f"M{f(segs[0][0])}"]
    for a, b, r, sw, ctrl in segs:
        if math.dist(a, b) < 1e-6:
            continue
        if r == 0:
            out.append(f"L{f(b)}")
        elif r < 0:
            assert ctrl
            out.append(f"C{f(ctrl[0])} {f(ctrl[1])} {f(b)}")
        else:
            out.append(f"A{r:.2f} {r:.2f} 0 0 {sw} {f(b)}")
    if close:
        out.append("Z")
    return "".join(out)
