"""Stage `pairs`: opposite-direction stop pairs of each route, by stop spacing.

Per route, the busiest pattern of direction 0 (A) and of direction 1 (B,
reversed) are located in order on A's line: s is the distance along, off the
signed distance across. A monotone one-to-one alignment then matches A[i]
with B[j] when

- along: |s_a - s_b| <= min(k x gap, pair), where gap is the smaller of the
  two stops' gaps to their next stop toward each other
- across: |off_a - off_b| <= across

A stop id both directions use is an anchor: it matches itself and is not a
pair. Pairs from all routes are merged. A stop in several pairs is shared when
its partners are all within twin of each other (one stop across from two
nearby ones) and keeps every pair; otherwise it is a conflict and loses them
all. A route with one direction is skipped.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps.geo import Xy, bounds, locate
from sandbox.maps.params import Param
from sandbox.maps.raw import Pattern, Raw, path_d
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

PARAMS = (
    Param(
        "pair",
        "float",
        40.0,
        0,
        1000,
        unit="m",
        ground=True,
        help="most along distance",
        doc="""
        # Meaning
        The hard cap on how far apart along the street two stops of a pair may
        be, whatever the stop spacing.

        # Calculation
        - Both stops are projected onto A's line (see slack): s is the
          distance along it. along = |s_a - s_b|.
        - The along limit is min(k x gap, pair) (see k). A pair needs
          along <= limit.
        - Rejects: an A stop left unmatched gets a dashed link to its nearest
          unmatched B stop only when they are within pair m in a straight
          line. Its reason is `pair` when along is within k x gap but over
          pair; on a straight street along <= straight-line distance, so a
          `pair` reject only shows where the line bends between the stops.
        - The scatter's along axis is drawn to 1.5 x pair, with pair marked.

        # Example
        A stop at s = 1000 whose gaps toward the B stop are both 200 m:
        k x gap = 150, so pair = 52 is the limit. A B stop at s = 1040
        (along 40) can pair; one at s = 1060 (along 60) cannot.
        """,
    ),
    Param(
        "across",
        "float",
        30.0,
        0,
        1000,
        unit="m",
        ground=True,
        help="most across distance",
        doc="""
        # Meaning
        How far apart across the street two stops of a pair may be: rules out
        a stop on a parallel street one block over.

        # Calculation
        - off is a stop's signed distance to its foot on A's line: negative on
          the left of A's travel direction, positive on the right (y down).
        - A pair needs |off_a - off_b| <= across. Only the difference counts,
          so two stops on the same side are fine if both are close.
        - It is checked first: a reject over it gets reason `across`.
        - The scatter's across axis is drawn to 1.5 x across, with across
          marked.

        # Example
        A stop 8 m left of A's line (off -8) and a B stop 9 m right (off +9):
        across 17 m, within 30. A B stop on a parallel street 80 m right
        (off +80): across 88 m, an `across` reject.
        """,
    ),
    Param(
        "k",
        "float",
        0.75,
        0,
        10,
        help="along limit as a share of the gap to the next stop toward the partner",
        doc="""
        # Meaning
        Scales the along limit with stop spacing: where stops are close, a
        pair must line up more tightly, so a stop does not pair with its
        partner's neighbor.

        # Calculation
        - Each placed stop has prev and next: the distance along A's line to
          the previous and next stop of its own direction (inf at the ends).
          B's stops are reversed first, so prev and next run in A's direction.
        - gap = the smaller of the two stops' gaps toward each other: if the B
          stop is ahead (s_b >= s_a), min(a.next, b.prev), else
          min(a.prev, b.next).
        - limit = min(k x gap, pair); a pair needs along <= limit.
        - A reject with along over k x gap gets reason `gap`.

        # Example
        A stop at s = 400 with its next A stop at 460 (a.next = 60). B stop at
        430, its previous B stop at 250 (b.prev = 180). gap = min(60, 180) = 60,
        limit = min(0.75 x 60, 52) = 45. along = 30 passes. With k = 0.4 the
        limit is 24 and the same stops are a `gap` reject.
        """,
    ),
    Param(
        "skip",
        "float",
        0.5,
        0,
        10,
        help="cost of skipping a stop; a match costs along / limit, at most 1",
        doc="""
        # Meaning
        How willing the alignment is to leave a stop unpaired instead of
        accepting a loose match. Higher pairs more, lower pairs only tight
        matches.

        # Calculation
        - A route's A stops and reversed B stops are aligned in order by
          dynamic programming (no crossing pairs, each stop used once), with
          the lowest total cost.
        - Leaving a stop (A or B) unmatched costs skip.
        - Matching two stops that pass both limits costs along / limit, from
          0 (same position) to 1 (at the limit). An anchor (same stop id in
          both directions) matches itself for 0 and is not a pair.
        - A match replaces two skips, so it wins locally when
          along / limit < 2 x skip. At skip >= 0.5 every allowed match beats
          skipping both stops; below it, loose matches are dropped.
        - An A stop left out although its nearest B stop passes both limits
          is a reject with reason `order`: crossing another pair, or cheaper
          to skip.

        # Example
        A match with along 30 and limit 45 costs 0.67. At skip 0.5 skipping
        both costs 1.0, so they pair. At skip 0.25 skipping both costs 0.5,
        less than 0.67, so they stay unpaired and show as an `order` reject.
        """,
    ),
    Param(
        "slack",
        "float",
        10.0,
        0,
        1000,
        unit="m",
        ground=True,
        help="a stop takes the first segment within this of its nearest one",
        doc="""
        # Meaning
        Where on A's line each stop is placed when the line passes near it
        more than once (loops, out-and-back legs, one-way pairs): prefer the
        earlier pass, so stops stay in order.

        # Calculation
        - Stops are placed in sequence. For each stop, segments from the
          previous stop's segment to the end are searched; best = the
          shortest distance from the stop to any of them.
        - The stop takes the first of those segments within best + slack,
          at its foot (nearest point) on it. s = line length to the foot,
          off = signed distance to it.
        - A stop never goes back to a segment before the previous stop's.

        # Example
        A line runs out on segment 10 and back on segment 40. A stop is 5 m
        from segment 10 and 3 m from segment 40: best = 3. At slack 10 the
        first within 13 m is segment 10, the outbound pass. At slack 0 it takes
        segment 40, and every later stop must be at or after segment 40.
        """,
    ),
    Param(
        "twin",
        "float",
        20.0,
        0,
        1000,
        unit="m",
        ground=True,
        help="most distance between the partners of a stop in several pairs",
        doc="""
        # Meaning
        When routes pair one stop with different partners, whether that is
        fine (the partners are nearby stops on the same side, one per route)
        or a real conflict.

        # Calculation
        - After every route is paired, pairs are merged across routes. A stop
          in more than one distinct pair has several partners.
        - If every two of its partners are within twin m in a straight line,
          the stop is shared: all its pairs are kept, with no issue. The
          stats count shared stops.
        - Otherwise every pair containing it is dropped and shown as a
          `conflict` reject, with one issue row per contested stop naming
          each route's partner and the largest distance between partners.

        # Example
        Stop 6 Melnea Cass Blvd @ Harrison Ave pairs with 10101 (route 1) and
        11792 (route 47), 15 m apart: shared at twin 20. At Ruggles, 17870
        pairs with 17863 (route 19) and 17866 (route 8), 43 m apart: a
        conflict at twin 20, shared at twin 45.
        """,
    ),
    Param(
        "line",
        "float",
        4.0,
        0,
        100,
        unit="m",
        help="pattern stroke width",
        doc="""
        # Meaning
        Drawing only: stroke width of the patterns in the pairs panel, gray
        for all and blue (A) / orange (B) for the selected route.

        # Calculation
        SVG stroke-width in m, scaling with zoom.

        # Example
        4 m at 2 m/px is 2 px on the phone.
        """,
    ),
    Param(
        "dot",
        "float",
        4.0,
        0,
        100,
        unit="m",
        help="stop dot radius",
        doc="""
        # Meaning
        Drawing only: radius of the A (blue), B (orange) and anchor (white,
        purple ring) stop dots of the selected route.

        # Calculation
        SVG r in m, scaling with zoom. A and B dots get a white border of
        dot / 3, anchors a purple ring of dot / 2.

        # Example
        4 m at 2 m/px is a 4 px wide dot on the phone.
        """,
    ),
    Param(
        "link",
        "float",
        2.0,
        0,
        50,
        unit="m",
        help="pair and reject stroke width",
        doc="""
        # Meaning
        Drawing only: width of the pair links (green) and dashed reject links,
        colored by reason.

        # Calculation
        SVG stroke-width in m. Reject dashes are 3 x link on, 2 x link off.
        The gray ticks from each stop to its foot on A's line are link / 2.

        # Example
        2 m at 2 m/px is a 1 px link with 3 px dashes, and a 0.5 px tick.
        """,
    ),
)

GRAY = "#888"
A_COLOR = "#1f6fd1"
B_COLOR = "#f08c00"
PAIR_COLOR = "#2a9d3a"
ANCHOR_COLOR = "#8e44ad"
REASONS = {
    "across": "#d62728",
    "gap": "#8c564b",
    "pair": "#e377c2",
    "order": "#17becf",
    "conflict": "#111",
}


@dataclass
class Placed:
    stop: str
    s: float
    off: float
    foot: Xy
    prev: float = math.inf  # gap along to the previous stop, inf at the end
    next: float = math.inf


@dataclass(frozen=True)
class Link:
    """A matched pair (reason ""), or an A stop and its nearest unmatched B
    stop with why they did not match."""

    a: str
    b: str
    route_id: str
    along: float
    across: float
    lim: float  # along limit, min(k x gap, pair)
    reason: str

    @property
    def key(self) -> frozenset[str]:
        return frozenset((self.a, self.b))

    @property
    def id(self) -> str:
        if self.reason:
            return f"rj:{self.route_id}:{self.a}|{self.b}"
        return "pr:" + "|".join(sorted((self.a, self.b)))


@dataclass
class RoutePairs:
    route_id: str
    a: Pattern
    b: Pattern
    A: list[Placed]
    B: list[Placed]  # b's stops reversed
    links: list[Link]
    anchors: set[str]


@dataclass(frozen=True)
class Pairs:
    routes: tuple[RoutePairs, ...]
    skipped: tuple[str, ...]  # route ids with one direction
    pairs: frozenset[frozenset[str]]
    shared: frozenset[str]  # stops kept in several pairs, partners within twin
    contested: tuple[str, ...]  # stops whose pairs were dropped as conflicts


def place(
    line: Sequence[Xy], stops: Sequence[str], stop_xy: dict[str, Xy], slack: float
) -> list[Placed]:
    """Stops located in order on line, with their gaps along."""
    cum = [0.0]
    for p, q in pairwise(line):
        cum.append(cum[-1] + math.dist(p, q))
    out = []
    for stop, (k, q) in zip(
        stops, locate(line, [stop_xy[s] for s in stops], slack), strict=True
    ):
        (ax, ay), (bx, by) = line[k], line[k + 1]
        px, py = stop_xy[stop]
        side = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
        off = math.copysign(math.dist((px, py), q), side)
        out.append(Placed(stop, cum[k] + math.dist(line[k], q), off, q))
    for x, y in pairwise(out):
        x.next = y.prev = y.s - x.s
    return out


def gap(a: Placed, b: Placed) -> float:
    """The smaller of a's and b's gaps to their next stop toward each other."""
    return min(a.next, b.prev) if b.s >= a.s else min(a.prev, b.next)


def limit(a: Placed, b: Placed, pair: float, k: float) -> float:
    """Largest along distance allowed between a and b."""
    return min(k * gap(a, b), pair)


def align(
    A: Sequence[Placed],
    B: Sequence[Placed],
    pair: float,
    across: float,
    k: float,
    skip: float,
) -> list[tuple[int, int]]:
    """Index pairs of the cheapest monotone alignment, anchors left out."""
    n, m = len(A), len(B)
    cost = [[math.inf] * (m + 1) for _ in range(n + 1)]
    back: list[list[tuple[int, int, bool] | None]] = [
        [None] * (m + 1) for _ in range(n + 1)
    ]
    cost[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            if i and cost[i - 1][j] + skip < cost[i][j]:
                cost[i][j], back[i][j] = cost[i - 1][j] + skip, (i - 1, j, False)
            if j and cost[i][j - 1] + skip < cost[i][j]:
                cost[i][j], back[i][j] = cost[i][j - 1] + skip, (i, j - 1, False)
            if not (i and j):
                continue
            a, b = A[i - 1], B[j - 1]
            if a.stop == b.stop:
                c = 0.0
            else:
                d, lim = abs(a.s - b.s), limit(a, b, pair, k)
                if d > lim or abs(a.off - b.off) > across:
                    continue
                c = d / lim if lim else 0.0
            if cost[i - 1][j - 1] + c < cost[i][j]:
                cost[i][j], back[i][j] = cost[i - 1][j - 1] + c, (i - 1, j - 1, True)
    out = []
    i, j = n, m
    while i or j:
        step = back[i][j]
        assert step is not None
        pi, pj, match = step
        if match and A[i - 1].stop != B[j - 1].stop:
            out.append((i - 1, j - 1))
        i, j = pi, pj
    return out[::-1]


def reason(a: Placed, b: Placed, pair: float, across: float, k: float) -> str:
    """Why a and b did not match."""
    if abs(a.off - b.off) > across:
        return "across"
    d = abs(a.s - b.s)
    if d > k * gap(a, b):
        return "gap"
    if d > pair:
        return "pair"
    return "order"


def find_pairs(
    patterns: Sequence[Pattern],
    stop_xy: dict[str, Xy],
    pair: float,
    across: float,
    k: float,
    skip: float,
    slack: float,
    twin: float,
) -> Pairs:
    """Opposite stop pairs of every route, all distances in m."""
    by_route: dict[str, dict[int, Pattern]] = defaultdict(dict)
    for p in patterns:
        best = by_route[p.route_id].get(p.direction_id)
        if best is None or p.trips > best.trips:
            by_route[p.route_id][p.direction_id] = p
    routes = []
    skipped = []
    for route_id, dirs in by_route.items():
        if len(dirs) == 1:
            skipped.append(route_id)
            continue
        if set(dirs) != {0, 1}:
            raise ValueError(f"route {route_id} has directions {sorted(dirs)}")
        pa, pb = dirs[0], dirs[1]
        if len(pa.line) < 2:
            raise ValueError(f"{pa.id} has a line of {len(pa.line)} points")
        A = place(pa.line, pa.stop_ids, stop_xy, slack)
        B = place(pa.line, pb.stop_ids[::-1], stop_xy, slack)
        anchors = {x.stop for x in A} & {y.stop for y in B}

        def link(x: Placed, y: Placed, why: str, route_id: str = route_id) -> Link:
            d, off = abs(x.s - y.s), abs(x.off - y.off)
            return Link(x.stop, y.stop, route_id, d, off, limit(x, y, pair, k), why)

        matched = align(A, B, pair, across, k, skip)
        links = [link(A[i], B[j], "") for i, j in matched]
        # The nearest unmatched B stop of each unmatched A stop.
        mi, mj = {i for i, _ in matched}, {j for _, j in matched}
        free = [y for j, y in enumerate(B) if j not in mj and y.stop not in anchors]
        for i, x in enumerate(A):
            if i in mi or x.stop in anchors or not free:
                continue
            y = min(free, key=lambda y: math.dist(stop_xy[x.stop], stop_xy[y.stop]))
            if math.dist(stop_xy[x.stop], stop_xy[y.stop]) <= pair:
                links.append(link(x, y, reason(x, y, pair, across, k)))
        routes.append(RoutePairs(route_id, pa, pb, A, B, links, anchors))

    # A stop in several pairs keeps them when its partners are within twin of
    # each other, else loses them all.
    found = {lk.key for r in routes for lk in r.links if not lk.reason}
    partners = defaultdict(set)
    for p in found:
        a, b = p
        partners[a].add(b)
        partners[b].add(a)
    shared, contested = set(), set()
    for s, ps in partners.items():
        if len(ps) > 1:
            spread = max(math.dist(stop_xy[x], stop_xy[y]) for x in ps for y in ps)
            (shared if spread <= twin else contested).add(s)
    conflicted = {p for p in found if p & contested}
    kept = frozenset(found - conflicted)
    paired = {s for p in kept for s in p}
    for r in routes:
        out = []
        for lk in r.links:
            if lk.reason == "" and lk.key in conflicted:
                out.append(replace(lk, reason="conflict"))
            elif not lk.reason or not {lk.a, lk.b} & paired:
                out.append(lk)
        r.links = out
    return Pairs(
        tuple(routes), tuple(skipped), kept, frozenset(shared), tuple(sorted(contested))
    )


def stop_name(feed: Feed, stop_id: str) -> str:
    return " ".join(feed.stops[stop_id].name.split())


def pattern_tip(p: Pattern) -> str:
    return (
        f"{p.name} dir {p.direction_id}: {p.trips} trips, {len(p.stop_ids)} stops,"
        f" shape {p.shape_id or '(stops)'}"
    )


def link_tip(feed: Feed, name: str, lk: Link, across: float) -> str:
    return (
        f"{name} {lk.reason or 'pair'}: {stop_name(feed, lk.a)} ({lk.a}) /"
        f" {stop_name(feed, lk.b)} ({lk.b}), along {lk.along:.1f} m"
        f" (lim {lk.lim:.1f}), across {lk.across:.1f} m (lim {across:g})"
    )


def link_color(lk: Link) -> str:
    return REASONS[lk.reason] if lk.reason else PAIR_COLOR


def line_el(lk: Link, stop_xy: dict[str, Xy], attrs: str) -> str:
    (x1, y1), (x2, y2) = stop_xy[lk.a], stop_xy[lk.b]
    return (
        f'<line data-id="{escape(lk.id)}" {attrs}'
        f' x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'
    )


def detail(feed: Feed, r: RoutePairs, stop_xy: dict[str, Xy], params: dict) -> str:
    """A route's pairing: its A and B lines, across ticks, links and stops."""
    width, dot, link = params["line"], params["dot"], params["link"]
    name = r.a.name
    parts = [f'<g class="detail" data-for="r:{escape(r.route_id)}">']
    for p, color, role in ((r.a, A_COLOR, "A"), (r.b, B_COLOR, "B")):
        parts.append(
            f'<path data-id="{escape(p.id)}"'
            f' data-tip="{escape(f"{role}: {pattern_tip(p)}")}" d="{path_d(p.line)}"'
            f' fill="none" stroke="{color}" stroke-opacity=".5"'
            f' stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>'
        )
    parts.append(f'<g stroke="#444" stroke-width="{link / 2}">')
    for x in r.A + r.B:
        (px, py), (qx, qy) = stop_xy[x.stop], x.foot
        parts.append(f'<line x1="{px:.1f}" y1="{py:.1f}" x2="{qx:.1f}" y2="{qy:.1f}"/>')
    parts.append(f'</g><g stroke-width="{link}" stroke-linecap="round">')
    dash = f"{3 * link:g} {2 * link:g}"
    for lk in sorted(r.links, key=lambda lk: not lk.reason):
        attrs = (
            f'data-tip="{escape(link_tip(feed, name, lk, params["across"]))}"'
            f' stroke="{link_color(lk)}"'
        )
        if lk.reason:
            attrs += f' stroke-dasharray="{dash}"'
        parts.append(line_el(lk, stop_xy, attrs))
    parts.append(f'</g><g stroke="#fff" stroke-width="{dot / 3:g}">')
    for placed, color, role in ((r.A, A_COLOR, "A"), (r.B, B_COLOR, "B")):
        for x in placed:
            if x.stop in r.anchors:
                continue
            px, py = stop_xy[x.stop]
            tip = (
                f"{stop_name(feed, x.stop)} ({x.stop}): {role} stop,"
                f" s {x.s:.0f} m, off {x.off:+.1f} m"
            )
            parts.append(
                f'<circle data-id="s:{escape(x.stop)}" data-tip="{escape(tip)}"'
                f' cx="{px:.1f}" cy="{py:.1f}" r="{dot}" fill="{color}"/>'
            )
    parts.append(
        f'</g><g fill="#fff" stroke="{ANCHOR_COLOR}" stroke-width="{dot / 2:g}">'
    )
    for stop in sorted(r.anchors):
        px, py = stop_xy[stop]
        tip = f"{stop_name(feed, stop)} ({stop}): anchor, both directions"
        parts.append(
            f'<circle data-id="s:{escape(stop)}" data-tip="{escape(tip)}"'
            f' cx="{px:.1f}" cy="{py:.1f}" r="{dot}"/>'
        )
    parts.append("</g></g>")
    return "".join(parts)


def panel(feed: Feed, raw: Raw, found: Pairs, params: dict) -> str:
    """Every pattern gray, every kept pair faint, and each route's detail."""
    parts = [
        f'<g fill="none" stroke="{GRAY}" stroke-width="{params["line"]}"'
        ' stroke-linejoin="round" stroke-linecap="round">'
    ]
    for p in raw.patterns:
        parts.append(
            f'<path data-id="{escape(p.id)}" data-group="r:{escape(p.route_id)}"'
            f' data-tip="{escape(pattern_tip(p))}" d="{path_d(p.line)}"/>'
        )
    parts.append(
        f'</g><g class="all-links" stroke="{PAIR_COLOR}"'
        f' stroke-width="{params["link"]}" stroke-linecap="round">'
    )
    seen = set()
    for r in found.routes:
        for lk in r.links:
            if lk.reason or lk.id in seen:
                continue
            seen.add(lk.id)
            tip = link_tip(feed, r.a.name, lk, params["across"])
            attrs = f'data-group="r:{escape(r.route_id)}" data-tip="{escape(tip)}"'
            parts.append(line_el(lk, raw.stops, attrs))
    parts.append("</g>")
    parts.extend(detail(feed, r, raw.stops, params) for r in found.routes)
    return "".join(parts)


def scatter(feed: Feed, found: Pairs, params: dict) -> str:
    """Along vs across of every pair and reject, clamped at 1.5 x the limits,
    with the selected route's points on top and their along limits ticked."""
    pair, across = params["pair"], params["across"]
    w, h, left, top, right, bottom = 300, 200, 34, 8, 8, 26
    xmax, ymax = max(1.5 * pair, 1.0), max(1.5 * across, 1.0)

    def sx(v: float) -> float:
        return left + min(v, xmax) / xmax * (w - left - right)

    def sy(v: float) -> float:
        return h - bottom - min(v, ymax) / ymax * (h - top - bottom)

    x0, y0 = sx(0), sy(0)
    parts = [
        f'<svg class="scatter" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'<g stroke="#999" stroke-width="1"><line x1="{x0}" y1="{y0}"'
        f' x2="{w - right}" y2="{y0}"/><line x1="{x0}" y1="{y0}" x2="{x0}"'
        f' y2="{top}"/></g>',
        f'<g stroke="#555" stroke-dasharray="4 3"><line x1="{sx(pair):.1f}"'
        f' y1="{y0}" x2="{sx(pair):.1f}" y2="{top}"/><line x1="{x0}"'
        f' y1="{sy(across):.1f}" x2="{w - right}" y2="{sy(across):.1f}"/></g>',
        f'<g font-size="10" fill="#555"><text x="{x0}" y="{h - 12}"'
        f' text-anchor="middle">0</text><text x="{sx(pair):.1f}" y="{h - 12}"'
        f' text-anchor="middle">pair {pair:g}</text><text x="{w - right}"'
        f' y="{h - 2}" text-anchor="end">along m</text><text x="{x0 - 3}"'
        f' y="{sy(across) + 3:.1f}" text-anchor="end">{across:g}</text>'
        f'<text x="2" y="{top + 8}">across</text></g>',
    ]

    def point(r: RoutePairs, lk: Link, radius: float, extra: str = "") -> str:
        tip = link_tip(feed, r.a.name, lk, across)
        return (
            f'<circle data-id="{escape(lk.id)}" data-tip="{escape(tip)}"'
            f' cx="{sx(lk.along):.1f}" cy="{sy(lk.across):.1f}" r="{radius}"'
            f' fill="{link_color(lk)}"{extra}/>'
        )

    parts.append('<g fill-opacity=".6">')
    for r in found.routes:
        parts.extend(point(r, lk, 2.5) for lk in r.links)
    parts.append("</g>")
    for r in found.routes:
        parts.append(f'<g class="detail" data-for="r:{escape(r.route_id)}">')
        for lk in r.links:
            x, y = sx(lk.lim), sy(lk.across)
            parts.append(
                f'<line x1="{x:.1f}" y1="{y - 5:.1f}" x2="{x:.1f}" y2="{y + 5:.1f}"'
                f' stroke="{link_color(lk)}" stroke-width="1.5"/>'
            )
        parts.extend(point(r, lk, 4, ' stroke="#000"') for lk in r.links)
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


def route_box(r: RoutePairs) -> str:
    """The route's pairing counts, shown while it is selected."""
    reasons = Counter(lk.reason for lk in r.links)
    rows = {
        "route": r.a.name,
        "A": f"{r.a.id}, {r.a.trips} trips, {len(r.A)} stops",
        "B": f"{r.b.id}, {r.b.trips} trips, {len(r.B)} stops",
        "anchors": len(r.anchors),
        "pairs": reasons[""],
    } | {k: reasons[k] for k in REASONS}
    cells = "".join(
        f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in rows.items()
    )
    return f'<dl class="stats detail" data-for="r:{escape(r.route_id)}">{cells}</dl>'


REASON_TEXT = {
    "across": "sides further apart than across",
    "gap": "along over k x the gap to the next stop toward the partner",
    "pair": "along within k x gap but over pair",
    "order": "both limits pass, but pairing would cross another pair or cost"
    " more than skipping (skip)",
    "conflict": "a stop in pairs whose partners are over twin apart; all of"
    " them dropped",
}


def key() -> list[Key]:
    dash = "4.5 3"
    return [
        Key(
            line_swatch(GRAY),
            "pattern",
            "every kept pattern; click to select its route",
        ),
        Key(
            line_swatch(PAIR_COLOR, 2, opacity=0.35),
            "pair, all routes",
            "every kept pair, faint; hidden while a route is selected",
        ),
        Key(
            line_swatch(A_COLOR, 4, opacity=0.5),
            "A line",
            "selected route's busiest direction 0 pattern; stops are placed on it",
        ),
        Key(
            line_swatch(B_COLOR, 4, opacity=0.5),
            "B line",
            "selected route's busiest direction 1 pattern, reversed for pairing",
        ),
        Key(
            line_swatch("#444", 1),
            "tick",
            "from a stop to its foot on A's line: its across offset",
        ),
        Key(line_swatch(PAIR_COLOR, 2), "pair", "an A stop and a B stop matched"),
        *(
            Key(line_swatch(c, 2, dash), f"reject: {r}", REASON_TEXT[r])
            for r, c in REASONS.items()
        ),
        Key(dot_swatch(A_COLOR, "#fff"), "A stop", "a stop of the A pattern"),
        Key(dot_swatch(B_COLOR, "#fff"), "B stop", "a stop of the B pattern"),
        Key(
            dot_swatch("#fff", ANCHOR_COLOR, 2.5),
            "anchor",
            "a stop id both directions serve; matches itself, not a pair",
        ),
    ]


def side(feed: Feed, raw: Raw, found: Pairs, params: dict) -> str:
    first = {}
    for p in raw.patterns:
        first.setdefault(p.route_id, p)
    skipped = ", ".join(
        f'<span class="link" data-id="{escape(p.id)}"'
        f' data-tip="{escape(pattern_tip(p))}">{escape(p.name)}</span>'
        for p in (first[rid] for rid in found.skipped)
    )
    return (
        scatter(feed, found, params)
        + "".join(route_box(r) for r in found.routes)
        + (f'<div class="skipped">skipped: {skipped}</div>' if skipped else "")
    )


def issues(feed: Feed, raw: Raw, found: Pairs) -> list[Issue]:
    out = []
    for rid in found.skipped:
        pats = [p for p in raw.patterns if p.route_id == rid]
        out.append(
            Issue(
                "skipped",
                f"{pats[0].name}: one direction only",
                pats[0].id,
                bounds([pt for p in pats for pt in p.line]),
            )
        )
    conflicts = [
        (r, lk) for r in found.routes for lk in r.links if lk.reason == "conflict"
    ]
    for s in found.contested:
        by_partner: dict[str, list[str]] = defaultdict(list)
        target = None
        for r, lk in conflicts:
            if s in lk.key:
                (partner,) = lk.key - {s}
                if r.a.name not in by_partner[partner]:
                    by_partner[partner].append(r.a.name)
                target = target or lk.id
        spread = max(
            math.dist(raw.stops[x], raw.stops[y])
            for x in by_partner
            for y in by_partner
        )
        names = "; ".join(
            f"{', '.join(routes)} to {stop_name(feed, p)} ({p})"
            for p, routes in by_partner.items()
        )
        out.append(
            Issue(
                "conflict",
                f"{stop_name(feed, s)} ({s}): {names}; partners {spread:.0f} m apart",
                target,
                bounds([raw.stops[s], *(raw.stops[p] for p in by_partner)]),
            )
        )
    rejects = [
        (r, lk)
        for r in found.routes
        for lk in r.links
        if lk.reason and lk.reason != "conflict"
    ]
    for r, lk in rejects:
        out.append(
            Issue(
                lk.reason,
                f"{r.a.name}: {stop_name(feed, lk.a)} / {stop_name(feed, lk.b)},"
                f" along {lk.along:.0f} m, across {lk.across:.0f} m",
                lk.id,
                bounds([raw.stops[lk.a], raw.stops[lk.b]]),
            )
        )
    return out


def run(params: dict, feed: Feed, raw: Raw) -> Result:
    found = find_pairs(
        raw.patterns,
        raw.stops,
        params["pair"],
        params["across"],
        params["k"],
        params["skip"],
        params["slack"],
        params["twin"],
    )
    reasons = Counter(lk.reason for r in found.routes for lk in r.links if lk.reason)
    paired = {s for p in found.pairs for s in p}
    stats = {
        "paired routes": len(found.routes),
        "skipped routes": len(found.skipped),
        "pairs": len(found.pairs),
        "stops paired": f"{len(paired)} of {len(raw.stops)}",
        "anchors": sum(len(r.anchors) for r in found.routes),
        "shared stops": len(found.shared),
    } | {f"rejects {k}": reasons[k] for k in REASONS}
    return Result(
        {"pairs": panel(feed, raw, found, params)},
        stats,
        issues(feed, raw, found),
        found,
        side=side(feed, raw, found, params),
        key={"pairs": key()},
    )


STAGE = Stage("pairs", PARAMS, ("feed", "raw"), run, __doc__)
