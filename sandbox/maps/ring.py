"""Ring hub rules Q1-Q7 of docs/hubs/rules.md on plain inputs: each arm's
entry on the stop circle, each entry's lane order, where each stopping line
stops, and the circle's radius.

In the core frame: u along the axis, v left of it, angles in deg left of the
axis. Entry k points out at 45 k deg. Offsets are left of the inward
heading, in m."""

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise, product

Uv = tuple[float, float]
MAX_CHOICES = 4096  # stop assignments tried before keeping the first ones


@dataclass(frozen=True)
class ArmIn:
    angle: float  # deg, of the arm's start from the core center
    lines: tuple[tuple[str, float], ...]  # line, offset at the arm
    far: float  # deg, of its point ring_draw.FAR m out, from the core center


@dataclass(frozen=True)
class RingIn:
    arms: dict[str, ArmIn]
    pairs: tuple[tuple[str, str, str | None], ...]  # line, arm, arm or None
    serving: frozenset[str]
    stop_at: dict[str, int]
    pitch: float
    half: float  # half a line with its casing, m
    radius: Callable[[int], float]  # joint radius of rank k
    r_min: float
    r_max: float
    # m taken off every inner fillet radius, tried in order at each radius
    shrinks: tuple[float, ...] = (0.0,)


@dataclass
class Ring:
    entry: dict[str, int]  # arm -> k
    lanes: dict[int, list[tuple[str, float]]]  # k -> (line, offset), left first
    block: dict[str, list[str]]  # arm -> its lines following one track
    stops: dict[str, int]  # line -> k of its bar
    bars: dict[int, list[str]]  # k -> lines stopping there
    r: float
    d: dict[int, float]  # k -> distance of its lanes' crossing from the center
    issues: list[str] = field(default_factory=list)
    shrink: float = 0.0  # m taken off every inner fillet radius


def wrap(a: float) -> float:
    """a in (-180, 180]."""
    a = a % 360
    return a - 360 if a > 180 else a


def vec(deg: float) -> Uv:
    a = math.radians(deg)
    return math.cos(a), math.sin(a)


def left_in(k: int) -> Uv:
    """Left of the inward heading at entry k."""
    a = math.radians(45 * k)
    return math.sin(a), -math.cos(a)


def turn(ka: int, kb: int) -> int:
    """Turn from in at ka to out at kb, in 45 deg steps left (-3..4)."""
    t = (kb - ka - 4) % 8
    return t - 8 if t > 4 else t


def entry(angle: float) -> int:
    return round(angle / 45) % 8


def entries(h: RingIn) -> dict[str, int]:
    """Q1: each arm's nearest entry; an arm alone on it may take the free
    neighbor its angle leans toward. Picks the fewest links on neighboring
    entries (45 deg pairs) or on one entry, then the fewest moved arms, then
    the least angle error."""
    near = {cid: entry(a.far) for cid, a in h.arms.items()}
    taken = Counter(near.values())
    alt = {}
    for cid, a in h.arms.items():
        k = near[cid]
        side = 1 if wrap(a.far - 45 * k) > 0 else -1
        if taken[k] == 1 and (k + side) % 8 not in taken:
            alt[cid] = (k + side) % 8
    links = [(a, b) for _, a, b in h.pairs if b and a != b]
    movable = sorted(alt)
    best: tuple[tuple[float, ...], dict[str, int]] | None = None
    for i, pick in enumerate(product((False, True), repeat=len(movable))):
        if i >= MAX_CHOICES:
            break
        ent = dict(near)
        ent.update({c: alt[c] for c, m in zip(movable, pick, strict=True) if m})
        if len(set(ent.values())) < len(taken):
            continue  # two moved arms on one free entry
        bad = sum(ent[a] == ent[b] or abs(turn(ent[a], ent[b])) == 3 for a, b in links)
        err = sum(abs(wrap(h.arms[c].far - 45 * k)) for c, k in ent.items())
        score = (bad, sum(pick), err)
        if best is None or score < best[0]:
            best = (score, ent)
    return best[1] if best else near


def ends(h: RingIn) -> dict[str, set[str]]:
    """Line -> its arms ending in the hub."""
    out: dict[str, set[str]] = {}
    for line, a, b in h.pairs:
        if b is None:
            out.setdefault(line, set()).add(a)
    return out


def candidates(h: RingIn, ent: dict[str, int]) -> dict[str, list[int]]:
    """Stopping line -> the entries it can stop at, the override alone if
    set."""
    out: dict[str, set[int]] = {}
    for line, a, b in h.pairs:
        if line in h.serving:
            out.setdefault(line, set()).update(ent[c] for c in (a, b) if c)
    return {
        ln: [h.stop_at[ln]] if ln in h.stop_at else sorted(ks) for ln, ks in out.items()
    }


def order(
    h: RingIn, ent: dict[str, int], stops: dict[str, int]
) -> tuple[dict[int, list[str]], dict[str, list[str]]]:
    """Q3: each entry's lines left to right looking in, and each arm's block:
    arms leftmost first (smallest angle from the entry), each in its own
    order; a line already placed, or ending at another entry, is left to
    a connector; a line ending here from another entry's arm goes on the
    side of its arm."""
    end_arms = ends(h)
    lanes: dict[int, list[str]] = {}
    block: dict[str, list[str]] = {}
    for k in sorted(set(ent.values())):
        arms = sorted(
            (c for c in h.arms if ent[c] == k),
            key=lambda c: wrap(h.arms[c].angle - 45 * k),
        )
        out: list[str] = []
        for cid in arms:
            mine = []
            for line, _ in sorted(h.arms[cid].lines, key=lambda e: -e[1]):
                if line in out or line in mine:
                    continue
                if cid in end_arms.get(line, ()) and stops.get(line, k) != k:
                    continue
                mine.append(line)
            block[cid] = mine
            out += mine
        lanes[k] = out
    for line, arms in end_arms.items():
        k = stops.get(line)
        if k is None or line in lanes.get(k, []):
            continue
        cid = min(arms, key=lambda c: abs(wrap(h.arms[c].angle - 45 * k)))
        rel = wrap(h.arms[cid].angle - 45 * k)
        lanes.setdefault(k, [])
        if rel < 0:
            lanes[k].insert(0, line)
        else:
            lanes[k].append(line)
    return {k: ls for k, ls in lanes.items() if ls}, block


def express(lanes: dict[int, list[str]], bars: dict[int, list[str]]) -> int:
    """Lines between a bar's first and last line that do not stop there."""
    n = 0
    for k, on in bars.items():
        idx = [i for i, ln in enumerate(lanes[k]) if ln in on]
        n += sum(1 for ln in lanes[k][idx[0] : idx[-1] + 1] if ln not in on)
    return n


def span(ks: list[int]) -> int:
    """Deg around the circle covering every bar: 360 less the widest gap."""
    a = sorted({45 * k for k in ks})
    if len(a) < 2:
        return 0
    gaps = [b - x for x, b in pairwise(a)] + [a[0] + 360 - a[-1]]
    return 360 - max(gaps)


def stops(h: RingIn, ent: dict[str, int]) -> dict[str, int]:
    """Q4: each stopping line's entry: fewest lines through bars, then the
    shortest transfer span, then fewest bars, then ending lines on their
    straightest arm."""
    cand = candidates(h, ent)
    lines = sorted(cand)
    end_arms = ends(h)
    best: tuple[tuple[float, ...], dict[str, int]] | None = None
    for i, pick in enumerate(product(*(cand[ln] for ln in lines))):
        if i >= MAX_CHOICES:
            break
        st = dict(zip(lines, pick, strict=True))
        bars: dict[int, list[str]] = {}
        for ln, k in st.items():
            bars.setdefault(k, []).append(ln)
        lanes, _ = order(h, ent, st)
        crooked = sum(
            min(abs(wrap(h.arms[c].angle - 45 * k)) for c in end_arms[ln])
            for ln, k in st.items()
            if ln in end_arms
        )
        score = (express(lanes, bars), span(list(bars)), len(bars), crooked)
        if best is None or score < best[0]:
            best = (score, st)
    return best[1] if best else {}


def offsets(
    lanes: dict[int, list[str]], bars: dict[int, list[str]], pitch: float
) -> dict[int, list[tuple[str, float]]]:
    """Q5: lanes a pitch apart, the bar's middle (or the bundle's) on the
    entry's radial."""
    out = {}
    for k, ls in lanes.items():
        o = [((len(ls) - 1) / 2 - i) * pitch for i in range(len(ls))]
        on = [o[i] for i, ln in enumerate(ls) if ln in bars.get(k, [])]
        mid = (on[0] + on[-1]) / 2 if on else 0.0
        out[k] = [(ln, x - mid) for ln, x in zip(ls, o, strict=True)]
    return out


def chord(lanes: list[tuple[str, float]], on: list[str]) -> float:
    """Half the bar: from its middle to its outer lines' centers."""
    o = [x for ln, x in lanes if ln in on]
    return (max(o) - min(o)) / 2 if o else 0.0


def meet(p: Uv, d: Uv, q: Uv, e: Uv) -> Uv | None:
    det = d[0] * e[1] - d[1] * e[0]
    if abs(det) < 1e-9:
        return None
    t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / det
    return p[0] + d[0] * t, p[1] + d[1] * t


def crossing(k: int, o: float, d: float) -> Uv:
    u, n = vec(45 * k), left_in(k)
    return d * u[0] + o * n[0], d * u[1] + o * n[1]


def through(h: RingIn, ent: dict[str, int]) -> list[tuple[str, int, int]]:
    """(line, ka, kb) of each pair crossing the inner zone, once each."""
    out = []
    for line, a, b in h.pairs:
        if b is None or ent[a] == ent[b]:
            continue
        t = (line, ent[a], ent[b])
        if t not in out and (line, ent[b], ent[a]) not in out:
            out.append(t)
    return out


def ranks(
    pairs: list[tuple[str, int, int]], lanes: dict[int, list[tuple[str, float]]]
) -> dict[tuple[str, int, int], int]:
    """Q8: rank from the inside among lines turning between the same
    entries."""
    off = {(k, ln): o for k, ls in lanes.items() for ln, o in ls}
    groups: dict[tuple[int, int], list[tuple[str, int, int]]] = {}
    for p in pairs:
        groups.setdefault((p[1], p[2]), []).append(p)
    out = {}
    for (ka, kb), ps in groups.items():
        left = turn(ka, kb) > 0
        ps.sort(key=lambda p: -off[ka, p[0]] if left else off[ka, p[0]])
        out.update({p: i for i, p in enumerate(ps)})
    return out


def fits(
    h: RingIn,
    r: float,
    lanes: dict[int, list[tuple[str, float]]],
    bars: dict[int, list[str]],
    pairs: list[tuple[str, int, int]],
    rank: dict[tuple[str, int, int], int],
    shrink: float = 0.0,
) -> dict[int, float] | None:
    """Q6 at radius r: each entry's crossing distance, or None if two
    neighboring bundles overlap (facing lanes of lines running between them
    excepted) or an inner fillet (its radius less shrink)
    does not fit."""
    d = {}
    for k, ls in lanes.items():
        c = chord(ls, bars.get(k, []))
        if c >= r:
            return None
        d[k] = math.sqrt(r * r - c * c)
    ks = sorted(lanes)
    for i, k in enumerate(ks):
        nxt = ks[(i + 1) % len(ks)]
        if len(ks) < 2:
            break
        gap = ((nxt - k) % 8 or 8) * 45
        # Facing lanes of lines running between the two entries turn into
        # each other, so they need no gap.
        both = {ln for ln, ka, kb in pairs if {ka, kb} == {k, nxt}}
        right = sorted(lanes[k], key=lambda e: e[1])
        left = sorted(lanes[nxt], key=lambda e: -e[1])
        while right and right[0][0] in both:
            right.pop(0)
        while left and left[0][0] in both:
            left.pop(0)
        if not right or not left:
            continue
        # Toward the next entry (larger angle) is the bundle's right side.
        e1 = -right[0][1] + h.half
        e2 = left[0][1] + h.half
        if e1 >= r or e2 >= r:
            return None
        if math.degrees(math.asin(e1 / r) + math.asin(e2 / r)) > gap:
            return None
    off = {(k, ln): o for k, ls in lanes.items() for ln, o in ls}
    for p in pairs:
        line, ka, kb = p
        if abs(turn(ka, kb)) in (0, 3):
            continue  # straight, or the 45 deg pairs
        xa, xb = crossing(ka, off[ka, line], d[ka]), crossing(kb, off[kb, line], d[kb])
        ua, ub = vec(45 * ka), vec(45 * kb)
        m = meet(xa, (-ua[0], -ua[1]), xb, ub)
        if m is None:
            continue
        phi = math.radians(45 * abs(turn(ka, kb)))
        t = (h.radius(rank[p]) - shrink) * math.tan(phi / 2)
        if math.dist(xa, m) < t or math.dist(xb, m) < t:
            return None
    return d


def layout(h: RingIn) -> Ring:
    ent = entries(h)
    st = stops(h, ent)
    bars: dict[int, list[str]] = {}
    for ln, k in st.items():
        bars.setdefault(k, []).append(ln)
    names, block = order(h, ent, st)
    lanes = offsets(names, bars, h.pitch)
    pairs = through(h, ent)
    rank = ranks(pairs, lanes)
    issues = [
        f"{ln}: entries {ka} and {kb} 45 deg apart, joined inside"
        for ln, ka, kb in pairs
        if abs(turn(ka, kb)) == 3
    ]
    issues += [
        f"{k}: lines run through its bar" for k in bars if express(names, {k: bars[k]})
    ]

    def attempt(r: float) -> tuple[dict[int, float] | None, float]:
        for shrink in h.shrinks:
            d = fits(h, r, lanes, bars, pairs, rank, shrink)
            if d is not None:
                return d, shrink
        return None, 0.0

    r = h.r_min
    d, shrink = attempt(r)
    while d is None and r < h.r_max:
        r += 1.0
        d, shrink = attempt(r)
    if d is None:
        issues.append(f"nothing fits inside {h.r_max:.0f} m")
        d, shrink = {k: r for k in lanes}, 0.0
    return Ring(ent, lanes, block, st, bars, r, d, issues, shrink)
