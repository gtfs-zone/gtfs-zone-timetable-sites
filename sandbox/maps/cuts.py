"""Stage `cuts`: the cut test with pins on graph_corr's straight corridors.

# Meaning
Whether graph_corr's topology at its node positions leaves room for a
clean drawing at these widths (topological routing: drawable iff every cut
between two features is at least as wide as the lines that must cross it).
The features are pins, as in circuit board routing: per corridor at each of
its nodes, a bar through the node across the corridor, as wide as its
bundle. A failing cut names two nodes too close for the lines between them,
a failing clearance a node too close to a corridor passing it.

# Calculation
- Widths: pitch = scale x (style.width + style.casing), casing = scale x
  style.casing; a corridor of N lines is N x pitch + casing wide.
- Pins: one per corridor end, a segment through the node along the
  corridor's normal, as long as the corridor is wide.
- Cuts: for every two pins of different nodes, the shortest segment
  between them. Pins of one node are not cut against each other.
- A cut's lines: the routes of every corridor crossing it, other than the
  corridors at its two nodes. It fails if they need more than its length
  (N x pitch + casing), or if its two pins touch (a collision).
- Clearance: for every pin and every corridor not at the pin's node, the
  pin clipped to the strip between the corridor's end bars (a band ends
  flat at its pins; a pin outside the strip is not tested), and the
  shortest segment from it to the corridor's straight line. It fails if
  shorter than the corridor's half width plus pitch x the routes of the
  corridors crossing it, other than those at the pin's node and the
  corridor itself (bands' clearance with every crossing corridor stacked).
- Issues: one per failing node pair at its worst cut (most negative
  slack, length minus need): `collision` if any of its pins touch, else
  `cut`; one per failing node-corridor pair at its worst pin,
  `clearance`.
- Panel: corridors as gray bands at their width, pins as dark bars, the
  pins of collisions orange, each failing pair's worst cut red (a dot where
  a pin touches a corridor's line).

# Example
At scale 1 (width 10, casing 1: pitch 11 m), j426's corridor to j417 has 9
lines, so its pin is 100 m long; 148 is 43 m from j426, so a pin of 148
touches it: collision 148-j426. The 9-line corridor j174-j189 is 100 m wide
and its line passes 0.6 m from a pin of j188, which needs 50 m: clearance
j188-(j174-j189).
"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import shapely
from markupsafe import escape

from sandbox.maps.geo import bounds
from sandbox.maps.graph import ISSUE, NODE, Graph, pad
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

BAND = "#ddd"
COLLIDE = "#f39200"

PARAMS = (
    Param(
        "scale",
        "float",
        1.0,
        0.1,
        16,
        unit="x",
        help="widths as scale x the style's width and casing, as zooming out",
        doc="""
        # Meaning
        How wide the lines are against the node positions, as a zoom out: at
        2 every line is twice the style's width on the same graph, as if the
        map were shown at half the scale.

        # Calculation
        - pitch = scale x (style.width + style.casing), casing = scale x
          style.casing.
        - A corridor of N lines is N x pitch + casing wide; its pins are as
          long, and a cut crossed by N lines needs N x pitch + casing.

        # Example
        style.width 10 and casing 1 at scale 2: pitch 22 m, casing 2 m, a
        3-line corridor 68 m wide.
        """,
    ),
)


@dataclass(frozen=True)
class Failing:
    a: str
    b: str
    collision: bool
    pin: int  # index of the worst cut's pin pair
    cut: tuple[tuple[float, float], tuple[float, float]]
    length: float
    lines: int
    need: float


@dataclass(frozen=True)
class Clear:
    node: str
    corridor: tuple[str, str]
    cut: tuple[tuple[float, float], tuple[float, float]]
    length: float
    lines: int
    need: float


@dataclass(frozen=True)
class Cuts:
    pins: dict  # test()'s pins
    failing: list[Failing]
    clear: list[Clear]
    pitch: float
    cas: float


def crossing_lines(
    p0: np.ndarray,
    p1: np.ndarray,
    pos: np.ndarray,
    ea: np.ndarray,
    eb: np.ndarray,
    lines: np.ndarray,
    at: tuple[np.ndarray, ...],
    skip: np.ndarray | None = None,
) -> np.ndarray:
    """Per cut p0-p1, the lines of the corridors crossing it at a point inside
    both, other than corridors at the cut's nodes `at` and corridor `skip`."""
    N = np.zeros(len(p0))
    d = p1 - p0
    for k in range(len(ea)):
        q0, q1 = pos[ea[k]], pos[eb[k]]
        e = q1 - q0
        o1 = d[:, 0] * (q0[1] - p0[:, 1]) - d[:, 1] * (q0[0] - p0[:, 0])
        o2 = d[:, 0] * (q1[1] - p0[:, 1]) - d[:, 1] * (q1[0] - p0[:, 0])
        o3 = e[0] * (p0[:, 1] - q0[1]) - e[1] * (p0[:, 0] - q0[0])
        o4 = e[0] * (p1[:, 1] - q0[1]) - e[1] * (p1[:, 0] - q0[0])
        x = (o1 * o2 < 0) & (o3 * o4 < 0)
        for c in at:
            x &= (c != ea[k]) & (c != eb[k])
        if skip is not None:
            x &= skip != k
        N[x] += lines[k]
    return N


def test(g: Graph, pitch: float, cas: float) -> tuple[dict, list[Failing], dict]:
    """Pins, failing node pairs at their worst cuts, and counts."""
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    pos = np.array([g.nodes[n].p for n in ids])
    edges = sorted(g.edges)
    lines = np.array([len(g.edges[e].routes) for e in edges])
    ea = np.array([ix[a] for a, _ in edges])
    eb = np.array([ix[b] for _, b in edges])

    # pins: node pn, corridor pe, half bar along the corridor's normal
    pn = np.concatenate([ea, eb])
    pe = np.concatenate([np.arange(len(edges))] * 2)
    d = pos[eb] - pos[ea]
    d = d / np.hypot(*d.T)[:, None]
    normal = np.concatenate([np.stack([-d[:, 1], d[:, 0]], axis=1)] * 2)
    h = (lines * pitch + cas) / 2
    half = (normal * h[pe][:, None])[:, None, :]
    ends = pos[pn][:, None, :] + np.concatenate([-half, half], axis=1)
    bars = shapely.linestrings(ends)

    pu, pv = np.triu_indices(len(pn), 1)
    other = pn[pu] != pn[pv]
    pu, pv = pu[other], pv[other]
    cu, cv = pn[pu], pn[pv]
    cuts = shapely.shortest_line(bars[pu], bars[pv])
    L = shapely.length(cuts)
    hit = shapely.intersects(bars[pu], bars[pv])

    xy = shapely.get_coordinates(cuts).reshape(-1, 2, 2)
    N = crossing_lines(xy[:, 0], xy[:, 1], pos, ea, eb, lines, (cu, cv))
    need = np.where(N > 0, N * pitch + cas, 0)
    # a collision fails even with no lines between the pins
    slack = np.where(hit, np.minimum(L - need, -1e-9), L - need)

    bad = np.flatnonzero(slack < 0)
    by_pair: dict[tuple[int, int], list[int]] = defaultdict(list)
    for j in bad.tolist():
        by_pair[(min(cu[j], cv[j]), max(cu[j], cv[j]))].append(j)
    failing = []
    for (a, b), js in sorted(by_pair.items()):
        j = min(js, key=lambda k: slack[k])
        failing.append(
            Failing(
                ids[a],
                ids[b],
                bool(hit[js].any()),
                j,
                (tuple(xy[j, 0]), tuple(xy[j, 1])),
                float(L[j]),
                int(N[j]),
                float(need[j]),
            )
        )
    pins = {
        "ends": ends,
        "node": [ids[i] for i in pn],
        "corridor": [edges[i] for i in pe],
        "lines": lines[pe],
        "collide": set(pu[hit].tolist()) | set(pv[hit].tolist()),
        "pair": (pu, pv),
    }
    counts = {
        "nodes": len(ids),
        "corridors": len(edges),
        "pins": len(pn),
        "pin cuts": len(cuts),
        "failing cuts": len(bad),
        "failing node pairs": len(failing),
        "collisions": sum(f.collision for f in failing),
        "max lines": int(lines.max()),
    }
    return pins, failing, counts


def clearance(
    g: Graph, pins: dict, pitch: float, cas: float
) -> tuple[list[Clear], dict]:
    """Failing node-corridor pairs at their worst pin-to-corridor cuts, and
    counts. Each pin is clipped to the strip between a corridor's end bars."""
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    pos = np.array([g.nodes[n].p for n in ids])
    edges = sorted(g.edges)
    lines = np.array([len(g.edges[e].routes) for e in edges])
    ea = np.array([ix[a] for a, _ in edges])
    eb = np.array([ix[b] for _, b in edges])
    pn = np.array([ix[n] for n in pins["node"]])
    ends = pins["ends"]

    # every pin against every corridor not at its node
    pi, k = np.meshgrid(np.arange(len(pn)), np.arange(len(edges)), indexing="ij")
    pi, k = pi.ravel(), k.ravel()
    keep = (pn[pi] != ea[k]) & (pn[pi] != eb[k])
    pi, k = pi[keep], k[keep]

    # clip the pin to t in [0, length] along the corridor (it ends flat)
    a = pos[ea[k]]
    d = pos[eb[k]] - a
    length = np.hypot(*d.T)
    u = d / length[:, None]
    b0, b1 = ends[pi, 0], ends[pi, 1]
    t0 = np.einsum("ij,ij->i", b0 - a, u)
    t1 = np.einsum("ij,ij->i", b1 - a, u)
    # a pin across the corridor (t1 == t0) is kept whole or dropped
    across = t1 == t0
    dt = np.where(across, 1.0, t1 - t0)
    s0 = np.where(across, 0.0, -t0 / dt)
    s1 = np.where(across, 1.0, (length - t0) / dt)
    lo = np.clip(np.minimum(s0, s1), 0, 1)
    hi = np.clip(np.maximum(s0, s1), 0, 1)
    inside = np.where(across, (t0 >= 0) & (t0 <= length), hi > lo)
    pi, k, lo, hi, b0, b1 = (v[inside] for v in (pi, k, lo, hi, b0, b1))
    c0 = b0 + (b1 - b0) * lo[:, None]
    c1 = b0 + (b1 - b0) * hi[:, None]

    segs = shapely.linestrings(np.stack([pos[ea], pos[eb]], axis=1))
    clipped = shapely.linestrings(np.stack([c0, c1], axis=1))
    cuts = shapely.shortest_line(clipped, segs[k])
    L = shapely.length(cuts)
    xy = shapely.get_coordinates(cuts).reshape(-1, 2, 2)
    N = crossing_lines(xy[:, 0], xy[:, 1], pos, ea, eb, lines, (pn[pi],), k)
    need = (lines[k] * pitch + cas) / 2 + N * pitch
    slack = L - need

    worst: dict[tuple[int, int], int] = {}
    for j in np.flatnonzero(slack < 0).tolist():
        key = (int(pn[pi[j]]), int(k[j]))
        if key not in worst or slack[j] < slack[worst[key]]:
            worst[key] = j
    clear = [
        Clear(
            ids[n],
            edges[e],
            (tuple(xy[j, 0]), tuple(xy[j, 1])),
            float(L[j]),
            int(N[j]),
            float(need[j]),
        )
        for (n, e), j in sorted(worst.items(), key=lambda x: (ids[x[0][0]], x[0][1]))
    ]
    counts = {
        "pin-corridor cuts": len(cuts),
        "failing pin-corridor cuts": int((slack < 0).sum()),
        "failing node-corridor pairs": len(clear),
    }
    return clear, counts


def issues(
    g: Graph, pins: dict, failing: list[Failing], clear: list[Clear]
) -> list[Issue]:
    pu, pv = pins["pair"]
    out = []
    for f in failing:
        pa, pb = g.nodes[f.a].p, g.nodes[f.b].p
        box = pad(bounds([pa, pb, *f.cut]))
        target = f"cut:{f.a}|{f.b}"
        if f.collision:
            gap = float(np.hypot(pa[0] - pb[0], pa[1] - pb[1]))
            wa, wb = (
                float(np.hypot(*(pins["ends"][p][1] - pins["ends"][p][0])))
                for p in (pu[f.pin], pv[f.pin])
            )
            text = (
                f"{f.a}-{f.b}: pins touch, nodes {gap:.0f} m apart,"
                f" bars {wa:.0f} m and {wb:.0f} m"
            )
            out.append(Issue("collision", text, target, box))
        else:
            text = (
                f"{f.a}-{f.b}: cut {f.length:.0f} m, {f.lines} lines need"
                f" {f.need:.0f} m, {f.need - f.length:.0f} m short"
            )
            out.append(Issue("cut", text, target, box))
    for c in clear:
        (a, b), n = c.corridor, c.node
        box = pad(bounds([g.nodes[n].p, g.nodes[a].p, g.nodes[b].p, *c.cut]))
        text = (
            f"{n}-({a}-{b}): cut {c.length:.1f} m, half width"
            f" + {c.lines} lines need {c.need:.1f} m"
        )
        out.append(Issue("clearance", text, f"cut:{n}|{a}-{b}", box))
    return out


def panel(
    g: Graph,
    pins: dict,
    failing: list[Failing],
    clear: list[Clear],
    found: list[Issue],
    pitch: float,
    cas: float,
) -> str:
    parts = [f'<g fill="none" stroke="{BAND}" stroke-linecap="butt">']
    for _, e in sorted(g.edges.items()):
        (ax, ay), (bx, by) = g.nodes[e.a].p, g.nodes[e.b].p
        w = len(e.routes) * pitch + cas
        tip = f"{e.a} - {e.b}: {len(e.routes)} lines, {w:.0f} m wide"
        parts.append(
            f'<path data-id="e:{escape(e.a)}|{escape(e.b)}" data-tip="{escape(tip)}"'
            f' stroke-width="{w:.1f}" d="M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}"/>'
        )
    parts.append(f'</g><g stroke="{NODE}" stroke-width="1.5" stroke-linecap="butt">')
    for i, ((x0, y0), (x1, y1)) in enumerate(pins["ends"]):
        a, b = pins["corridor"][i]
        n = pins["node"][i]
        tip = (
            f"pin of {n} on {a} - {b}: {pins['lines'][i]} lines,"
            f" {np.hypot(x1 - x0, y1 - y0):.0f} m"
        )
        color = f' stroke="{COLLIDE}"' if i in pins["collide"] else ""
        parts.append(
            f'<path data-tip="{escape(tip)}"{color}'
            f' d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/>'
        )
    parts.append(f'</g><g fill="{NODE}">')
    for n in g.nodes.values():
        parts.append(
            f'<circle data-tip="{escape(n.id)}" cx="{n.p[0]:.1f}" cy="{n.p[1]:.1f}"'
            f' r="2"/>'
        )
    parts.append(f'</g><g stroke="{ISSUE}" stroke-width="2" stroke-linecap="round">')
    drawn = [f.cut for f in failing] + [c.cut for c in clear]
    for ((x0, y0), (x1, y1)), i in zip(drawn, found, strict=True):
        parts.append(
            f'<path data-id="{escape(i.target)}" data-tip="{escape(i.text)}"'
            f' d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, raw: Raw, graph_corr: Corridors, style: Styled) -> Result:
    sp, k = style.params, params["scale"]
    pitch, cas = k * (sp["width"] + sp["casing"]), k * sp["casing"]
    g = graph_corr.graph
    pins, failing, stats = test(g, pitch, cas)
    clear, more = clearance(g, pins, pitch, cas)
    stats |= more
    found = issues(g, pins, failing, clear)
    key = [
        Key(line_swatch(BAND, 8), "corridor", "straight, N x pitch + casing wide"),
        Key(
            line_swatch(NODE, 2),
            "pin",
            "a bar across a corridor at its node, as wide as the corridor",
        ),
        Key(line_swatch(COLLIDE, 2), "colliding pin", "touches a pin of another node"),
        Key(
            line_swatch(ISSUE, 2),
            "failing cut",
            "a failing pair's worst cut (two nodes' pins, or a pin and a"
            " corridor): its lines need more than its length",
        ),
        Key(dot_swatch(NODE, NODE, r=2), "node", "a kept node of graph_corr"),
    ]
    return Result(
        {"cuts": panel(g, pins, failing, clear, found, pitch, cas)},
        stats,
        found,
        Cuts(pins, failing, clear, pitch, cas),
        raw.frame,
        key={"cuts": key},
    )


STAGE = Stage("cuts", PARAMS, ("raw", "graph_corr", "style"), run, __doc__)
