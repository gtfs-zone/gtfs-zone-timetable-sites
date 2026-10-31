"""Stages `nocut_paths` and `nocut_map`: the ring hubs with no disk cut.
Corridors run on their own tracks until as near the stop circle as a hub
path onto its entry fits (docs/stages/nocut.md).

# Meaning
The ring hubs on the map. Each hub keeps its stop
circle, entries, bars and inner paths (Q1-Q8, Q10, the same rules on the
same arms), but its disk is neither drawn nor a cut: an arm's lanes follow
their corridor inward and leave it at the innermost point where the
outer-zone path (Q9: block, ribbon or turn) still fits. No line leaves
its arm within R + ring_run of the core (issue `cut`).

# Calculation
- Hub arms, frames and entries come from hub_rings (on the skeleton's
  disks), unchanged. R is Q6 again with the inner
  fillets allowed to shrink first (param `inner`), so it is at most
  hub_rings' R.
- nocut_paths: inside the skeleton disk, each laid out hub's non-zip
  corridor runs on the skeleton's traced line (junction out to the disk
  edge, `Skeleton.inner`) instead of its straight spoke, from the core
  center when that line starts R + ring_run or more from it; spans move
  along. An arm whose corridor no traced line ends on (within
  corridors.tol) keeps its spoke (stat `spokes kept`).
- nocut_paths: each laid out hub's arm (zip branches and arms whose
  corridor starts at a zip fork included) starts where the last of its
  lanes, from the hub end, leaves R + style.ring_run from the core center
  for good (0.5 m past its last point inside, lanes at their corridor
  offsets), instead of at the disk edge or fork; the corridor end's trim
  moves there too, so lanes the hub drops end there with a cap. An arm
  with under 1 m of corridor left past that (it ends at a neighbor hub or
  a neighbor's zip fork inside the zone) fails its hub. Q1 takes
  each entry from the arm's point 60 m out along its track, Q3 its angle
  from its old disk-edge start. The ring rules then run on these tracks with Q9's search
  (5 m steps from the arm start) reaching `reach` m out, at most half
  the arm. Q9's "bends from N m outside the disk" issues are dropped:
  every start past R + ring_run is now the rule, measured as stats.
- nocut_paths Q11: the above runs twice. After the first, each laid out
  hub's plain arm's corridor end is bent onto its entry's radial
  (`bend_r`): a clothoid from its lanes' center at R + ring_run out to
  the street; two bends meeting halfway join as one clothoid. The second
  run lays the hubs out on those corridors with Q1's far points kept.
- nocut_paths: a corridor joining plain arms of two laid out hubs, up to
  `pair_max` m between their arm starts, is drawn as one S per line from
  one bar to the other (`pair_run` m radial at each end, arc-line-arc,
  else one clothoid bar to bar; lines as offsets of one center track);
  its lanes are dropped.
- nocut_paths: a `cut` issue is a cut tick (a line leaving its arm lane)
  under R + ring_run from the core center, 0.5 m slack.
- nocut_map: rings.build_map's lanes cut at these paths, with
  stop circles and failed hubs' disks only. A `circle` issue is a corridor
  lane passing inside a hub's stop circle (sampled every 5 m).
- nocut_map panel final: the same lanes and hubs with no stop circles,
  disks or skeleton. Hub bars stay the only bars (corridors meet there);
  their tip lists the hub's stops and the bar's lines. A hub with one bar
  and no transfer is drawn as stop dots instead, one per line on the bar,
  with the bar's tip. Every other stop
  (pair groups once) is a white dot of `stop_dot` m, bordered like a
  style marker (style.border, its line darkened by style.darken), on each
  serving line whose drawn lane covers its corridor point; on a hub
  pair's S it keeps its share of the corridor between the arm starts.
  Dots are under the transfer arcs and bars. Stat `stops off drawn
  lanes`: stops with no such lane.

# Example
Hub 861 (Prudential): R 68 m, ring_run 20, so its arms start 88 m from
the core instead of at the 159 m disk edge; sw's block, which bent from
the disk edge, now leaves its lane where the arc-line-arc first fits
inside 88 + reach m.
"""

import math
import statistics
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from itertools import pairwise

from markupsafe import escape
from pyclothoids import Clothoid

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.maps.svg import simplify
from sandbox.maps import draw, ring, rings
from sandbox.maps.built import Built
from sandbox.maps.corridors import Corridors
from sandbox.maps.draw import Seg, Track
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.geom import End, Placed, darker, meet, neg
from sandbox.maps.lanes import lines_layer
from sandbox.maps.match import colors, skeleton_layer
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.ring_draw import ring_connector
from sandbox.maps.rings import (
    DASH,
    FAILED_COLOR,
    RING_COLOR,
    Arms,
    RingMap,
    Rings,
    laps,
    route_key,
)
from sandbox.maps.scene import Scene
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

STEP = 5.0  # m between lane samples for the circle issue
OUTSIDE = "outside the disk"  # Q9's issue text for a path starting past the arm start
FAR = 50.0  # m past R + ring_run counted as a far start

REACH = Param(
    "reach",
    "float",
    200.0,
    0,
    1000,
    unit="m",
    help="how far out along an arm a hub path may start leaving its lane",
    doc="""
    # Meaning
    With no disk, an arm starts at R + ring_run from the core center and
    its lanes run inward as far as a hub path fits; reach bounds how far
    out Q9 searches for that point.

    # Calculation
    - Q9 tries starts 0, 5, 10, ... m along the arm from R + ring_run, up
      to min(reach, half the arm), and takes the first that fits (largest
      radius, at most 60 deg past the heading change, no cubic).
    - None fits: it starts at 0 with a turn of up to 180 deg.
    - Q11's bend searches as far out for where the street resumes.
    - The scene's arm lanes are reach + 1 m long.

    # Example
    200 m: the old disk-cut search reached 100 m past the disk edge,
    whose median is about 70 m past R + ring_run, so 200 m covers the
    same ground.
    """,
)
INNER = Param(
    "inner",
    "float",
    20.0,
    0,
    200,
    unit="m",
    help="smallest inner-zone corner Q6 may shrink to before R grows",
    doc="""
    # Meaning
    Q6 grows R until the inner fillets fit at style.corner. Here it first
    tries tighter inner fillets, down to inner, so R stays as small as
    the bundles allow.

    # Calculation
    - At each R from ring_min up in 1 m steps, Q6 tries the inner fillet
      radii joint_radius(k) less 0, 5, 10, ... m, down to a shrink of
      style.corner - inner; the first that fits sets R and the shrink.
    - Q8 draws every inner fillet of the hub with that shrink.
    - inner at style.corner or more: Q6 as hub_rings.

    # Example
    corner 45, inner 20: 818's R 72 was set by its inner fillets; with them
    shrunk by up to 25 m it is 48. 928's R 112 is set by its bundles'
    45 deg gaps and stays. 40 of 83 hubs get smaller (2026-10-28).
    """,
)
PAIR_RUN = Param(
    "pair_run",
    "float",
    5.0,
    0,
    100,
    unit="m",
    help="radial run outside the bar before a hub pair's S leaves the entry",
    doc="""
    # Meaning
    Two laid out hubs joined by a corridor draw its lines as one S from one
    stop circle to the other instead of two Q9 hand-offs and a lane between.
    pair_run is how far each line runs straight out of its bar first.

    # Calculation
    - Per corridor with both ends on plain (non-zip) arms of two laid out
      hubs, every line on it a hub path through both arms, all on one entry
      at each hub, in the same left-to-right order at both ends.
    - Center track: from A's bar chord radially out pair_run m, an
      arc-line-arc (largest radius from 1000 m down to half the bundle +
      swap_r, at most 60 deg past the heading change) to pair_run m outside
      B's bar, radially in. Where no arc-line-arc fits, one G1 clothoid
      from A's bar to B's (no radial runs). Lines are its offsets, so the
      bundle stays parallel; each hub draws its half (split at the
      midpoint).
    - The corridor's lanes for these lines are dropped, and so are Q9's
      cubic join issues on them. Skipped pairs (zip, line not through, two
      entries, order, cubic: the clothoid loops) are stats.

    # Example
    37 / 784 (cores 132 m apart, R 40 + 40): route 4 and 354 leave 37's
    bar, run 5 m out and S onto 784's entry 5 m out of its bar.
    """,
)
PAIR_MAX = Param(
    "pair_max",
    "float",
    1000.0,
    0,
    5000,
    unit="m",
    help="longest corridor between two hubs drawn as one S",
    doc="""
    # Meaning
    A hub pair's S replaces the corridor's street shape between them; over
    pair_max m of corridor the lanes and Q9 hand-offs stay.

    # Calculation
    - The corridor's length less both hubs' arm starts (R + ring_run, last
      exit): over pair_max, the pair is skipped (stat `pairs skipped:
      long`).

    # Example
    37 / 784: 132 m apart, 12 m of corridor between their arm starts, so
    any pair_max over 12 draws the S.
    """,
)
BEND_R = Param(
    "bend_r",
    "float",
    100.0,
    0,
    2000,
    unit="m",
    help="smallest radius a corridor end bends at onto its entry (Q11)",
    doc="""
    # Meaning
    Each corridor end at a laid out hub bends off its street onto its
    entry's radial, so its lanes reach R + ring_run on their entry lanes
    and Q9 runs straight in. bend_r is how gentle that bend must be.

    # Calculation
    - P: on the entry's radial at R + ring_run, at the arm's lanes' center
      offset there (arm offset + entry offset, averaged over the arm's
      lines on that entry). Zip arms keep their street.
    - From the arm's start out in 5 m steps up to `reach` (half the
      corridor between the arm starts when its other end bends too), the
      first street point
      whose G1 clothoid from P (heading out the radial) has its smallest
      radius at bend_r or more; else the widest one (stat `bends under
      bend_r`). The street between is dropped.
    - Two bends that stop halfway with neither wide enough: one clothoid
      from P to P (stat `bends joined`).

    # Example
    100 m: 267's nw arm (15, 41), 15 m beside entry 3's radial at R +
    ring_run, bends from it back onto its street 85 m past its arm start
    (smallest radius 103 m). Over all bends the street resumes a median
    80 m past the arm start, at most 200 (reach).
    """,
)
PATHS_PARAMS = (REACH, INNER, BEND_R, PAIR_RUN, PAIR_MAX, rings.mark_param())
STOP_DOT = Param(
    "stop_dot",
    "float",
    2.5,
    0.5,
    10,
    unit="m",
    help="radius of the white dot on each line at a corridor stop (final panel)",
    doc="""
    # Meaning
    In the final panel a stop between hubs is a white dot on each line that
    serves it; only hubs with a transfer get bars. A hub with one bar
    gets a dot per line on it.

    # Calculation
    - One dot per line serving the stop whose drawn lane covers the stop's
      point on its corridor, at that line's offset.
    - Radius stop_dot m, bordered style.border m in the line's color
      darkened by style.darken, under the hubs' transfer arcs and bars.

    # Example
    2.5 m with style.width 10: a dot half the line's width.
    """,
)
MAP_PARAMS = (rings.EDGE, STOP_DOT)


class NoCut(Built):
    """Built with Q9's search reaching `reach` m, Q3's arm angles taken
    from given points and Q6's inner fillets shrunk by `shrinks`."""

    def __init__(
        self,
        scene: Scene,
        params: dict,
        tracks: dict[str, Track],
        reach: float,
        starts: dict[str, Xy],
        shrinks: tuple[float, ...],
        fars: dict[str, Xy],
    ) -> None:
        self.reach = reach
        self.starts = starts
        self.fars = fars
        self.shrinks = shrinks
        self.outer: dict[tuple[str, str], list[Seg]] = {}  # (line, arm) -> Q9 path
        self.paired: set[tuple[str, str]] = set()  # (line, arm) drawn by pair_s
        # Corridor -> its S's center track, line offsets and pair_run, on
        # the hub at the corridor's a end.
        self.pair: dict[str, tuple[Track, dict[str, float], float]] = {}
        super().__init__(scene, params, tracks, paths=True)

    def ring_block(
        self, cid: str, k: int, lines: list[str], sides: list[int]
    ) -> dict[tuple[str, str], list[Seg]]:
        out = super().ring_block(cid, k, lines, sides)
        self.outer |= out
        return out

    def ring_ribbon(
        self, cid: str, k: int, lines: list[str], block: bool = False
    ) -> dict[tuple[str, str], list[Seg]]:
        out = super().ring_ribbon(cid, k, lines, block)
        self.outer |= out
        return out

    def ring_join(self, line: str, cid: str, k: int) -> list[Seg]:
        self.outer[line, cid] = out = super().ring_join(line, cid, k)
        return out

    def ring_turn(self, line: str, cid: str, k: int) -> list[Seg]:
        self.outer[line, cid] = out = super().ring_turn(line, cid, k)
        return out

    def ring_shrinks(self) -> tuple[float, ...]:
        return self.shrinks

    def ring_arm_start(self, cid: str) -> Xy:
        return self.starts.get(cid) or super().ring_arm_start(cid)

    def ring_room(self, tr: Track) -> float:
        return min(self.reach, tr.length / 2)

    def ring_far(self, cid: str) -> Xy:
        return self.fars.get(cid) or super().ring_far(cid)


def last_exit(
    tr: Track, end: int, c: Xy, r: float, offsets: tuple[float, ...]
) -> float:
    """m from the track's end to 0.5 m past the last point where a lane at
    one of offsets (facing out from that end) is within r of c (0.5 m
    steps); 0 when none comes within r."""
    t = draw.flip(tr) if end else tr
    inside = [
        k / 2
        for k in range(int(t.length * 2))
        if any(math.dist(t.point(k / 2, o), c) < r for o in offsets)
    ]
    return min(inside[-1] + 0.5, t.length) if inside else 0.0


def length(pts: list[Xy]) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(pts))


def nearest(pts: list[Xy], p: Xy) -> tuple[float, float, Xy]:
    """Distance from p to the polyline, s along it and the point there."""
    best: tuple[float, float, Xy] = (math.inf, 0.0, pts[0])
    s0 = 0.0
    for a, b in pairwise(pts):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg = math.hypot(dx, dy)
        t = 0.0
        if seg:
            t = min(max(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg**2, 0), 1)
        q = (a[0] + t * dx, a[1] + t * dy)
        if math.dist(p, q) < best[0]:
            best = (math.dist(p, q), s0 + t * seg, q)
        s0 += seg
    return best


def street(
    pts: list[Xy], chain: list[Xy], c: Xy, r: float, tol: float
) -> tuple[list[Xy], Callable[[float], float]]:
    """pts (from the hub end) with the spoke replaced by the traced chain
    (junction out to past the disk) joined where the chain's last point
    falls on pts, from c when the chain starts r or more from c; and the
    map of s along the old line to the new."""
    _, old, p = nearest(pts, chain[-1])
    head = [*([c] if math.dist(chain[0], c) >= r else []), *chain[:-1], p]
    head = simplify(head, tol)
    new = length(head)
    s, tail = 0.0, []
    for a, b in pairwise(pts):
        s += math.dist(a, b)
        if s > old + 0.5:
            tail.append(b)
    return [*head, *tail], lambda x: x * new / old if x <= old else x + new - old


def streets(rg: Rings) -> tuple[Corridors, int]:
    """The corridors with each laid out hub's non-zip spokes replaced by
    the skeleton's traced lines inside the disk, spans moved along; and the
    count of arms kept as they were (no traced line ends within tol of
    theirs: the corridor starts at another node or was rebuilt by a zip)."""
    co = rg.arms.corridors
    sk = co.ordered.matched.skeleton
    run = rg.arms.params["ring_run"]
    ends: dict[str, dict[int, tuple[list[Xy], Xy, float]]] = {}
    kept = 0
    for node, b in rg.built.items():
        chains = sk.inner[node]
        for a in rg.arms.hubs[node].arms:
            if a.zip is not None:
                continue
            line = sk.edges[int(a.cid)].line
            line = line[::-1] if a.end else line
            d, k = min((nearest(line, ch[-1])[0], k) for k, ch in enumerate(chains))
            if d > co.tol:
                kept += 1
                continue
            ends.setdefault(a.cid, {})[a.end] = (chains[k], b.frame[0], b.ring.r + run)
    tracks, spans = dict(co.tracks), dict(co.spans)
    for cid, by_end in sorted(ends.items()):
        pts = list(co.tracks[cid].pts)
        maps: list[Callable[[float], float]] = []
        for end, (chain, c, r) in sorted(by_end.items()):
            line, f = street(pts[::-1] if end else pts, chain, c, r, co.tol)
            if end:
                t, pts = length(pts), line[::-1]
                n = length(pts)
                maps.append(lambda s, f=f, t=t, n=n: n - f(t - s))
            else:
                pts = line
                maps.append(f)
        tracks[cid] = draw.track(pts, co.radius[cid])

        def move(s: float, maps: list = maps) -> float:
            for f in maps:
                s = f(s)
            return s

        spans[cid] = {
            r: [(move(lo), move(hi)) for lo, hi in ivs]
            for r, ivs in co.spans[cid].items()
        }
    return replace(co, tracks=tracks, spans=spans), kept


def at_s(pts: list[Xy], s: float) -> tuple[Xy, Xy, int]:
    """The point s along the polyline, its segment's heading and the index
    of the first vertex past it."""
    for i, (a, b) in enumerate(pairwise(pts)):
        seg = math.dist(a, b)
        if s <= seg or i == len(pts) - 2:
            t = min(s / seg, 1.0) if seg else 0.0
            d = draw.unit(b[0] - a[0], b[1] - a[1])
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), d, i + 1
        s -= seg
    raise ValueError("empty polyline")


def clothoid(p: Xy, dp: Xy, q: Xy, dq: Xy) -> tuple[list[Xy], float] | None:
    """Points every ~2 m on the G1 clothoid from p heading dp to q heading
    dq, and its smallest radius; None if it loops (over 1.5x the chord)."""
    cl = Clothoid.G1Hermite(
        p[0], p[1], math.atan2(dp[1], dp[0]), q[0], q[1], math.atan2(dq[1], dq[0])
    )
    if cl.length > 1.5 * math.dist(p, q):
        return None
    k = max(abs(cl.KappaStart), abs(cl.KappaEnd))
    n = max(2, math.ceil(cl.length / 2))
    xs, ys = cl.SampleXY(n)
    return [p, *zip(xs[1:-1], ys[1:-1], strict=True), q], (1 / k if k else math.inf)


@dataclass
class Bend:
    """A corridor end's new head from its hub: the bar crossing B, the
    radial point P at R + ring_run, heading out dp."""

    b: Xy
    p: Xy
    dp: Xy
    core: Xy
    rr: float  # R + ring_run
    s: float = 0.0  # m along the old line (from the hub) where the street resumes
    head: list[Xy] = field(default_factory=list)  # B, P, curve, street point
    r: float = 0.0  # smallest radius of the curve
    capped: bool = False  # its search stopped halfway to the other hub's arm


def bend_ends(data: Rings, run: float) -> dict[End, Bend]:
    """Q11: each laid out hub's plain arm, the point its lanes' center
    must reach on its entry's radial so they arrive on their entry lanes."""
    out: dict[End, Bend] = {}
    for node, b in data.built.items():
        for a in data.arms.hubs[node].arms:
            if a.zip is not None or a.id not in b.ring.entry:
                continue
            k = b.ring.entry[a.id]
            own = [
                (sl, ln)
                for sl, ln in b.slots[a.id].items()
                if entry_of(b, ln, a.id) == k
            ]
            if not own:
                continue
            # Arm offset + entry offset is the same for every aligned line.
            c = sum(b.offset(a.id, sl) + b.ring_off[k, ln] for sl, ln in own) / len(own)
            out[a.cid, a.end] = Bend(
                b.world(ring.crossing(k, c, b.ring.d[k])),
                b.world(ring.crossing(k, c, b.ring.r + run)),
                neg(b.ring_in(k)),
                b.frame[0],
                b.ring.r + run,
            )
    return out


def fit_bend(pts: list[Xy], bend: Bend, lo: float, hi: float, r: float) -> None:
    """The bend from P to the street (pts from the hub) at the first s from
    lo to hi (5 m steps) whose clothoid stays at radius r or more; else
    the widest one."""
    s = lo
    while True:
        q, dq, _ = at_s(pts, s)
        fit = clothoid(bend.p, bend.dp, q, dq)
        if fit and fit[1] > bend.r:
            bend.s, bend.r, bend.head = s, fit[1], [bend.b, *fit[0]]
        if (fit and fit[1] >= r) or s >= hi:
            return
        s = min(s + 5.0, hi)


def bent(
    co: Corridors, ends: dict[End, Bend], starts: dict[End, float], r: float,
    reach: float,
) -> tuple[Corridors, Counter]:  # fmt: skip
    """The corridors with each bend end's street replaced by its bend;
    where a corridor's two bends would overlap, one clothoid from P to P
    replaces the street between. Spans move along."""
    tracks, spans = dict(co.tracks), dict(co.spans)
    stats: Counter = Counter()
    for cid in sorted({c for c, _ in ends}):
        pts = list(co.tracks[cid].pts)
        total = length(pts)
        here = {e: ends[cid, e] for e in (0, 1) if (cid, e) in ends}
        for e, bd in here.items():
            line = pts[::-1] if e else pts
            lo = starts[cid, e]
            far = starts.get((cid, 1 - e), 0.0)
            hi = max(lo, min(lo + reach, total - far - 1.0))
            if len(here) == 2:
                # Each bend gets half the corridor between the arm starts.
                half = max((total - lo - far) / 2, 0.0)
                if half < reach:
                    hi, bd.capped = lo + half, True
            fit_bend(line, bd, lo, hi, r)
        if len(here) == 2 and any(bd.capped and bd.r < r for bd in here.values()):
            a, b = here[0], here[1]
            fit = clothoid(a.p, a.dp, b.p, neg(b.dp))
            if fit is None:
                stats["skipped: loop"] += 1
                continue
            new = [a.b, *fit[0], b.b]
            tr = draw.track(new, co.radius[cid])
            offs = tuple(co.offset(cid, rt) for rt in co.slots[cid])
            ins = [last_exit(tr, e, x.core, x.rr, offs) for e, x in ((0, a), (1, b))]
            if sum(ins) > tr.length - 1.0:
                stats["skipped: zones overlap"] += 1
                continue
            n = length(new)
            stats["joined"] += 1
            stats["under bend_r"] += fit[1] < r
            tracks[cid] = tr
            spans[cid] = {
                rt: [(lo * n / total, hi * n / total) for lo, hi in ivs]
                for rt, ivs in co.spans[cid].items()
            }
            continue
        maps: list[Callable[[float], float]] = []
        for e, bd in sorted(here.items()):
            if not bd.head:
                stats["skipped: loop"] += 1
                continue
            stats["bent"] += 1
            stats["under bend_r"] += bd.r < r
            line = pts[::-1] if e else pts
            old = length(line)
            _, _, i = at_s(line, bd.s)
            new = [*bd.head, *line[i:]]
            hn, sq = length(bd.head), bd.s
            if e:
                pts = new[::-1]
                maps.append(
                    lambda s, sq=sq, hn=hn, t=old: (
                        s if t - s >= sq else t + hn - sq - (t - s) * hn / sq
                    )
                )
            else:
                pts = new
                maps.append(
                    lambda s, sq=sq, hn=hn: s * hn / sq if s <= sq else s + hn - sq
                )
        tracks[cid] = draw.track(pts, co.radius[cid])

        def move(s: float, maps: list = maps) -> float:
            for f in maps:
                s = f(s)
            return s

        spans[cid] = {
            rt: [(move(lo), move(hi)) for lo, hi in ivs]
            for rt, ivs in co.spans[cid].items()
        }
    return replace(co, tracks=tracks, spans=spans), stats


def shrinks_of(style: dict, inner: float) -> tuple[float, ...]:
    """m off the inner fillet radii Q6 tries: 0, 5, ... up to corner -
    inner."""
    top = style["corner"] - inner
    return tuple(5.0 * k for k in range(int(top // 5) + 1)) or (0.0,)


def radii(rg: Rings, shrinks: tuple[float, ...]) -> dict[int, float]:
    """Each laid out hub's R by Q6 with the inner fillets shrunk."""
    return {
        n: ring.layout(replace(b.ring_h, shrinks=shrinks)).r
        for n, b in rg.built.items()
    }


def arms_inward(
    rg: Rings,
    radius: dict[int, float],
    co: Corridors | None = None,
) -> tuple[Arms, dict[int, dict[str, Xy]], dict[int, list[str]], int]:
    """hub_rings' arms on `streets` (or on co), with each laid out hub's
    arms starting where their lanes leave radius + ring_run from its core;
    each arm's old start point by node, the arms with under 1 m of corridor
    left past that by node, and the count of spokes kept."""
    co, kept = streets(rg) if co is None else (co, 0)
    arms = replace(rg.arms, corridors=co)
    run = arms.params["ring_run"]
    entry = dict(arms.entry)
    s_in: dict[End, float] = {}
    for node, b in rg.built.items():
        c, r = b.frame[0], radius[node] + run
        for a in arms.hubs[node].arms:
            e = (a.cid, a.end)
            tr = co.tracks[a.cid]
            s_in[e] = entry[e] = last_exit(tr, a.end, c, r, rings.arm_offsets(co, a))
    hubs, tracks, starts, short = {}, {}, {}, {}
    for node, x in arms.hubs.items():
        if node not in rg.built:
            hubs[node], tracks[node] = x, arms.tracks[node]
            continue
        new, tracks[node], starts[node] = [], {}, {}
        for a in x.arms:
            starts[node][a.id] = arms.tracks[node][a.id].point(0, 0)
            tr = co.tracks[a.cid]
            s = s_in[a.cid, a.end]
            far = entry.get((a.cid, 1 - a.end), 0.0)
            if tr.length - far - s < 1.0:
                short.setdefault(node, []).append(a.id)
            e = max(tr.length - far, s + 1.0)
            new.append(replace(a, s=s))
            tracks[node][a.id] = draw.part(
                draw.flip(tr) if a.end else tr, s, min(e, tr.length)
            )
        hubs[node] = replace(x, arms=new)
    arms = replace(arms, hubs=hubs, tracks=tracks, entry=entry)
    return arms, starts, short, kept


def entry_of(b: NoCut, line: str, aid: str) -> int:
    """The entry the line's path on arm aid uses (its bar's if it ends)."""
    rg = b.ring
    if aid in ring.ends(b.ring_h).get(line, ()):
        return rg.stops.get(line, rg.entry[aid])
    return rg.entry[aid]


def pair_track(
    a: NoCut, ka: int, oa: float, b: NoCut, kb: int, ob: float, half: float, run: float
) -> Track | None:
    """The center track from a's bar chord at offset oa on entry ka, out
    pair_run, by an arc-line-arc to pair_run outside b's bar on entry kb
    and in to it; where only a cubic fits, one clothoid bar to bar; None
    if that loops too."""
    xa = a.world(ring.crossing(ka, oa, a.ring.d[ka]))
    ya = a.world(ring.crossing(ka, oa, a.ring.d[ka] + run))
    xb = b.world(ring.crossing(kb, ob, b.ring.d[kb]))
    yb = b.world(ring.crossing(kb, ob, b.ring.d[kb] + run))
    da, db = neg(a.ring_in(ka)), b.ring_in(kb)
    rmax, rmin = 1000.0, half + a.params["swap_r"]
    while True:
        segs, cubic = ring_connector(ya, da, yb, db, rmax, rmin, 60)
        if cubic:
            fit = clothoid(xa, da, xb, db)
            return draw.track(fit[0], 0.0) if fit else None
        r = max((g[2] for g in segs), default=0.0)
        mid = [g for g in segs if g[2] == 0]
        if r == 0 or not mid:
            return draw.track([xa, xb], 0.0)
        t1, t2 = mid[0][0], mid[0][1]
        if math.dist(t1, t2) > 1e-3 or r * 0.9 < rmin:
            break
        rmax = r * 0.9  # two arcs touching: smaller, so a straight lies between
    dm = draw.unit(t2[0] - t1[0], t2[1] - t1[1])
    pts = [xa]
    for p, d, q, e in ((ya, da, t1, dm), (t2, dm, yb, db)):
        if abs(draw.turn(d, e)) > 1e-6:
            pts.append(meet((p, d), (q, e)))
    return draw.track([*pts, xb], [0.0, *[r] * (len(pts) - 1), 0.0], share=False)


def swap_outer(
    segs: list[Seg], old: list[Seg], new: list[Seg], head: bool
) -> list[Seg]:
    """segs with its first (head) or last run of old replaced by new."""
    n = len(old)
    if head:
        assert segs[:n] == old
        return new + segs[n:]
    assert segs[len(segs) - n :] == draw.reverse(old)
    return segs[: len(segs) - n] + draw.reverse(new)


def set_outer(b: NoCut, line: str, aid: str, new: list[Seg]) -> None:
    """Replace the line's Q9 path on arm aid by new in every hub path."""
    old, e = b.outer[line, aid], (aid, 0)
    for key, segs in list(b.hand.items()):
        ln, e1, e2 = key
        if ln != line:
            continue
        if e1 == e:
            segs = swap_outer(segs, old, new, True)
        if e2 == e:
            segs = swap_outer(segs, old, new, False)
        b.hand[key] = segs
    if (line, e) in b.hand_end:
        b.hand_end[line, e] = new
    b.cut.pop((line, e), None)
    b.paired.add((line, aid))


def pair_s(data: Rings, run: float, longest: float) -> Counter:
    """Each corridor joining plain arms of two laid out hubs drawn as one S
    per line, bar to bar (PAIR_RUN); counts of pairs drawn and skipped."""
    co = data.arms.corridors
    ends: dict[End, tuple[NoCut, str]] = {}
    for node, b in data.built.items():
        for a in data.arms.hubs[node].arms:
            if a.zip is None:
                ends[a.cid, a.end] = (b, a.id)
    out: Counter = Counter()
    for cid in co.tracks:
        if (cid, 0) not in ends or (cid, 1) not in ends:
            continue
        (a, aid), (b, bid) = ends[cid, 0], ends[cid, 1]
        if a is b:
            out["skipped: one hub"] += 1
            continue
        lines = [ln for _, ln in sorted(a.slots[aid].items())]
        if set(lines) != set(b.slots[bid].values()):
            out["skipped: line not through"] += 1
            continue
        if any((ln, aid) not in a.outer or (ln, bid) not in b.outer for ln in lines):
            out["skipped: line not through"] += 1
            continue
        kas = {entry_of(a, ln, aid) for ln in lines}
        kbs = {entry_of(b, ln, bid) for ln in lines}
        if len(kas) > 1 or len(kbs) > 1:
            out["skipped: two entries"] += 1
            continue
        ka, kb = kas.pop(), kbs.pop()
        oa = sum(a.ring_off[ka, ln] for ln in lines) / len(lines)
        ob = sum(b.ring_off[kb, ln] for ln in lines) / len(lines)
        # Left of the track (a outward to b inward) at both ends.
        lefts = [(oa - a.ring_off[ka, ln], b.ring_off[kb, ln] - ob) for ln in lines]
        if any(abs(u - v) > 0.5 for u, v in lefts):
            out["skipped: order"] += 1
            continue
        gap = co.tracks[cid].length - sum(data.arms.entry[cid, k] for k in (0, 1))
        if gap > longest:
            out["skipped: long"] += 1
            continue
        half = (len(lines) - 1) / 2 * a.pitch
        tr = pair_track(a, ka, oa, b, kb, ob, half, run)
        if tr is None:
            out["skipped: cubic"] += 1
            continue
        m = tr.length / 2
        for ln, (o, _) in zip(lines, lefts, strict=True):
            set_outer(a, ln, aid, draw.reverse(draw.lane(tr, o, 0, m)))
            set_outer(b, ln, bid, draw.lane(tr, o, m, tr.length))
        a.pair[cid] = (
            tr,
            {ln: o for ln, (o, _) in zip(lines, lefts, strict=True)},
            run,
        )
        out["drawn"] += 1
    return out


def build_paths(
    hub_rings: Rings, raw: Raw, reach: float, inner: float, bend_r: float
) -> tuple[Rings, list[Issue], int, Counter]:
    """Q1-Q10 on the streets, then again with the corridor ends bent onto
    the entries found (Q11) and those entries kept."""
    shrinks = shrinks_of(hub_rings.arms.params, inner)
    radius = radii(hub_rings, shrinks)
    first, _, kept = build_once(hub_rings, raw, reach, shrinks, radius, None, {})
    fars = {
        n: {cid: b.ring_far(cid) for cid in b.ring_h.arms}
        for n, b in first.built.items()
    }
    run = hub_rings.arms.params["ring_run"]
    co, bends = bent(
        first.arms.corridors, bend_ends(first, run), first.arms.entry, bend_r, reach
    )
    data, issues, _ = build_once(hub_rings, raw, reach, shrinks, radius, co, fars)
    return data, issues, kept, bends


def build_once(
    hub_rings: Rings,
    raw: Raw,
    reach: float,
    shrinks: tuple[float, ...],
    radius: dict[int, float],
    co: Corridors | None,
    fars: dict[int, dict[str, Xy]],
) -> tuple[Rings, list[Issue], int]:
    arms, starts, short, kept = arms_inward(hub_rings, radius, co)
    arms = replace(arms, hubs={n: arms.hubs[n] for n in hub_rings.built})

    def make(sc: Scene, params: dict, tracks: dict[str, Track], _: bool) -> Built:
        node = int(sc.id[1:])
        if node in short:
            raise ValueError(
                f"arms {', '.join(short[node])}: no corridor past R + ring_run"
            )
        return NoCut(
            sc, params, tracks, reach, starts[node], shrinks, fars.get(node, {})
        )

    data, issues = rings.build_rings(arms, raw, True, make, reach + 1)
    return data, [i for i in issues if OUTSIDE not in i.text], kept


def starts_of(data: Rings) -> list[float]:
    """m past its arm start (R + ring_run) where each non-zip arm lane's hub
    path leaves it."""
    out = []
    for node, b in data.built.items():
        zipped = {a.id for a in data.arms.hubs[node].arms if a.zip is not None}
        out += [s for (_, (aid, _)), s in b.cut.items() if aid not in zipped]
    return out


def circles_svg(data: Rings, names: dict[str, str]) -> list[str]:
    """Each stop circle (dashed) and each failed hub's disk."""
    sk = data.arms.corridors.ordered.matched.skeleton
    out = [
        f'<g fill="#000" fill-opacity="0" stroke-width="1.5" stroke-dasharray="{DASH}">'
    ]
    for node, b in sorted(data.built.items()):
        (cx, cy), _, _ = b.frame
        tip = escape(rings.hub_tip(data.arms, node, names) + f"; R {b.ring.r:g} m")
        out.append(
            f'<circle data-id="h:{node}" data-tip="{tip}" stroke="{RING_COLOR}"'
            f' cx="{cx:.1f}" cy="{cy:.1f}" r="{b.ring.r:g}"/>'
        )
    for node in sorted(set(sk.hubs) - set(data.built)):
        h = sk.hubs[node]
        out.append(
            f'<circle data-id="h:{node}" stroke="{FAILED_COLOR}"'
            f' cx="{h.xy[0]:.1f}" cy="{h.xy[1]:.1f}" r="{h.r:.1f}"/>'
        )
    out.append("</g>")
    return out


def circle_issues(m: RingMap, names: dict[str, str]) -> list[Issue]:
    """A corridor lane passing inside a hub's stop circle, once per lane,
    hub."""
    co = m.corridors
    circles = [(n, b.frame[0], b.ring.r) for n, b in sorted(m.paths.built.items())]
    out = []
    for cid, by_route in sorted(m.lanes.items()):
        tr = co.tracks[cid]
        for r, spans in sorted(by_route.items()):
            o = co.offset(cid, r)
            seen: set[int] = set()
            for lo, hi in spans:
                k = max(1, math.ceil((hi - lo) / STEP))
                for i in range(k + 1):
                    p = tr.point(lo + (hi - lo) * i / k, o)
                    for node, c, rr in circles:
                        if node in seen or math.dist(p, c) >= rr:
                            continue
                        seen.add(node)
                        out.append(
                            Issue("circle", f"edge {cid}: {names.get(r, r)} runs"
                                  f" {rr - math.dist(p, c):.0f} m inside hub {node}'s"
                                  " stop circle", f"r:{r}", bounds([p, c]))
                        )  # fmt: skip
    return out


def cut_issues(data: Rings, names: dict[str, str]) -> list[Issue]:
    """A cut tick (where a line leaves its arm lane) less than R + ring_run
    from its hub's core center, 0.5 m slack."""
    run = data.arms.params["ring_run"]
    out = []
    for node, b in sorted(data.built.items()):
        c, rr = b.frame[0], b.ring.r + run
        for (ln, (cid, _)), s in sorted(b.cut.items()):
            p = b.tracks[cid].point(s, b.offset(cid, b.lane[ln, cid].slot))
            if math.dist(p, c) < rr - 0.5:
                out.append(
                    Issue("cut", f"hub {node}: {names.get(ln, ln)} leaves {cid}"
                          f" {rr - math.dist(p, c):.0f} m inside R + ring_run",
                          f"h:{node}", bounds([p, c]))
                )  # fmt: skip
    return out


def paths_keys() -> dict[str, list[Key]]:
    return {
        "nocut_paths": [
            route_key(
                "its track inside the hub, from where it leaves its arm lane,"
                " with a white casing; stopping lines over the others"
            ),
            Key(
                line_swatch(rings.CUT_COLOR, 1),
                "cut",
                "where a line leaves its arm lane",
            ),
            *circle_keys(),
            Key(line_swatch("#999", 1, opacity=0.5), "skeleton edge"),
        ]
    }


def circle_keys() -> list[Key]:
    return [
        Key(
            line_swatch(RING_COLOR, 1.5, "4 3"),
            "stop circle",
            "radius R from Q6, around the core center; no disk",
        ),
        Key(
            line_swatch(FAILED_COLOR, 1.5, "4 3"),
            "failed hub",
            "its skeleton disk; extraction, its frame or its layout raised",
        ),
    ]


def map_keys() -> dict[str, list[Key]]:
    return {
        "nocut_map": [
            route_key(
                "its corridor lanes, run inward until its hub path leaves"
                " them; with a white casing"
            ),
            Key(
                '<line x1="2" y1="7" x2="20" y2="7" stroke="#c0392b" stroke-width="6"'
                ' stroke-linecap="round"/>',
                "route end",
                "a lane end no hub carries: round, or flat at the raster's side",
            ),
            Key(
                line_swatch("#888", 4),
                "bar and transfer",
                "white bars over the stopping lanes, joined by arcs of the circle",
            ),
            *circle_keys(),
            Key(line_swatch("#999", 1, opacity=0.5), "skeleton edge"),
        ],
        "final": [
            route_key("its lanes and hub paths, as nocut_map; tip: the line"),
            Key(
                line_swatch("#888", 4),
                "hub bar and transfer",
                "a hub with a transfer (one bar: a stop dot per line); tip: the"
                " hub's stops and the lines on it",
            ),
            Key(
                dot_swatch("#fff", darker("#c0392b", 0.1), 1, 3),
                "stop",
                "a stop between hubs, a dot on each line serving it; tip: its"
                " name and lines",
            ),
        ],
    }


def hub_bar_tip(data: Rings, names: dict[str, str]) -> rings.BarTip:
    """A bar's tip: its hub's stops by distance from the center, then the
    lines on the bar."""

    def tip(node: int, pl: Placed) -> str:
        x = data.arms.hubs[node]
        stops = list(dict.fromkeys(names.get(s, s) for _, s in x.inside))
        lines = dict.fromkeys(line.name for sl in pl.slots for line, _ in sl.lines)
        return f"{' / '.join(stops) or x.name}: {', '.join(lines)}"

    return tip


def stop_dots(
    m: RingMap, raw: Raw, stop_names: dict[str, str], names: dict[str, str],
    color: dict[str, str], r: float, style: dict,
) -> tuple[list[str], int]:  # fmt: skip
    """A white dot, bordered in the line's darker color, on each drawn lane
    at each stop outside the hubs (pair groups once), and the count of such
    stops with no drawn lane there. On a hub pair's S, a stop keeps its
    share of the corridor between the arm starts along the S between its
    radial runs."""
    co = m.corridors
    matched = co.ordered.matched
    entry = m.paths.arms.entry
    pairs = {cid: v for b in m.paths.built.values() for cid, v in b.pair.items()}
    hub_stops = {s for node in m.paths.built for _, s in m.paths.arms.hubs[node].inside}
    serves: dict[str, set[str]] = {}
    for p in raw.patterns:
        for s in p.stop_ids:
            serves.setdefault(s, set()).add(p.route_id)
    group = {s: ids for ids, _ in matched.groups for s in ids}
    out = [f'<g fill="#fff" stroke-width="{style["border"]:g}">']
    seen: set[tuple[str, ...]] = set()
    bare = 0
    for sid, snap in sorted(matched.stops.items()):
        ids = group.get(sid, (sid,))
        if ids in seen or hub_stops.intersection(ids):
            continue
        seen.add(ids)
        cid = str(snap.edge)
        tr = co.tracks.get(cid)
        routes = {rt for s in ids for rt in serves.get(s, ())}
        dots: list[tuple[str, Xy]] = []
        if tr is not None:
            s = min(nearest(list(tr.pts), snap.xy)[1], tr.length)
            spans = m.lanes.get(cid, {})
            dots = [
                (rt, tr.point(s, co.offset(cid, rt)))
                for rt in co.slots[cid]
                if rt in routes and any(lo <= s <= hi for lo, hi in spans.get(rt, []))
            ]
            if not dots and cid in pairs:
                st, offs, run = pairs[cid]
                e0, e1 = entry[cid, 0], tr.length - entry[cid, 1]
                f = min(max((s - e0) / (e1 - e0), 0.0), 1.0)
                u = run + f * (st.length - 2 * run)
                dots = [
                    (rt, st.point(u, offs[rt]))
                    for rt in co.slots[cid]
                    if rt in routes and rt in offs
                ]
        if not dots:
            bare += 1
            continue
        lines = ", ".join(names.get(rt, rt) for rt, _ in dots)
        stops = " / ".join(f"{stop_names.get(i, i)} ({i})" for i in ids)
        tip = escape(f"{stops}: {lines}")
        for rt, (x, y) in dots:
            out.append(
                f'<circle data-id="s:{escape(ids[0])}" data-tip="{tip}"'
                f' cx="{x:.1f}" cy="{y:.1f}" r="{r:g}"'
                f' stroke="{darker(color[rt], style["darken"])}"/>'
            )
    out.append("</g>")
    return out, bare


def run_paths(params: dict, raw: Raw, hub_rings: Rings, style: Styled) -> Result:
    ms, lap = laps()
    data, issues, kept, bends = build_paths(
        hub_rings, raw, params["reach"], params["inner"], params["bend_r"]
    )
    paired = pair_s(data, params["pair_run"], params["pair_max"])
    # Q9's cubic joins on lines a pair S replaced
    stale = {
        f"h{n}: {ln}: {aid} joins entry"
        for n, b in data.built.items()
        for ln, aid in b.paired
    }
    issues = [i for i in issues if not i.text.startswith(tuple(stale))]
    names = {p.route_id: p.name for p in raw.patterns}
    issues += cut_issues(data, names)
    lap("build")
    sk = data.arms.corridors.ordered.matched.skeleton
    svg = rings.hubs_parts(data.built, style.params, [skeleton_layer(sk, 1.0, 0.5)])
    parts = [
        svg,
        *rings.cuts_svg(data.built, params["mark"]),
        *circles_svg(data, names),
    ]
    lap("draw")
    starts = starts_of(data) or [0.0]
    stats = {
        "drawn": len(data.built),
        "failed": len(data.failed),
        "hub paths": sum(len(rings.hub_segs(b)) for b in data.built.values()),
        "transfers": sum(len(b.placed) for b in data.built.values()),
        "ring issues": sum(i.kind == "ring" for i in issues),
        "spokes kept": kept,
        "lane starts": len(starts),
        "start median m": round(statistics.median(starts)),
        **{f"pairs {k}": v for k, v in sorted(paired.items())},
        **{f"bends {k}": v for k, v in sorted(bends.items())},
        "start max m": round(max(starts)),
        f"starts over {FAR:g} m": sum(s > FAR for s in starts),
    } | ms
    panel = {"nocut_paths": "".join(parts)}
    return Result(panel, stats, issues, data, key=paths_keys())


def run_map(
    params: dict, feed: Feed, raw: Raw, nocut_paths: Rings, style: Styled
) -> Result:
    ms, lap = laps()
    data, issues = rings.build_map(nocut_paths)
    # Lanes a hub pair's S replaces.
    for node, b in nocut_paths.built.items():
        cids = {a.id: a.cid for a in nocut_paths.arms.hubs[node].arms}
        for ln, aid in b.paired:
            data.lanes[cids[aid]].pop(ln, None)
    names = {p.route_id: p.name for p in raw.patterns}
    issues += circle_issues(data, names)
    lap("build")
    color = colors(sorted(names))
    co = data.corridors
    sk = co.ordered.matched.skeleton
    lanes, _, broken = lines_layer(
        co, data.lanes, {}, {}, set(data.cut), names, color, style.params,
        params["edge"],
    )  # fmt: skip
    for cid, r, lo, hi in broken:
        tr = co.tracks[cid]
        issues.append(
            Issue("lane", f"edge {cid}: {names[r]} s {lo:.0f} to {hi:.0f} ends inside"
                  " a collapsed corner", f"r:{r}",
                  bounds([tr.frame(lo)[0], tr.frame(hi)[0]]))
        )  # fmt: skip
    svg = rings.hubs_parts(
        nocut_paths.built, style.params, [skeleton_layer(sk, 1.0, 0.3), *lanes]
    )
    parts = [svg, *circles_svg(nocut_paths, names)]
    stop_names = {s: feed.stops[s].name for s in raw.stops}
    dots, bare = stop_dots(
        data, raw, stop_names, names, color, params["stop_dot"], style.params
    )
    bar_tip = hub_bar_tip(nocut_paths, stop_names)
    final = rings.hubs_parts(
        nocut_paths.built, style.params, lanes, bar_tip, dots, params["stop_dot"]
    )
    lap("draw")
    counts = Counter(i.kind for i in issues)
    stats = {
        "hubs drawn": len(nocut_paths.built),
        "lanes cut at hubs": len(data.cut),
        "max seam m": round(data.seam, 3),
        **{f"{k} issues": counts[k] for k in ("room", "seam", "lane", "circle")},
        "stop dots": len(dots) - 2,
        "hubs as stop dots": sum(
            len(b.placed) == 1 and len(b.placed[0].slots) == 1
            for b in nocut_paths.built.values()
        ),
        "stops off drawn lanes": bare,
    } | ms
    panels = {"nocut_map": "".join(parts), "final": final}
    return Result(panels, stats, issues, data, key=map_keys())


PATHS = Stage(
    "nocut_paths", PATHS_PARAMS, ("raw", "hub_rings", "style"), run_paths, __doc__
)
MAP = Stage(
    "nocut_map",
    MAP_PARAMS,
    ("feed", "raw", "nocut_paths", "style"),
    run_map,
    __doc__,
)
