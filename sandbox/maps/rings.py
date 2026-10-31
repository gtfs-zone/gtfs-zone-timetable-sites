"""Stages `hub_arms` and `hub_rings`: every skeleton hub laid out by the
ring rules (docs/hubs/rules.md E1-E4, F1-F3, Q1-Q6), plus the helpers
nocut builds its paths and map on (`build_rings`, `build_map`).

# Meaning
The style stage's ring hubs (south_ring, prudential) on the whole MBTA
map, one step per stage: what each hub's arms carry, then where its stop
circle and bars go. Disks are the skeleton's.

# Calculation
- hub_arms: per skeleton hub, extract.hub_input (E1-E4) and
  hub.ring_hub (F1-F3, the core frame). A zip branch's F3 shift moves its
  corridor's fork point sideways (geom.arm_shift); the corridor past its
  next point is unchanged. Each arm's track is its corridor from the disk
  edge (from the fork for a zip branch) out to the far end, or to the
  other hub's disk edge when both ends are hubs.
- hub_rings: per hub a scene on those tracks, the arms' lane offsets
  taken from the corridors stage, laid out by Q1-Q6 (built.Built with
  paths off): entries, lanes, bars and the stop circle's radius.
- build_map: each route's lane at a hub arm ends at its cut there (entry
  s plus the hub's cut); lanes the hub does not carry end at the trim
  with a cap; zip trunks (inside the disk) are not drawn.

# Example
Hub 861 (Prudential, skeleton r 122): arms ne, ne2 / e (zip), w / nw
(zip), sw; stop circle R 68 m with one bar (the 9) at entry 1, as in the
style stage's `prudential` scene.
"""

import math
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace

from markupsafe import escape

from sandbox.maps import draw, extract
from sandbox.maps import hub as hub_frame
from sandbox.maps.built import Built
from sandbox.maps.corridors import Corridors, box
from sandbox.maps.draw import Seg, Track, at, path_d
from sandbox.maps.extract import HubX
from sandbox.maps.geo import Xy, bounds
from sandbox.maps.geom import RING_OUT, End, Placed, arm_shift, darker
from sandbox.maps.lanes import CASING_COLOR, lanes_at
from sandbox.maps.match import colors, skeleton_layer
from sandbox.maps.order import walks
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.scene import Corridor, Hub, Lane, Line, Scene
from sandbox.maps.skeleton import Hub as SkHub
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled
from sandbox.maps.style_svg import hub_caps_svg, placed_svg

DISK_COLOR = "#555555"
RING_COLOR = "#d62728"
FORK_COLOR = "#1f77b4"
CORE_COLOR = "#000000"
FAILED_COLOR = "#ff7f0e"
CUT_COLOR = "#000000"
DASH = "6 6"  # m
# A hub bar's tip from its hub node and placed transfer.
BarTip = Callable[[int, Placed], str]
ARMS_KINDS = ("hub", "extract", "overlap", "swallow", "passer")


def stub_param(default: float) -> Param:
    return Param(
        "stub",
        "float",
        default,
        0,
        1000,
        unit="m",
        help="how far past its disk edge each arm's lanes are drawn",
        doc="""
        # Meaning
        Drawing only: each arm's lines as short lanes out from the disk edge,
        to show which routes the hub takes on which arm, in which order.

        # Calculation
        - Each arm's track (its corridor from the disk edge out) from 0 to
          stub m, at each line's offset from the corridors stage, in the
          route's color.
        - A tick across the bundle marks the disk edge (the zip fork for a
          zip branch).

        # Example
        60 m: a 3-route arm shows three 60 m lanes 11 m apart at width 10.
        """,
    )


def mark_param() -> Param:
    return Param(
        "mark",
        "float",
        4.0,
        0,
        100,
        unit="m",
        help="size of the dots and ticks drawn on the hubs",
        doc="""
        # Meaning
        Drawing only: core centers, lane dots where lanes cross the stop
        circle, and cut ticks.

        # Calculation
        - Core center: a circle of r = mark.
        - Lane dot (hub_rings): r = mark / 2 at each lane's crossing of its
          entry's bar chord, in the route's color.
        - Cut tick (nocut_paths): across each arm's bundle where its lines
          leave the arm, reaching mark past its outer lines.

        # Example
        4 m at 2 m/px: a 4 px wide core dot.
        """,
    )


ARMS_PARAMS = (stub_param(60.0),)
RINGS_PARAMS = (stub_param(60.0), mark_param())
EDGE = Param(
    "edge",
    "float",
    40.0,
    0,
    1000,
    unit="m",
    help="a lane end this close to the raster's side ends flat, without a cap",
    doc="""
    # Meaning
    Routes leaving the raster are cut there, not ended; their lanes stop
    flat instead of getting a round end like a terminus.

    # Calculation
    - A lane end with no hub link: its centerline point's distance to
      the nearest side of the skeleton raster box.
    - Under edge: flat. Otherwise a round end cap.

    # Example
    40 m with skeleton brush 24: a skeleton edge ends about brush / 2
    = 12 m inside the box where shapes leave it, so it ends flat.
    """,
)


@dataclass(frozen=True)
class Arms:
    """Stage hub_arms: every hub's extraction and frame on the corridors."""

    corridors: Corridors  # zip branch stubs shifted
    params: dict  # resolved style params
    hubs: dict[int, HubX]
    frames: dict[int, Hub]  # ring_hub's frame, shift baked into the tracks
    tracks: dict[int, dict[str, Track]]  # node -> arm id -> track from its entry
    failed: dict[int, str]  # node -> why extraction or the frame raised
    entry: dict[End, float]  # hub corridor end -> s of its disk edge or fork
    trunks: frozenset[str]  # zip trunk corridors, inside their disks


@dataclass(frozen=True)
class Rings:
    arms: Arms
    scenes: dict[int, Scene]
    built: dict[int, Built]  # with paths when the stage drew them
    failed: dict[int, str]


@dataclass(frozen=True)
class RingMap:
    paths: Rings
    corridors: Corridors
    cut: dict[tuple[str, End], float]  # (route, end) -> m from the end
    trim: dict[End, float]
    lanes: dict[str, dict[str, list[tuple[float, float]]]]
    seam: float  # largest gap between a hub path and its lane, m


def disk_box(h: SkHub) -> tuple[float, float, float, float]:
    return box(h.xy[0], h.xy[1], h.r + 50)


def line_d(p: Xy, q: Xy) -> str:
    return f"M{p[0]:.1f} {p[1]:.1f}L{q[0]:.1f} {q[1]:.1f}"


def entry_s(tr: Track, end: int, c: Xy, r: float) -> float | None:
    """m from the track's end to where it first leaves the disk, as
    extract.hub_input finds it (0.5 m steps)."""
    for k in range(int(tr.length * 2)):
        x = k / 2
        if math.dist(extract.along(tr, end, x), c) >= r:
            return x
    return None


def build_arms(
    raw: Raw,
    co: Corridors,
    style: dict,
) -> tuple[Arms, list[Issue]]:
    sk = co.ordered.matched.skeleton
    short = {p.route_id: p.name for p in raw.patterns}
    pitch = style["width"] + style["casing"]
    issues: list[Issue] = []
    hubs: dict[int, HubX] = {}
    frames: dict[int, Hub] = {}
    failed: dict[int, str] = {}
    entry: dict[End, float] = {}
    trunks: set[str] = set()
    for e, node in co.at_node.items():
        if node in sk.hubs:
            h = sk.hubs[node]
            other = co.at_node.get((e[0], 1 - e[1]))
            if other in sk.forks and sk.forks[other] == node:
                trunks.add(e[0])
                continue
            x = entry_s(co.tracks[e[0]], e[1], h.xy, h.r)
            if x is not None:
                entry[e] = x
        elif node in sk.forks and e[0] not in trunks:
            entry[e] = 0.0
    # Zip trunks found from either end: a fork's end of them is no entry.
    for e in list(entry):
        if e[0] in trunks:
            del entry[e]
    moved: dict[str, list[Xy]] = {}
    for node in sorted(sk.hubs):
        where = disk_box(sk.hubs[node])
        try:
            x = extract.hub_input(node, raw, co, {}, short, style)
            hin = x.hub_in(lambda r: r)
            frame = hub_frame.ring_hub(hin, style)
        except (ValueError, KeyError, StopIteration) as err:
            failed[node] = f"{type(err).__name__}: {err}"
            issues.append(
                Issue("extract", f"hub {node}: {failed[node]}", f"h:{node}", where)
            )
            continue
        hubs[node], frames[node] = x, replace(frame, shift=())
        for text in x.notes:
            issues.append(Issue("hub", f"hub {node}: {text}", f"h:{node}", where))
        for a in x.arms:
            if a.zip is None:
                continue
            dx, dy = arm_shift(frame, a.id, pitch)
            if abs(dx) + abs(dy) < 1e-9:
                continue
            pts = moved.setdefault(a.cid, list(co.tracks[a.cid].pts))
            i = 0 if a.end == 0 else len(pts) - 1
            pts[i] = (pts[i][0] + dx, pts[i][1] + dy)
    tracks = dict(co.tracks)
    for cid, pts in moved.items():
        tracks[cid] = draw.track(pts, co.radius[cid])
    co2 = replace(co, tracks=tracks)
    arm_tracks: dict[int, dict[str, Track]] = {}
    for node, x in hubs.items():
        arm_tracks[node] = {}
        for a in x.arms:
            tr = tracks[a.cid]
            far = entry.get((a.cid, 1 - a.end), 0.0)
            s, e = a.s, tr.length - far
            if e - s < 1.0:
                e = s + 1.0
                issues.append(
                    Issue("hub", f"hub {node}: arm {a.id} ({a.cid}) has no room past"
                          " its disk edge", f"h:{node}", disk_box(x.hub))
                )  # fmt: skip
            arm_tracks[node][a.id] = draw.part(
                draw.flip(tr) if a.end else tr, s, min(e, tr.length)
            )
    data = Arms(co2, style, hubs, frames, arm_tracks, failed, entry, frozenset(trunks))
    return data, issues


def arm_offsets(co: Corridors, a: extract.ArmOut) -> tuple[float, ...]:
    """The arm's lane offsets facing out, from the corridors stage."""
    k = -1.0 if a.end else 1.0
    return tuple(k * co.offset(a.cid, r) for r in a.slots)


def scene_of(
    arms: Arms,
    node: int,
    color: dict[str, str],
    names: dict,
    out: float = RING_OUT + 1,
) -> Scene:
    x, co = arms.hubs[node], arms.corridors
    c = x.hub.xy
    corridors = []
    for a in x.arms:
        tr = arms.tracks[node][a.id]
        pts = tuple(
            (p[0] - c[0], p[1] - c[1]) for p in (tr.point(0, 0), tr.point(tr.length, 0))
        )
        corridors.append(Corridor(a.id, pts, runs_on=True, offsets=arm_offsets(co, a)))
    # Arm lanes only as far as a hub path can start (ring_draw ring_start), so
    # the corridor past it is the map's.
    ends = {a: tr.length for a, tr in arms.tracks[node].items()}
    lines = tuple(
        Line(
            r,
            names.get(r, r),
            color[r],
            tuple(
                Lane(a.id, a.slots.index(r), end=min(ends[a.id], out))
                for a in x.arms
                if r in a.slots
            ),
            x.trips[r],
            links=(),
        )
        for r in x.routes
    )
    return Scene(
        f"h{node}", x.name, c, tuple(corridors), lines, (), hub=arms.frames[node]
    )


def build_rings(
    arms: Arms,
    raw: Raw,
    paths: bool,
    make: Callable[..., Built] = Built,
    out: float = RING_OUT + 1,
) -> tuple[Rings, list[Issue]]:
    names = {p.route_id: p.name for p in raw.patterns}
    color = colors(sorted({p.route_id for p in raw.patterns}))
    scenes: dict[int, Scene] = {}
    built: dict[int, Built] = {}
    failed: dict[int, str] = {}
    issues: list[Issue] = []
    for node in sorted(arms.hubs):
        where = disk_box(arms.hubs[node].hub)
        try:
            sc = scenes[node] = scene_of(arms, node, color, names, out)
            b = built[node] = make(sc, arms.params, arms.tracks[node], paths)
        except (ValueError, KeyError, AssertionError, StopIteration) as err:
            failed[node] = f"{type(err).__name__}: {err}"
            issues.append(
                Issue("ring", f"hub {node}: {failed[node]}", f"h:{node}", where)
            )
            built.pop(node, None)
            continue
        for i in b.issues:
            issues.append(replace(i, target=i.target or f"h:{node}"))
    return Rings(arms, scenes, built, failed), issues


def passer_issues(raw: Raw, co: Corridors) -> list[Issue]:
    """Routes a hub need not take: through it without passing near a member
    junction, or in a bundle that crosses it with no route joining, leaving
    or ending (same routes on the arm in, the arm out and between them)."""
    matched = co.ordered.matched
    sk = matched.skeleton
    names = {p.route_id: p.name for p in raw.patterns}
    region = {n: n for n in sk.hubs} | dict(sk.forks)
    far: dict[int, set[str]] = defaultdict(set)
    across: dict[tuple[int, int, int], set[str]] = defaultdict(set)
    for w in walks(raw, matched):
        ends = [
            (sk.edges[e].a, sk.edges[e].b) if fw else (sk.edges[e].b, sk.edges[e].a)
            for e, fw in w.steps
        ]
        i = 0
        while i < len(ends) - 1:
            h = region.get(ends[i][1])
            j = i + 1
            while j < len(ends) and region.get(ends[j][1]) == h:
                j += 1
            if h is None or j == len(ends):
                i += 1
                continue
            if w.route_id not in sk.hubs[h].routes:
                far[h].add(w.route_id)
            pair = sorted((w.steps[i][0], w.steps[j][0]))
            across[(h, pair[0], pair[1])].add(w.route_id)
            i = j
    out = []
    for h in sorted(far):
        hub = sk.hubs[h]
        rs = ", ".join(sorted(names[r] for r in far[h]))
        out.append(
            Issue("passer", f"hub {h}: {rs} pass through, near no member junction",
                  f"h:{h}", box(hub.xy[0], hub.xy[1], hub.r + 50))
        )  # fmt: skip
    for (h, a, b), rs in sorted(across.items()):
        if a == b or set(co.ordered.order.get(a, ())) != rs != set():
            continue
        if set(co.ordered.order.get(b, ())) != rs:
            continue
        if any(rs & v for k, v in across.items() if k[0] == h and k[1:] != (a, b)):
            continue
        hub = sk.hubs[h]
        text = ", ".join(sorted(names[r] for r in rs))
        out.append(
            Issue("passer", f"hub {h}: {text} cross untouched (edges {a}, {b})",
                  f"h:{h}", box(hub.xy[0], hub.xy[1], hub.r + 50))
        )  # fmt: skip
    return out


def disk_issues(co: Corridors) -> list[Issue]:
    sk = co.ordered.matched.skeleton
    out = []
    ids = sorted(sk.hubs)
    for i, n in enumerate(ids):
        a = sk.hubs[n]
        for m in ids[i + 1 :]:
            b = sk.hubs[m]
            gap = math.dist(a.xy, b.xy) - a.r - b.r
            if gap < 0:
                out.append(
                    Issue("overlap", f"hubs {n} and {m}: disks overlap {-gap:.0f} m",
                          f"h:{n}", box(a.xy[0], a.xy[1], a.r + b.r))
                )  # fmt: skip
        own = {f for f, h in sk.forks.items() if h == n} | {n}
        inside = [
            k for k, nd in sk.nodes.items()
            if k not in own and math.dist(nd.xy, a.xy) < a.r
        ]  # fmt: skip
        if inside:
            out.append(
                Issue("swallow", f"hub {n}: nodes {inside} inside its disk",
                      f"h:{n}", box(a.xy[0], a.xy[1], a.r + 50))
            )  # fmt: skip
    return out


# Drawing


def hub_tip(arms: Arms, node: int, names: dict[str, str]) -> str:
    sk = arms.corridors.ordered.matched.skeleton
    h = sk.hubs[node]
    out = [f"hub {node}: r {h.r:.0f} m, {len(h.members)} traced junctions"]
    x = arms.hubs.get(node)
    if x is None:
        out.append(f"failed: {arms.failed.get(node, '')}")
        return "; ".join(out)
    if x.name != str(node):
        out.append(f"nearest stop {x.name}")
    for a in x.arms:
        zp = f" (zip on {a.zip})" if a.zip else ""
        lines = ", ".join(names.get(r, r) for r in a.slots)
        out.append(f"{a.id} {a.cid}{zp}: {lines}")
    links = [
        f"{names.get(r, r)} {a}-{b}" if b else f"{names.get(r, r)} ends via {a}"
        for r, a, b, _ in x.links
    ]
    out.append("links: " + ", ".join(links))
    if x.serving:
        out.append("stopping: " + ", ".join(names.get(r, r) for r in x.serving))
    return "; ".join(out)


def disks_svg(
    arms: Arms, names: dict[str, str], ring: dict[int, Built] | None = None
) -> list[str]:
    """Each hub's disk (dashed), its tip, and the stop circle once laid out."""
    sk = arms.corridors.ordered.matched.skeleton
    out = [
        f'<g fill="#000" fill-opacity="0" stroke-width="1.5" stroke-dasharray="{DASH}">'
    ]
    for node, h in sorted(sk.hubs.items()):
        stroke = FAILED_COLOR if node in arms.failed else DISK_COLOR
        tip = escape(hub_tip(arms, node, names))
        out.append(
            f'<circle data-id="h:{node}" data-tip="{tip}" stroke="{stroke}"'
            f' cx="{h.xy[0]:.1f}" cy="{h.xy[1]:.1f}" r="{h.r:.1f}"/>'
        )
    for node, b in sorted((ring or {}).items()):
        (cx, cy), _, _ = b.frame
        tip = escape(f"hub {node}: stop circle r {b.ring.r:g} m")
        out.append(
            f'<circle data-id="h:{node}:ring" data-tip="{tip}" stroke="{RING_COLOR}"'
            f' cx="{cx:.1f}" cy="{cy:.1f}" r="{b.ring.r:g}"/>'
        )
    out.append("</g>")
    return out


def arm_lanes_svg(
    arms: Arms, stub: float, color: dict[str, str], names: dict[str, str]
) -> list[str]:
    """Each arm's lanes from its disk edge out stub m, and a tick there."""
    style, co = arms.params, arms.corridors
    w, cas = style["width"], style["casing"]
    casing, lanes, ticks = [], [], []
    for node, x in sorted(arms.hubs.items()):
        for a in x.arms:
            tr = arms.tracks[node][a.id]
            if tr.length <= 0:
                continue  # the disk edge past the corridor's end (a hub issue)
            offs = arm_offsets(co, a)
            for r, o in zip(a.slots, offs, strict=True):
                try:
                    d = path_d(draw.lane(tr, o, 0, min(stub, tr.length)))
                except ValueError:
                    continue  # inside a collapsed corner
                casing.append(f'<path d="{d}"/>')
                lanes.append(
                    f'<path data-id="r:{escape(r)}" data-tip="{escape(names[r])}"'
                    f' stroke="{color[r]}" d="{d}"/>'
                )
            p, q = (
                tr.point(0, min(offs) - w / 2 - 4),
                tr.point(0, max(offs) + w / 2 + 4),
            )
            tip = escape(f"hub {node} arm {a.id} on {a.cid}")
            ticks.append(f'<path data-tip="{tip}" d="{line_d(p, q)}"/>')
    return [
        f'<g fill="none" stroke="{CASING_COLOR}" stroke-width="{w + 2 * cas}">',
        *casing,
        f'</g><g fill="none" stroke-width="{w}">',
        *lanes,
        f'</g><g stroke="{CUT_COLOR}" stroke-width="1.5">',
        *ticks,
        "</g>",
    ]


def forks_svg(arms: Arms) -> list[str]:
    sk = arms.corridors.ordered.matched.skeleton
    out = [f'<g fill="{FORK_COLOR}">']
    for f, node in sorted(sk.forks.items()):
        x, y = sk.nodes[f].xy
        out.append(
            f'<circle data-tip="zip fork of hub {node}" cx="{x:.1f}" cy="{y:.1f}"'
            ' r="4"/>'
        )
    out.append("</g>")
    return out


def layout_svg(b: Built, node: int, mark: float) -> list[str]:
    """A hub's core center and axis, its entries, and each bar as a chord
    with its lanes' crossings as dots."""
    rg, (c, eu, _) = b.ring, b.frame
    lines = {ln.id: ln for ln in b.scene.lines}
    out = []
    reach = b.scene.hub.r + 20
    for k in range(8):
        d = b.ring_in(k)
        p = (c[0] - d[0] * reach, c[1] - d[1] * reach)
        used = k in rg.lanes
        tip = escape(f"hub {node}: entry {k}" + (" (used)" if used else ""))
        out.append(
            f'<path data-tip="{tip}" stroke="{CORE_COLOR}"'
            f' stroke-opacity="{0.6 if used else 0.15}" stroke-width="1"'
            f' d="M{c[0]:.1f} {c[1]:.1f}L{p[0]:.1f} {p[1]:.1f}"/>'
        )
    a = (c[0] + eu[0] * reach, c[1] + eu[1] * reach)
    out.append(
        f'<path stroke="{CORE_COLOR}" stroke-width="2.5"'
        f' d="M{c[0]:.1f} {c[1]:.1f}L{a[0]:.1f} {a[1]:.1f}"/>'
    )
    tip = escape(f"hub {node}: core center, axis {b.scene.hub.axis:g} deg")
    out.append(
        f'<circle data-tip="{tip}" fill="{CORE_COLOR}" cx="{c[0]:.1f}"'
        f' cy="{c[1]:.1f}" r="{mark}"/>'
    )
    for k, on in sorted(rg.bars.items()):
        xs = [b.ring_x(k, ln) for ln, _ in rg.lanes[k] if ln in on]
        p, q = xs[0], xs[-1]
        names = ", ".join(lines[ln].name for ln in on)
        tip = escape(f"hub {node}: bar at entry {k}: {names}")
        out.append(
            f'<path data-tip="{tip}" stroke="{CORE_COLOR}" stroke-width="3"'
            f' stroke-linecap="round" d="{line_d(p, q)}"/>'
        )
    for k, ls in sorted(rg.lanes.items()):
        for ln, _ in ls:
            x, y = b.ring_x(k, ln)
            line = lines[ln]
            out.append(
                f'<circle data-id="r:{escape(ln)}" data-tip="{escape(line.name)}"'
                f' fill="{line.color}" cx="{x:.1f}" cy="{y:.1f}" r="{mark / 2}"/>'
            )
    return out


def hub_segs(b: Built) -> dict[str, list[list[Seg]]]:
    """Each line's tracks inside the hub, a through path once."""
    out: dict[str, list[list[Seg]]] = defaultdict(list)
    for (ln, e1, e2), segs in b.hand.items():
        if e1 < e2:
            out[ln].append(segs)
    for (ln, _), segs in b.hand_end.items():
        out[ln].append(segs)
    return out


def hubs_svg(
    built: dict[int, Built],
    params: dict,
    bar_tip: BarTip | None = None,
    stop_dot: float | None = None,
) -> tuple[list[str], ...]:
    """Every hub's lines (casing, then color, in its Q10 order), caps,
    transfer arcs, their casings and bars, and gradient defs. bar_tip gives a
    bar's tip from its hub and placed transfer. With stop_dot, a hub with one
    bar and no transfer gets a white dot of that radius per line instead."""
    w, wc = params["width"], params["width"] + 2 * params["casing"]
    defs, casings, arcs, slots, lines, caps = [], [], [], [], [], []
    for node, b in sorted(built.items()):
        segs = hub_segs(b)
        for line in b.order:
            tip = escape(line.name)
            for sg in segs.get(line.id, []):
                d = path_d(sg)
                lines.append(
                    f'<path d="{d}" stroke="{CASING_COLOR}" stroke-width="{wc}"/>'
                )
                lines.append(
                    f'<path data-id="r:{escape(line.id)}" data-tip="{tip}"'
                    f' d="{d}" stroke="{line.color}" stroke-width="{w}"/>'
                )
        caps += hub_caps_svg(b, params)
        for pl in b.placed:
            text = None if bar_tip is None else bar_tip(node, pl)
            if stop_dot is not None and len(b.placed) == 1 and len(pl.slots) == 1:
                slots += hub_dots(b, pl, params, stop_dot, text)
                continue
            placed_svg(b, pl, params, defs, casings, arcs, slots, text)
    return defs, casings, lines, caps, arcs, slots


def hub_dots(
    b: Built, pl: Placed, params: dict, r: float, tip: str | None
) -> list[str]:
    """A white dot of radius r, bordered in the line's darker color, on each
    line of the placed transfer's one slot."""
    sl = pl.slots[0]
    tid = b.transfer_id(pl.transfer)
    attrs = f' data-id="{tid}" data-tip="{escape(tip)}"' if tip is not None else ""
    out = []
    for line, o in sl.lines:
        x, y = at(sl.p, sl.d, 0, o)
        out.append(
            f'<circle{attrs} cx="{x:.1f}" cy="{y:.1f}" r="{r:g}" fill="#fff"'
            f' stroke="{darker(line.color, params["darken"])}"'
            f' stroke-width="{params["border"]:g}"/>'
        )
    return out


def hubs_parts(
    built: dict[int, Built],
    params: dict,
    under: list[str],
    bar_tip: BarTip | None = None,
    over: list[str] | None = None,
    stop_dot: float | None = None,
) -> str:
    """The hubs' drawing with under (lanes) between the arc casings and the
    hub lines, and over (stops) between the caps and the transfer arcs.
    stop_dot as in hubs_svg."""
    defs, casings, lines, caps, arcs, slots = hubs_svg(built, params, bar_tip, stop_dot)
    return (
        f"<defs>{''.join(defs)}</defs>"
        f'<g fill="none" stroke-linecap="butt">{"".join(casings)}</g>'
        f"{''.join(under)}"
        '<g fill="none" stroke-linecap="butt" stroke-linejoin="round">'
        f"{''.join(lines)}</g><g>{''.join(caps)}</g>"
        f"{''.join(over or [])}"
        f'<g fill="none" stroke-linecap="butt">{"".join(arcs)}</g>'
        f'<g fill="none" stroke-linecap="round">{"".join(slots)}</g>'
    )


def cuts_svg(built: dict[int, Built], mark: float) -> list[str]:
    """A tick across each arm lane where the hub's track leaves it."""
    out = [f'<g stroke="{CUT_COLOR}" stroke-width="1">']
    w = 0.0
    for node, b in sorted(built.items()):
        w = b.params["width"]
        for (ln, (cid, _)), s in sorted(b.cut.items()):
            slot = b.lane[ln, cid].slot
            o = b.offset(cid, slot)
            p = b.tracks[cid].point(s, o - w / 2 - mark)
            q = b.tracks[cid].point(s, o + w / 2 + mark)
            tip = escape(f"hub {node}: {ln} leaves {cid} {s:.0f} m past its entry")
            out.append(f'<path data-tip="{tip}" d="{line_d(p, q)}"/>')
    out.append("</g>")
    return out


# Keys


def disk_keys(ring: bool) -> list[Key]:
    rows = [
        Key(
            line_swatch(DISK_COLOR, 1.5, "4 3"),
            "hub disk",
            "radius style.corner + routes x pitch; its tip lists arms, links and"
            " stopping routes",
        ),
        Key(
            line_swatch(FAILED_COLOR, 1.5, "4 3"),
            "failed hub",
            "extraction, its frame or its layout raised; see the issue",
        ),
    ]
    if ring:
        rows.append(
            Key(
                line_swatch(RING_COLOR, 1.5, "4 3"),
                "stop circle",
                "radius R from Q6, around the core center",
            )
        )
    return rows


def route_key(text: str) -> Key:
    return Key(line_swatch("#c0392b", 6), "route", text)


def arms_keys() -> dict[str, list[Key]]:
    return {
        "hub_arms": [
            *disk_keys(False),
            route_key(
                "its lane on an arm, stub m out from the disk edge, at its"
                " corridors-stage offset, left to right facing out"
            ),
            Key(
                line_swatch(CUT_COLOR, 1.5), "arm entry", "the disk edge, or a zip fork"
            ),
            Key(dot_swatch(FORK_COLOR, FORK_COLOR, 1, 3), "zip fork"),
            Key(line_swatch("#999", 1, opacity=0.5), "skeleton edge"),
        ]
    }


def rings_keys() -> dict[str, list[Key]]:
    return {
        "hub_rings": [
            *disk_keys(True),
            Key(
                dot_swatch(CORE_COLOR, CORE_COLOR, 1, 3), "core center", "with its axis"
            ),
            Key(line_swatch(CORE_COLOR, 1, opacity=0.6), "used entry", "45 deg apart"),
            Key(line_swatch(CORE_COLOR, 1, opacity=0.15), "unused entry"),
            Key(line_swatch(CORE_COLOR, 3), "bar", "a chord over the stopping lanes"),
            Key(
                dot_swatch("#c0392b", "#c0392b", 1, 2.5),
                "lane",
                "where it meets the chord",
            ),
            route_key("arm lanes, as in hub_arms"),
        ]
    }


# Stages


def laps() -> tuple[dict[str, int], object]:
    ms: dict[str, int] = {}
    t = [time.perf_counter()]

    def lap(name: str) -> None:
        now = time.perf_counter()
        ms[f"ms {name}"] = round((now - t[0]) * 1000)
        t[0] = now

    return ms, lap


def run_arms(params: dict, raw: Raw, corridors: Corridors, style: Styled) -> Result:
    ms, lap = laps()
    data, issues = build_arms(raw, corridors, style.params)
    issues += disk_issues(corridors) + passer_issues(raw, corridors)
    lap("build")
    names = {p.route_id: p.name for p in raw.patterns}
    color = colors(sorted(names))
    sk = corridors.ordered.matched.skeleton
    parts = [
        skeleton_layer(sk, 1.0, 0.5),
        *arm_lanes_svg(data, params["stub"], color, names),
        *forks_svg(data),
        *disks_svg(data, names),
    ]
    lap("draw")
    counts = Counter(i.kind for i in issues)
    stats = {
        "hubs": len(sk.hubs),
        "extracted": len(data.hubs),
        "failed": len(data.failed),
        "arms": sum(len(x.arms) for x in data.hubs.values()),
        "zips": sum(len(x.zips) for x in data.hubs.values()),
        "links": sum(len(x.links) for x in data.hubs.values()),
        "ending lanes": sum(
            1 for x in data.hubs.values() for v in x.links if v[2] is None
        ),
        "shifted stubs": sum(
            1
            for cid in data.corridors.tracks
            if data.corridors.tracks[cid] is not corridors.tracks[cid]
        ),
        **{f"{k} issues": counts[k] for k in ARMS_KINDS},
    } | ms
    return Result({"hub_arms": "".join(parts)}, stats, issues, data, key=arms_keys())


def run_rings(params: dict, raw: Raw, hub_arms: Arms) -> Result:
    ms, lap = laps()
    data, issues = build_rings(hub_arms, raw, paths=False)
    lap("build")
    names = {p.route_id: p.name for p in raw.patterns}
    color = colors(sorted(names))
    sk = hub_arms.corridors.ordered.matched.skeleton
    parts = [
        skeleton_layer(sk, 1.0, 0.3),
        *arm_lanes_svg(hub_arms, params["stub"], color, names),
        '<g fill="none">',
    ]
    for node, b in sorted(data.built.items()):
        parts += layout_svg(b, node, params["mark"])
    parts.append("</g>")
    parts += disks_svg(failed_arms(hub_arms, data), names, data.built)
    lap("draw")
    radii = [b.ring.r for b in data.built.values()]
    stats = {
        "laid out": len(data.built),
        "failed": len(data.failed),
        "bars": sum(len(b.ring.bars) for b in data.built.values()),
        "entries used": sum(len(b.ring.lanes) for b in data.built.values()),
        "max R m": round(max(radii, default=0.0)),
        "ring issues": sum(i.kind == "ring" for i in issues),
    } | ms
    return Result({"hub_rings": "".join(parts)}, stats, issues, data, key=rings_keys())


def failed_arms(arms: Arms, rings_: Rings) -> Arms:
    """arms with the hubs rings_ failed on marked failed too."""
    return replace(arms, failed=arms.failed | rings_.failed)


def build_map(paths: Rings) -> tuple[RingMap, list[Issue]]:
    arms = paths.arms
    co = arms.corridors
    issues: list[Issue] = []
    cut: dict[tuple[str, End], float] = {}
    trim = dict(arms.entry)
    seam = 0.0
    for node, b in paths.built.items():
        x = arms.hubs[node]
        for a in x.arms:
            e = (a.cid, a.end)
            for r in a.slots:
                s = b.cut.get((r, (a.id, 0)))
                if s is not None:
                    cut[r, e] = a.s + s
        # Each hub path's start against its corridor lane at the cut.
        for (ln, (aid, _), _), segs in b.hand.items():
            a = next(a for a in x.arms if a.id == aid)
            s = cut.get((ln, (a.cid, a.end)))
            if s is None or not segs:
                continue
            tr = co.tracks[a.cid]
            p = tr.point(tr.length - s if a.end else s, co.offset(a.cid, ln))
            seam = max(seam, math.dist(p, segs[0][0]))
    for cid, tr in co.tracks.items():
        if cid in arms.trunks:
            continue
        s0, s1 = (
            max(
                [trim.get((cid, k), 0.0)]
                + [cut.get((r, (cid, k)), 0.0) for r in co.slots[cid]]
            )
            for k in (0, 1)
        )
        if s0 + s1 > tr.length:
            issues.append(
                Issue("room", f"edge {cid}: hub cuts {s0:.0f} + {s1:.0f} m over its"
                      f" {tr.length:.0f} m", None,
                      bounds([tr.frame(0)[0], tr.frame(tr.length)[0]]))
            )  # fmt: skip
    if seam > 0.5:
        issues.append(Issue("seam", f"a hub path starts {seam:.2f} m off its lane"))
    spans = {cid: v for cid, v in co.spans.items() if cid not in arms.trunks}
    lanes = lanes_at(replace(co, spans=spans), cut, trim)
    return RingMap(paths, co, cut, trim, lanes, seam), issues


ARMS = Stage("hub_arms", ARMS_PARAMS, ("raw", "corridors", "style"), run_arms, __doc__)
RINGS = Stage("hub_rings", RINGS_PARAMS, ("raw", "hub_arms"), run_rings, __doc__)
