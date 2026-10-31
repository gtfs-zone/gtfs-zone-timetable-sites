"""The style stage's SVG: a list of built scenes drawn in z-order, with
caps, transfers, slots, tips and the map key."""

import math

from markupsafe import escape

from sandbox.maps.built import Built
from sandbox.maps.draw import at, end_cap, path_d
from sandbox.maps.geo import Xy
from sandbox.maps.geom import (
    LABEL,
    LABEL_SIZE,
    NODE_R,
    NODE_W,
    REF_DASH,
    REF_DOT,
    REF_OPACITY,
    REF_W,
    Junction,
    Placed,
    Slot,
    by_o,
    darker,
    slot_reach,
)
from sandbox.maps.scene import (
    BLUE,
    GREEN,
    ORANGE,
    PURPLE,
    RED,
    YELLOW,
    Line,
)
from sandbox.maps.stages import Key, dot_swatch, line_swatch


def svg(built: list[Built], params: dict) -> str:
    w, c = params["width"], params["casing"]
    lines, caps, markers, labels = [], [], [], []
    defs, casings, arcs, slots, nodes, refs = [], [], [], [], [], []
    for b in built:
        sc = b.scene
        ox, oy = sc.origin
        if sc.hub is not None:
            h = sc.hub
            tip = escape(
                f"hub {h.id}: r {h.r:g} m, core axis {h.axis:g} deg, center"
                f" {h.core[0]:g}, {h.core[1]:g} m from the disk's; paths by hand"
            )
            refs.append(
                f'<circle data-id="h:{sc.id}:{h.id}" data-tip="{tip}"'
                f' cx="{h.p[0] + ox:.2f}" cy="{h.p[1] + oy:.2f}" r="{h.r:g}"'
                f' stroke-dasharray="{REF_DASH}"/>'
            )
            if h.ring:
                (cx, cy), _, _ = b.frame
                tip = escape(f"hub {h.id}: stop circle r {b.ring.r:g} m")
                refs.append(
                    f'<circle data-id="h:{sc.id}:{h.id}:ring" data-tip="{tip}"'
                    f' cx="{cx:.2f}" cy="{cy:.2f}" r="{b.ring.r:g}"'
                    f' stroke-dasharray="{REF_DASH}"/>'
                )
        for pts in sc.refs:
            d = "M" + "L".join(f"{x + ox:.2f} {y + oy:.2f}" for x, y in pts)
            refs.append(f'<path d="{d}" stroke-width="{REF_W}"/>')
        for x, y in sc.ref_stops:
            refs.append(f'<circle cx="{x + ox:.2f}" cy="{y + oy:.2f}" r="{REF_DOT}"/>')
        x0 = min(pt[0] for k in sc.corridors for pt in k.pts) + sc.origin[0]
        y0 = min(pt[1] for k in sc.corridors for pt in k.pts) + sc.origin[1]
        labels.append(f'<text x="{x0:.0f}" y="{y0 - 60:.0f}">{escape(sc.title)}</text>')
        for pl in b.placed:
            placed_svg(b, pl, params, defs, casings, arcs, slots)
        split = sc.hub.split if sc.hub is not None else ()
        for line in b.order:
            ds = [path_d(segs) for segs in b.paths[line.id]]
            tip = escape(line_tip(b, line))
            # A split line's chains each cover the ones before, casing too.
            for group in [[d] for d in ds] if line.id in split else [ds]:
                for d in group:
                    lines.append(
                        f'<path d="{d}" stroke="#fff" stroke-width="{w + 2 * c}"/>'
                    )
                for d in group:
                    lines.append(
                        f'<path data-id="{b.line_id(line)}" data-tip="{tip}" d="{d}"'
                        f' stroke="{line.color}" stroke-width="{w}"/>'
                    )
        for j in b.junctions.values():
            nodes.append(
                f'<circle data-id="n:{sc.id}:{j.node}"'
                f' data-tip="{escape(junction_tip(j))}" cx="{j.p[0]:.2f}"'
                f' cy="{j.p[1]:.2f}" r="{NODE_R}"/>'
            )
        for st, p, d, ending in b.termini():
            caps += caps_svg(p, d, ending, st.transfer, b.pitch, params)
        for line in sc.lines:
            if line.id not in b.secondary:
                continue
            st = b.secondary[line.id][0]
            p, d = b.tracks[st.corridor].frame(b.stop_s(st))
            o = next(o for ln, o in b.served(st) if ln.id == line.id)
            for v, reach, fill in (
                (w / 2 + c, w / 2 + c, "#fff"),
                (w / 2, w / 2, line.color),
            ):
                cap = end_cap(p, d, o - v, o + v, reach, True, True)
                caps.append(f'<path d="{path_d(cap, True)}" fill="{fill}"/>')
        caps += hub_caps_svg(b, params)
        for st in sc.stops:
            s = b.stop_s(st)
            served = b.served(st)
            tip = f"{st.name}: {', '.join(line.name for line, _ in served)}"
            p, t = b.tracks[st.corridor].frame(s)
            for line, o in served:
                x, y = at(p, t, 0, o)
                attrs = (
                    f'data-id="s:{sc.id}:{st.id}" data-tip="{escape(tip)}"'
                    f' cx="{x:.2f}" cy="{y:.2f}"'
                )
                markers.append(
                    f'<circle {attrs} r="{params["marker"]}"'
                    f' stroke="{darker(line.color, params["darken"])}"/>'
                )
                if st.id in b.secondary.get(line.id, (None, set()))[1]:
                    markers.append(
                        f'<circle {attrs} r="{params["dot"]}" fill="{line.color}"'
                        ' stroke="none"/>'
                    )
    ref_group = (
        f'<g class="refs" fill="#000" fill-opacity="0" stroke="{LABEL}"'
        f' stroke-opacity="{REF_OPACITY}" stroke-width="{NODE_W}">{"".join(refs)}</g>'
        if refs
        else ""
    )
    return (
        f"<defs>{''.join(defs)}</defs>"
        f'<g class="labels" fill="{LABEL}" font-size="{LABEL_SIZE}">'
        f"{''.join(labels)}</g>"
        f"{ref_group}"
        '<g class="arc-casings" fill="none" stroke-linecap="butt">'
        f"{''.join(casings)}</g>"
        '<g class="lines" fill="none" stroke-linecap="butt" stroke-linejoin="round">'
        f'{"".join(lines)}</g><g class="caps">{"".join(caps)}</g>'
        '<g class="arcs" fill="none" stroke-linecap="butt">'
        f"{''.join(arcs)}</g>"
        f'<g class="markers" fill="#fff" stroke-width="{params["border"]}">'
        f"{''.join(markers)}</g>"
        f'<g class="slots" fill="none" stroke-linecap="round">{"".join(slots)}</g>'
        f'<g class="nodes" fill="#000" fill-opacity="0" stroke="{LABEL}"'
        f' stroke-opacity="0.6" stroke-width="{NODE_W}">{"".join(nodes)}</g>'
    )


def placed_svg(
    b: Built,
    pl: Placed,
    params: dict,
    defs: list[str],
    casings: list[str],
    arcs: list[str],
    slots: list[str],
    tip: str | None = None,
) -> None:
    """A placed transfer's gradient arc, its casing and its slots, appended
    to the given SVG part lists; tip replaces the transfer's own."""
    c = params["casing"]
    tid = b.transfer_id(pl.transfer)
    gid = tid.replace(":", "-")
    tip = escape(transfer_tip(pl) if tip is None else tip)
    (x1, y1), (x2, y2) = pl.ends
    defs.append(
        f'<linearGradient id="g-{gid}" gradientUnits="userSpaceOnUse"'
        f' x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}">'
        f'<stop offset="0" stop-color="{pl.colors[0]}"/>'
        f'<stop offset="1" stop-color="{pl.colors[1]}"/></linearGradient>'
    )
    d = path_d(pl.arc)
    casings.append(
        f'<path d="{d}" stroke="#fff" stroke-width="{params["arc"] + 2 * c}"/>'
    )
    arcs.append(
        f'<path data-id="{tid}" data-tip="{tip}" d="{d}"'
        f' stroke="url(#g-{gid})" stroke-width="{params["arc"]}"/>'
    )
    for i, sl in enumerate(pl.slots):
        slots += slot_svg(sl, f"{gid}-{i}", tid, tip, params)
        defs += slot_clips(sl, f"{gid}-{i}", b.pitch, params)


def hub_caps_svg(b: Built, params: dict) -> list[str]:
    """Caps of lines ending in the hub: one each, or shared at a slot."""
    w, c = params["width"], params["casing"]
    out = []
    color = {line.id: line.color for line in b.scene.lines}
    for lid, p, d in b.hand_caps:
        for v, fill in ((w / 2 + c, "#fff"), (w / 2, color[lid])):
            cap = end_cap(p, d, -v, v, v, True, True)
            out.append(f'<path d="{path_d(cap, True)}" fill="{fill}"/>')
    for p, d, ending in b.slot_caps:
        out += caps_svg(p, d, ending, True, b.pitch, params)
    return out


def caps_svg(
    p: Xy,
    d: Xy,
    ending: list[tuple[Line, float]],
    shared: bool,
    pitch: float,
    params: dict,
) -> list[str]:
    """End caps past p heading d of the lines ending there (offsets left of
    d): one each, or one per run of neighbors when shared."""
    w, c = params["width"], params["casing"]
    ending = sorted(ending, key=by_o)
    groups = neighbors(ending, pitch) if shared else [[e] for e in ending]
    out = []
    for group in groups:
        v0, v1 = group[0][1], group[-1][1]
        cap = end_cap(p, d, v0 - w / 2 - c, v1 + w / 2 + c, w / 2 + c, True, True)
        out.append(f'<path d="{path_d(cap, True)}" fill="#fff"/>')
        for k, (line, v) in enumerate(group):
            cap = end_cap(
                p, d, v - w / 2, v + w / 2, w / 2, k == 0, k == len(group) - 1
            )
            out.append(f'<path d="{path_d(cap, True)}" fill="{line.color}"/>')
    return out


def line_tip(b: Built, line: Line) -> str:
    lanes = ", ".join(f"{ln.corridor} slot {ln.slot}" for ln in line.lanes)
    tip = f"{line.name}: {line.trips} trips, {lanes}"
    if len(b.paths[line.id]) > 1:
        tip += f", {len(b.paths[line.id])} branches"
    names = {ln.id: ln.name for ln in b.scene.lines}
    for hi, lo, node in b.swaps:
        if line.id in (hi, lo):
            other = names[lo if line.id == hi else hi]
            on = "over" if line.id == hi else "under"
            tip += f", swaps with {other} at {node} ({on})"
    if line.id in b.secondary:
        tip += f", primary to {b.secondary[line.id][0].name}"
    return tip


def junction_tip(j: Junction) -> str:
    def deg(d: Xy) -> str:
        return f"{math.degrees(math.atan2(-d[1], d[0])) % 360:.0f}"

    ends = ", ".join(
        f"{cid}.{'ab'[k]} {deg(j.heading[(cid, k)])}"
        + (f" to {deg(j.forced[(cid, k)])}" if j.forced_kind else "")
        + f" trim {j.trim.get((cid, k), 0.0):.0f} m"
        for cid, k in j.ends
    )
    through = "; ".join(f"through {a[0]}-{b[0]}" for a, b in j.through)
    trunk = f"; trunk {j.trunk[0]}" if j.trunk else ""
    return f"{j.node}: {j.kind}{trunk}{'; ' + through if through else ''}; deg {ends}"


def transfer_tip(pl: Placed) -> str:
    if pl.quadrant == "ring":
        return f"{pl.transfer.name}: arc on the stop circle between its bars"
    if pl.crossing is None:
        return f"{pl.transfer.name}: placed by hand"
    scores = ", ".join(f"{q} {n} stops {m:.0f} m" for q, (n, m) in pl.scores.items())
    return (
        f"{pl.transfer.name}: {pl.crossing.top} on top of {pl.crossing.under};"
        f" {pl.quadrant} emptiest ({scores})"
    )


def slot_line(sl: Slot) -> str:
    p, d = sl.p, sl.d
    a, b = at(p, d, 0, sl.lines[0][1]), at(p, d, 0, sl.lines[-1][1])
    return f"M{a[0]:.2f} {a[1]:.2f}L{b[0]:.2f} {b[1]:.2f}"


def slot_clips(sl: Slot, gid: str, pitch: float, params: dict) -> list[str]:
    """A clip path per spanned line: its band across the slot, the outer
    lines' bands open past the slot's round ends."""
    r = slot_reach(params)
    out = []
    last = len(sl.lines) - 1
    for i, (_, o) in enumerate(sl.lines):
        lo = o - pitch / 2 if i else o - r
        hi = o + pitch / 2 if i < last else o + r
        pts = [at(sl.p, sl.d, u, v) for u, v in ((-r, lo), (r, lo), (r, hi), (-r, hi))]
        d = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"
        out.append(f'<clipPath id="c-{gid}-{i}"><path d="{d}"/></clipPath>')
    return out


def slot_svg(sl: Slot, gid: str, tid: str, tip: str, params: dict) -> list[str]:
    """A white round-ended bar across the slot's lines, its border in each
    line's darker color where it crosses that line."""
    m, bw = params["marker"], params["border"]
    d = slot_line(sl)
    out = [
        f'<path d="{d}" stroke="{darker(line.color, params["darken"])}"'
        f' stroke-width="{2 * m + bw}" clip-path="url(#c-{gid}-{i})"/>'
        for i, (line, _) in enumerate(sl.lines)
    ]
    out.append(
        f'<path data-id="{tid}" data-tip="{tip}" d="{d}" stroke="#fff"'
        f' stroke-width="{max(0.0, 2 * m - bw)}"/>'
    )
    return out


def neighbors(
    ending: list[tuple[Line, float]], pitch: float
) -> list[list[tuple[Line, float]]]:
    """Lines ending together, sorted by offset, split where their slots are
    not next to each other."""
    groups: list[list[tuple[Line, float]]] = []
    for e in ending:
        if groups and abs(e[1] - groups[-1][-1][1] - pitch) < 1e-6:
            groups[-1].append(e)
        else:
            groups.append([e])
    return groups


def key(params: dict) -> list[Key]:
    w = 6
    dark = darker(BLUE, params["darken"])
    end = (
        f'<line x1="2" y1="7" x2="20" y2="7" stroke="{GREEN}" stroke-width="{w}"'
        ' stroke-linecap="round"/><circle cx="20" cy="7" r="2" fill="#fff"'
        f' stroke="{darker(GREEN, params["darken"])}" stroke-width="1"/>'
    )
    return [
        Key(
            line_swatch(BLUE, w),
            "line",
            "one service in its own color with a white casing on both sides;"
            " lines side by side share one casing of white between them",
        ),
        Key(
            dot_swatch("#fff", darker(BLUE, params["darken"])),
            "stop marker",
            "a white circle on each line at each stop it serves, ringed in the"
            " line's color made darker",
        ),
        Key(
            end,
            "terminus",
            "a line's rounded end at its last stop, each line its own; at a"
            " transfer, lines ending together are rounded on the outer corners"
            " and joined between them",
        ),
        Key(
            f'<line x1="2" y1="7" x2="26" y2="7" stroke="{BLUE}" stroke-width="{w}"/>'
            f'<path d="M11 4 A3 3 0 0 1 11 10" fill="none" stroke="#fff"'
            ' stroke-width="1.5"/><circle cx="20" cy="7" r="2.5" fill="#fff"'
            f' stroke="{dark}" stroke-width="1"/><circle cx="20" cy="7" r="1.2"'
            f' fill="{BLUE}"/>',
            "secondary service",
            "a line running on past its primary end, which keeps a white"
            " rounded seam; stops served only past it get a dot of its color",
        ),
        Key(
            f'<line x1="14" y1="2" x2="14" y2="12" stroke="{dark}"'
            ' stroke-width="7" stroke-linecap="round"/><line x1="14" y1="2" x2="14"'
            ' y2="12" stroke="#fff" stroke-width="5" stroke-linecap="round"/>',
            "transfer slot",
            "where two corridors cross and riders change: the markers of each"
            " corridor's stopping lines merged into one white bar, set off the"
            " crossing toward the emptiest quadrant",
        ),
        Key(
            '<defs><linearGradient id="key-arc"><stop offset="0"'
            f' stop-color="{BLUE}"/><stop offset="1" stop-color="{PURPLE}"/>'
            '</linearGradient></defs><path d="M2 12 A12 12 0 0 0 14 0"'
            ' fill="none" stroke="url(#key-arc)" stroke-width="3"/>',
            "corner arc",
            "joins a transfer's two near lines around the corner in its emptiest"
            " quadrant, fading from one line's color to the other's",
        ),
        Key(
            f'<line x1="14" y1="0" x2="14" y2="14" stroke="{ORANGE}"'
            ' stroke-width="4"/><line x1="2" y1="7" x2="26" y2="7" stroke="#fff"'
            f' stroke-width="7"/><line x1="2" y1="7" x2="26" y2="7" stroke="{RED}"'
            ' stroke-width="4"/>',
            "crossing",
            "the corridor with more trips through it is drawn on top, its"
            " casing cutting the other; no transfer unless a slot is drawn",
        ),
        Key(
            f'<path d="M2 3 H26" stroke="{BLUE}" stroke-width="3" fill="none"/>'
            f'<path d="M8 3 V8 L11 13" stroke="{ORANGE}" stroke-width="3"'
            ' fill="none" stroke-linejoin="round"/>',
            "forced turn",
            "at a T or a crossing, a corridor leaves at a right angle and bends"
            " back to its real heading past the junction's trim",
        ),
        Key(
            f'<path d="M2 4 C14 4 14 10 26 10" stroke="{YELLOW}" stroke-width="3"'
            ' fill="none"/><path d="M2 10 C14 10 14 4 26 4" stroke="#fff"'
            f' stroke-width="5" fill="none"/><path d="M2 10 C14 10 14 4 26 4"'
            f' stroke="{RED}" stroke-width="3" fill="none"/>',
            "slot swap",
            "two lines changing sides at a node; the one with more trips is"
            " drawn on top, its casing cutting the other",
        ),
        Key(
            dot_swatch("none", LABEL, 1, 3),
            "junction",
            "a node where corridors meet; its tip gives the kind (bend, fork, T,"
            " crossing), through pairs, headings and trims",
        ),
        Key(
            f'<circle cx="14" cy="7" r="6" fill="none" stroke="{LABEL}"'
            f' stroke-opacity="{REF_OPACITY}" stroke-dasharray="2 2"/>',
            "hub disk",
            "a hand-solved hub's disk; its tip gives the core axis and center",
        ),
        Key(
            line_swatch(LABEL, 2, opacity=REF_OPACITY),
            "real street",
            "the real street centerlines around a hand-solved hub, simplified",
        ),
        Key(
            f'<circle cx="14" cy="7" r="3" fill="none" stroke="{LABEL}"'
            f' stroke-opacity="{REF_OPACITY}"/>',
            "real stop",
            "where the stops inside a hand-solved hub's disk really are",
        ),
        Key(
            f'<text x="2" y="11" font-size="10" fill="{LABEL}">Ab</text>',
            "scene title",
            "names the hand-written scene below it",
        ),
    ]
