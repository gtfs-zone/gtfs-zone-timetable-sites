"""Corridor lanes as SVG: each route's spans per corridor, cut at its hub
cuts, drawn as casing, caps and color."""

from markupsafe import escape

from sandbox.maps import draw
from sandbox.maps.corridors import Corridors
from sandbox.maps.draw import Seg, end_cap, path_d
from sandbox.maps.geo import Xy
from sandbox.maps.geom import End, neg

CASING_COLOR = "#ffffff"


def lanes_at(
    c: Corridors, cut: dict[tuple[str, End], float], trim: dict[End, float]
) -> dict[str, dict[str, list[tuple[float, float]]]]:
    """Each route's matched spans per corridor: a span end the route is cut
    at runs to its cut, other span ends are clipped to the trim; spans left
    empty are dropped."""
    lanes: dict[str, dict[str, list[tuple[float, float]]]] = {}
    for cid, by_route in c.spans.items():
        length = c.tracks[cid].length
        lanes[cid] = {}
        for r, ivs in by_route.items():
            lo0 = cut.get((r, (cid, 0)), trim.get((cid, 0), 0.0))
            hi1 = length - cut.get((r, (cid, 1)), trim.get((cid, 1), 0.0))
            ivs = sorted(ivs)
            out = []
            for i, (lo, hi) in enumerate(ivs):
                if i == 0 and (r, (cid, 0)) in cut:
                    lo = lo0
                if i == len(ivs) - 1 and (r, (cid, 1)) in cut:
                    hi = hi1
                lo, hi = max(lo, lo0), min(hi, hi1)
                if hi - lo > 1e-6:
                    out.append((lo, hi))
            lanes[cid][r] = out
    return lanes


def cap_paths(
    p: Xy, d: Xy, o: float, w: float, cas: float
) -> tuple[str, str]:  # fmt: skip
    """Casing and color outlines of a round end at p heading d, o left of d."""
    casing = end_cap(p, d, o - w / 2 - cas, o + w / 2 + cas, w / 2 + cas, True, True)
    color = end_cap(p, d, o - w / 2, o + w / 2, w / 2, True, True)
    return path_d(casing, True), path_d(color, True)


def lines_layer(
    c: Corridors,
    lanes: dict[str, dict[str, list[tuple[float, float]]]],
    connectors: dict[int, list[tuple[str, End, End, list[Seg]]]],
    order: dict[int, list[str]],
    linked: set[tuple[str, End]],
    names: dict[str, str],
    color: dict[str, str],
    style: dict,
    edge: float,
) -> tuple[list[str], int, list[tuple[str, str, float, float]]]:
    """The routes' lanes, caps and connectors as SVG parts, the connector
    count and the lanes ending inside a collapsed corner (corridor, route,
    s from, s to). A lane end gets a cap unless (route, end) is linked."""
    sk = c.ordered.matched.skeleton
    w, cas = style["width"], style["casing"]
    x0, y0, x1, y1 = sk.grid.box()
    lane_d: list[tuple[str, str]] = []
    broken: list[tuple[str, str, float, float]] = []
    caps: list[tuple[str, str, str]] = []  # route, casing d, color d
    for cid, by_route in lanes.items():
        tr = c.tracks[cid]
        for r, ivs in by_route.items():
            o = c.offset(cid, r)
            for i, (lo, hi) in enumerate(ivs):
                try:
                    segs = draw.lane(tr, o, lo, hi)
                except ValueError:
                    broken.append((cid, r, lo, hi))
                    continue
                if segs:
                    lane_d.append((r, path_d(segs)))
                for k, s, first in ((0, lo, i == 0), (1, hi, i == len(ivs) - 1)):
                    if first and (r, (cid, k)) in linked:
                        continue
                    p, t = tr.frame(s)
                    px, py = p
                    if min(px - x0, x1 - px, py - y0, y1 - py) < edge:
                        continue
                    d = t if k else neg(t)
                    caps.append((r, *cap_paths(p, d, o if k else -o, w, cas)))
    parts = [
        f'<g fill="none" stroke="{CASING_COLOR}" stroke-width="{w + 2 * cas}"'
        ' stroke-linecap="butt" stroke-linejoin="round">',
    ]
    parts += [f'<path d="{d}"/>' for _, d in lane_d]
    parts.append(f'</g><g fill="{CASING_COLOR}">')
    parts += [f'<path d="{d}"/>' for _, d, _ in caps]
    parts.append(
        f'</g><g fill="none" stroke-width="{w}" stroke-linecap="butt"'
        ' stroke-linejoin="round">'
    )
    parts += [
        f'<path data-id="r:{escape(r)}" data-tip="{escape(names[r])}"'
        f' stroke="{color[r]}" d="{d}"/>'
        for r, d in lane_d
    ]
    parts.append("</g><g>")
    parts += [
        f'<path data-id="r:{escape(r)}" data-tip="{escape(names[r])}"'
        f' fill="{color[r]}" d="{d}"/>'
        for r, _, d in caps
    ]
    parts.append('</g><g fill="none" stroke-linecap="butt" stroke-linejoin="round">')
    count = 0
    for node, links in sorted(connectors.items()):
        for r in order[node]:
            ds = [path_d(segs) for lr, _, _, segs in links if lr == r and segs]
            count += len(ds)
            parts += [
                f'<path d="{d}" stroke="{CASING_COLOR}" stroke-width="{w + 2 * cas}"/>'
                for d in ds
            ]
            parts += [
                f'<path data-id="r:{escape(r)}" data-tip="{escape(names[r])}"'
                f' d="{d}" stroke="{color[r]}" stroke-width="{w}"/>'
                for d in ds
            ]
    parts.append("</g>")
    return parts, count, broken
