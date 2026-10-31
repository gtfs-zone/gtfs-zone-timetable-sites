"""Junction geometry shared by the style scenes and the MBTA stages: node
kinds and through pairs, base offsets, cuts and connectors at bends and
forks, and the drawing constants."""

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import combinations, pairwise

from sandbox.maps import draw
from sandbox.maps.draw import Seg, Track, connector, nl
from sandbox.maps.geo import Xy, foot
from sandbox.maps.scene import (
    Hub,
    Line,
    Transfer,
)

# Quadrant label, side (+1 left of the dominant corridor), along (+1 ahead),
# in tie order.
QUADRANTS = (
    ("left-front", 1, 1),
    ("right-front", -1, 1),
    ("right-back", -1, -1),
    ("left-back", 1, -1),
)

LABEL = "#333"
LABEL_SIZE = 40  # m
NODE_R = 4  # m, junction marker
NODE_W = 1  # m
REF_W = 3  # m, real street
REF_DOT = 4  # m, real stop
REF_DASH = "6 6"  # m, hub disk
REF_OPACITY = 0.35
RING_OUT = 100  # m, furthest a ring hub's arm starts bending outside the disk


def arm_shift(hub: Hub | None, cid: str, pitch: float) -> Xy:
    """The hub's sideways move of an arm, across its core axis."""
    n = dict(hub.shift).get(cid, 0.0) if hub is not None else 0.0
    if not n:
        return 0.0, 0.0
    deg = hub.axis
    z = next((z for z in hub.zips if cid in z.arms), None)
    if z is not None:
        deg += hub.grid * round((z.heading - hub.axis) / hub.grid) % 180
    a = math.radians(deg)
    ev = nl((math.cos(a), -math.sin(a)))
    return ev[0] * n * pitch, ev[1] * n * pitch


def darker(color: str, k: float) -> str:
    rgb = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c * (1 - k)):02x}" for c in rgb)


def dot(a: Xy, b: Xy) -> float:
    return a[0] * b[0] + a[1] * b[1]


def sign(v: float) -> int:
    return 1 if v > 0 else -1


# A corridor end: corridor id, 0 at its a end (s = 0), 1 at its b end.
type End = tuple[str, int]


def neg(d: Xy) -> Xy:
    return -d[0], -d[1]


def meet(a: tuple[Xy, Xy], b: tuple[Xy, Xy]) -> Xy:
    """Where two lines, each a point and a direction, cross."""
    (p, d), (q, e) = a, b
    det = d[0] * e[1] - d[1] * e[0]
    if abs(det) < 1e-9:
        raise ValueError(f"parallel rails at {p}, {q}")
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / det
    return p[0] + d[0] * t, p[1] + d[1] * t


def by_o(e: tuple[Line, float]) -> float:
    return e[1]


def side(e: End) -> int:
    """+1 where the corridor runs into its node (b end), -1 where it leaves."""
    return 1 if e[1] else -1


@dataclass
class Crossing:
    p: Xy
    top: str  # dominant track, drawn on top
    under: str
    s: dict[str, float]  # track -> s at p
    lines: dict[str, list[tuple[Line, float]]]  # track -> lines drawn at p
    # Corridor tracks, or at a node the through pairs' forced axes.
    tracks: dict[str, Track]
    node: str | None = None


@dataclass
class Slot:
    corridor: str
    p: Xy  # centerline point
    d: Xy  # corridor direction
    lines: list[tuple[Line, float]]  # lines it spans, by offset


@dataclass
class Placed:
    transfer: Transfer
    crossing: Crossing | None  # None: placed by hand or on a hub ring
    scores: dict[str, tuple[int, float]]  # quadrant -> (stops, line m)
    quadrant: str
    arc: list[Seg]
    ends: tuple[Xy, Xy]  # on the top, under near line
    colors: tuple[str, str]
    slots: list[Slot]


@dataclass
class Junction:
    """Corridor ends meeting at a node."""

    node: str
    p: Xy
    kind: str  # bend, fork, T, crossing, free
    ends: list[End]
    heading: dict[End, Xy]  # geographic, out of the node
    forced: dict[End, Xy]  # drawn out of the node (T, crossing), else heading
    through: list[tuple[End, End]]  # through pairs, dominant first
    trunk: End | None = None  # bend, fork: the end with most lines; free: None
    trim: dict[End, float] = field(default_factory=dict)  # lanes stop, m
    # Bend, fork: slot swaps' (line, far end) -> kept offset, and X length.
    kept: dict[tuple[str, End], float] = field(default_factory=dict)
    xlen: dict[End, float] = field(default_factory=dict)

    @property
    def forced_kind(self) -> bool:
        return self.kind in ("T", "crossing")


def classify(
    nid: str,
    p: Xy,
    ends: list[End],
    heading: dict[End, Xy],
    links: list[tuple[str, int, End, End]],
    length: dict[End, float],
    fork: float,
    straight: float,
) -> Junction:
    """The node's kind, through pairs and forced end directions, from its
    ends' headings out of it and its links (line id, trips, end, end)."""
    if len(ends) < 2:
        raise ValueError(f"node {nid} joins {len(ends)} corridor end")
    if len(ends) > 4:
        raise ValueError(f"node {nid} joins {len(ends)} corridor ends")

    def angle(a: End, b: End) -> float:
        return math.degrees(abs(draw.turn(heading[a], heading[b])))

    def rank(pr: tuple[End, End]) -> tuple[int, int, float]:
        on = [trips for _, trips, x, y in links if {x, y} == set(pr)]
        return sum(on), len(on), sum(length[e] for e in pr)

    pairs = list(combinations(ends, 2))
    if len(ends) == 2 or any(angle(a, b) < fork for a, b in pairs):
        kind = "bend" if len(ends) == 2 else "fork"
        return unforced(nid, p, kind, ends, heading, links)
    best = max(angle(a, b) for a, b in pairs)
    a, b = max((pr for pr in pairs if angle(*pr) >= best - straight), key=rank)
    if angle(a, b) < 90:
        raise ValueError(f"through pair at {nid} meets at {angle(a, b):.0f} deg")
    u = draw.unit(heading[a][0] - heading[b][0], heading[a][1] - heading[b][1])
    forced = {a: u, b: neg(u)}
    n = nl(u)
    rest = [e for e in ends if e not in forced]
    for e in rest:
        k = sign(dot(heading[e], n))
        forced[e] = (k * n[0], k * n[1])
    through = [(a, b)]
    kind = "T"
    if len(rest) == 2:
        if dot(forced[rest[0]], forced[rest[1]]) > 0:
            raise ValueError(f"{rest[0][0]} and {rest[1][0]} leave {nid} on one side")
        through.append((rest[0], rest[1]))
        kind = "crossing"
    return Junction(nid, p, kind, ends, heading, forced, through)


def unforced(
    nid: str,
    p: Xy,
    kind: str,
    ends: list[End],
    heading: dict[End, Xy],
    links: list[tuple[str, int, End, End]],
) -> Junction:
    """A junction drawn at its real angles, its trunk the end most lines
    use."""
    users = {e: {line for line, _, x, y in links if e in (x, y)} for e in ends}
    trunk = max(ends, key=lambda e: len(users[e]))
    return Junction(nid, p, kind, ends, heading, dict(heading), [], trunk)


@dataclass(frozen=True)
class Conflict:
    """Through lines from a to b that cannot all keep their offset."""

    kind: str  # spacing: they change order or spacing; loop: b already set
    a: End
    b: End
    lines: tuple[str, ...]
    want: tuple[float, ...]  # base each line wants on b
    base: float  # base b has


def bases(
    through: list[tuple[End, End, list[str]]],
    count: dict[str, int],
    slot: dict[tuple[str, str], int],
    pitch: float,
    trips: Callable[[str, End, End], int],
) -> tuple[dict[str, float], list[Conflict]]:
    """Base offsets so lines going through a through pair (a, b, line ids)
    keep their offset: chains of corridors through pairs join, each chain's
    corridor with most lines (count) centered. Where the lines want
    different bases, the line with most trips wins; a chain reaching a
    corridor already set keeps its base. Both are conflicts."""

    def centered(cid: str, line: str) -> float:
        return ((count[cid] - 1) / 2 - slot[line, cid]) * pitch

    adj: dict[str, list[tuple[End, End, list[str]]]] = {}
    for a, b, on in through:
        adj.setdefault(a[0], []).append((a, b, on))
        adj.setdefault(b[0], []).append((b, a, on))
    base = dict.fromkeys(count, 0.0)
    conflicts: list[Conflict] = []
    done: set[str] = set()
    for root in sorted(count, key=lambda k: -count[k]):
        if root in done or root not in adj:
            continue
        done.add(root)
        queue = [root]
        while queue:
            for a, b, on in adj[queue.pop(0)]:
                want = [
                    -side(b) * side(a) * (base[a[0]] + centered(a[0], ln))
                    - centered(b[0], ln)
                    for ln in on
                ]
                if not want:
                    continue
                best = max(range(len(on)), key=lambda i: trips(on[i], a, b))
                if max(want) - min(want) > 1e-6:
                    conflicts.append(
                        Conflict("spacing", a, b, tuple(on), tuple(want), want[best])
                    )
                if b[0] in done:
                    if abs(base[b[0]] - want[best]) > 1e-6:
                        conflicts.append(
                            Conflict("loop", a, b, tuple(on), tuple(want), base[b[0]])
                        )
                    continue
                base[b[0]] = want[best]
                done.add(b[0])
                queue.append(b[0])
    return base, conflicts


# A line going between two corridor ends at a node: line id, trips, end, end.
type Link = tuple[str, int, End, End]


@dataclass(frozen=True)
class Geo:
    """What junction geometry reads of a set of corridors."""

    name: str  # error prefix
    tracks: dict[str, Track]
    radius: dict[str, float]  # centerline corner radius per corridor
    offsets: dict[str, dict[str, float]]  # corridor -> line id -> offset
    params: dict

    def off(self, line: str, cid: str) -> float:
        return self.offsets[cid][line]

    def v_in(self, e: End, line: str) -> float:
        """The line's offset left of travel into the node along e."""
        return side(e) * self.off(line, e[0])

    def v_out(self, e: End, line: str) -> float:
        """The line's offset left of travel out of the node along e."""
        return -self.v_in(e, line)


def free_radius(g: Geo, j: Junction, line: str, x: End, y: End) -> float:
    """The line's arc radius from x to y at a free node: concentric about
    the larger of the two corridors' radii, at least corner + width / 2."""
    r = max(g.radius[x[0]], g.radius[y[0]])
    th = draw.turn(neg(j.heading[x]), j.heading[y])
    if abs(th) < 1e-9:
        return r
    rmin = g.params["corner"] + g.params["width"] / 2
    return max(rmin, r - sign(th) * (g.v_in(x, line) + g.v_out(y, line)) / 2)


def free_cuts(g: Geo, j: Junction, links: list[Link]) -> dict[tuple[str, End], float]:
    """(line id, end) -> m from the node where each line's lane stops at a
    free node: all lanes of an end stop together, at the most any link
    through that end needs for its concentric turn, plus on the link's end
    with fewer lines an S between its two offsets."""
    for line, _, x, y in links:
        r = max(g.radius[x[0]], g.radius[y[0]])
        tan = r * math.tan(abs(draw.turn(neg(j.heading[x]), j.heading[y])) / 2)
        s = draw.s_length(g.v_in(x, line) - g.v_out(y, line), r)
        branch = x if len(g.offsets[x[0]]) < len(g.offsets[y[0]]) else y
        for e in (x, y):
            need = tan + s if e == branch else tan
            j.trim[e] = max(j.trim.get(e, 0.0), need)
    return {(line, e): j.trim[e] for line, _, x, y in links for e in (x, y)}


def set_cuts(g: Geo, j: Junction, links: list[Link]) -> dict[tuple[str, End], float]:
    """(line id, end) -> m from the node where each line's lane stops at a
    bend or fork; sets j's slot swaps and trims. T and crossing nodes are
    drawn only as hubs, so they raise, as does a link not through the
    trunk. A free node cuts by `free_cuts`."""
    if j.kind == "free":
        return free_cuts(g, j, links)
    if j.forced_kind:
        raise ValueError(f"{g.name}: {j.kind} node {j.node} is drawn only as a hub")
    cut: dict[tuple[str, End], float] = {}
    t = j.trunk
    assert t is not None
    r = g.radius[t[0]]
    j.kept = kept_offsets(g, t, links)
    j.xlen = {}
    for (line, e), k in j.kept.items():
        x = swap_length(g, k - g.off(line, t[0]))
        j.xlen[e] = max(j.xlen.get(e, 0.0), x)
    for line, _, x, y in links:
        if t not in (x, y):
            raise ValueError(
                f"{g.name}: {line} goes {x[0]} -> {y[0]} at {j.kind}"
                f" {j.node}, not through its trunk {t[0]}"
            )
        e = y if x == t else x
        tan = r * math.tan(abs(draw.turn(neg(j.heading[t]), j.heading[e])) / 2)
        v = g.v_in(t, line)
        if (line, e) in j.kept:
            v = side(t) * j.kept[line, e]
            cut[line, t] = max(cut.get((line, t), 0.0), tan + j.xlen[e])
        else:
            cut[line, t] = max(cut.get((line, t), 0.0), tan)
        shift = abs(v - g.v_out(e, line))
        need = 2 * tan + draw.s_length(shift, r)
        j.trim[e] = max(j.trim.get(e, 0.0), need)
    for line, _, x, y in links:
        for e in (x, y):
            if e != t:
                cut[line, e] = j.trim[e]
    return cut


def at_end(g: Geo, e: End, o: float, m: float) -> tuple[Xy, Xy]:
    """The point m out of the node along e, o left of the corridor's
    direction, and the heading out of the node there."""
    tr = g.tracks[e[0]]
    s = min(max(tr.length - m if e[1] else m, 0.0), tr.length)
    t = tr.frame(s)[1]
    return tr.point(s, o), neg(t) if e[1] else t


def bend_radius(g: Geo, j: Junction, line: str, e: End, v: float) -> float:
    """The line's arc radius turning from the trunk, v left of travel into
    the node, to e at a bend or fork: concentric about the trunk's radius,
    at least corner + width / 2."""
    assert j.trunk is not None
    r = g.radius[j.trunk[0]]
    th = draw.turn(neg(j.heading[j.trunk]), j.heading[e])
    if abs(th) < 1e-9:
        return r
    rmin = g.params["corner"] + g.params["width"] / 2
    return max(rmin, r - sign(th) * (v + g.v_out(e, line)) / 2)


def swap_length(g: Geo, shift: float) -> float:
    """Along length of a slot swap's S shifting shift m."""
    p = g.params
    return draw.x_length(shift, p["swap_r"], math.radians(p["swap"]))


def link_segs(
    g: Geo, j: Junction, line: str, e1: End, e2: End, a: tuple[Xy, Xy],
    b: tuple[Xy, Xy], m: tuple[float, float],
) -> list[tuple[list[Seg], bool]]:  # fmt: skip
    """Connectors from the line's lane end at e1 (point, heading into the
    node) across the node to its lane at e2 (point, heading out), m their
    cuts: one concentric turn (always at a free node), or at a slot swap a
    straight, the X's S into the kept trunk slot and the turn (one when any
    of them is a cubic). Each with whether it is a cubic."""
    (p1, d1), (p2, d2) = a, b
    rmin = g.params["corner"] + g.params["width"] / 2
    if j.kind == "free":
        return [connector(p1, d1, p2, d2, free_radius(g, j, line, e1, e2), rmin)]
    t = j.trunk
    assert t is not None
    far = e2 if e1 == t else e1
    r = bend_radius(g, j, line, far, g.v_in(t, line))
    one = [connector(p1, d1, p2, d2, r, rmin)]
    if (line, far) not in j.kept:
        return one
    if e1 == t:
        pt, dt, pf, df, mt = p1, d1, p2, d2, m[0]
    else:
        pt, dt, pf, df, mt = p2, neg(d2), p1, neg(d1), m[1]
    k, o = j.kept[line, far], g.off(line, t[0])
    x = swap_length(g, k - o)
    c = mt - min(j.xlen[far], mt) / 2
    q1, f1 = at_end(g, t, o, c + x / 2)
    q2, f2 = at_end(g, t, k, c - x / 2)
    f1, f2 = neg(f1), neg(f2)
    sr, loop = g.params["swap_r"], 2 * g.params["swap"] + 1
    rk = bend_radius(g, j, line, far, side(t) * k)
    parts = [
        connector(pt, dt, q1, f1, r, rmin),
        connector(q1, f1, q2, f2, sr, sr, loop),
        connector(q2, f2, pf, df, rk, rmin),
    ]
    if any(cubic for _, cubic in parts):
        return one
    if e1 == t:
        return parts
    return [(draw.reverse(segs), cubic) for segs, cubic in reversed(parts)]


def kept_offsets(g: Geo, t: End, links: list[Link]) -> dict[tuple[str, End], float]:
    """(line, far end) -> the trunk offset the line would have if its link
    group kept its far end's order on the trunk t, for lines where that is
    not their own."""
    groups: dict[End, list[str]] = {}
    for line, _, x, y in links:
        if t in (x, y):
            on = groups.setdefault(y if x == t else x, [])
            if line not in on:
                on.append(line)
    out: dict[tuple[str, End], float] = {}
    for e, on in groups.items():
        want = sorted(g.v_in(t, ln) for ln in on)
        for ln, v in zip(sorted(on, key=lambda ln: g.v_out(e, ln)), want, strict=True):
            if abs(v - g.v_in(t, ln)) > 1e-6:
                out[ln, e] = side(t) * v
    return out


def node_swaps(g: Geo, links: list[Link]) -> list[tuple[str, str]]:
    """(busier line, other line) for two lines going between the same two
    ends of a node whose left-right order flips there; ties by later id."""
    groups: dict[frozenset[End], list[Link]] = {}
    for link in links:
        groups.setdefault(frozenset(link[2:]), []).append(link)
    out = []
    for group in groups.values():
        for (la, ta, x, y), (lb, tb, _, _) in combinations(group, 2):
            before = g.v_in(x, la) - g.v_in(x, lb)
            after = g.v_out(y, la) - g.v_out(y, lb)
            if before * after < 0:
                (_, hi), (_, lo) = sorted(((ta, la), (tb, lb)), reverse=True)
                out.append((hi, lo))
    return out


def slide_out(ss: list[float], end: int, clear: float, gap: float) -> dict[int, float]:
    """Indices of ss (sorted, along a corridor) inside the trim at end (0 a,
    1 b) -> their s slid out to clear, in order, each gap past the last;
    stops at the first one already clear."""
    out: dict[int, float] = {}
    step = -gap if end else gap
    for i in reversed(range(len(ss))) if end else range(len(ss)):
        if (ss[i] - clear) * step >= 0:
            break
        out[i] = clear
        clear += step
    return out


def in_band(q: Xy, pts: list[Xy], lo: float, hi: float) -> bool:
    """Whether q is beside the polyline, from lo to hi left of it."""
    for a, b in pairwise(pts):
        dist, f = foot(q, a, b)
        left = dot((q[0] - f[0], q[1] - f[1]), nl(draw.unit(b[0] - a[0], b[1] - a[1])))
        if dist - abs(left) < 1e-6 and lo <= left <= hi:
            return True
    return False


def slot_reach(params: dict) -> float:
    return params["marker"] + params["border"]
