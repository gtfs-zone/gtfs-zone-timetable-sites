"""Stage `cuts`: the point-segment clearance on graph_corr's straight
corridors.

# Meaning
Whether graph_corr's corridors at its node positions are clean at these
widths between nodes. Fat shapes are disjoint iff their centerlines are at
least the two half widths apart, and two non-touching straight segments
are nearest at an endpoint of one. So in a planar drawing, corridors not
sharing a node are clean iff every node is far enough from every corridor
not at it. A failing clearance names a node too close to a corridor
passing it. What happens inside a node (corridors sharing it) is not
tested here.

# Calculation
- Widths: pitch = style.width + style.casing, casing = style.casing (both
  at view.zoom); a corridor of N lines is N x pitch + casing wide, half
  width h. A node's half width h_u is the largest of its corridors'.
- Clearance: for every node u and every corridor j not at u, the shortest
  segment from u to j's straight line. It fails if shorter than
  h_u + h_j.
- Issues: one `clearance` per failing node-corridor pair.
- Panel: corridors as gray bands at their width, nodes, each failing
  pair's shortest segment red.

# Example
At zoom 1 (width 10, casing 1: pitch 11 m) the 9-line corridor j174-j189
is 100 m wide; its line passes j188 within its half width (50 m) plus
j188's own: clearance j188-(j174-j189).
"""

from dataclasses import dataclass

import numpy as np
from markupsafe import escape

from sandbox.maps.geo import bounds
from sandbox.maps.graph import ISSUE, NODE, Graph, pad
from sandbox.maps.graph_corr import Corridors
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch
from sandbox.maps.style import Styled

BAND = "#ddd"

PARAMS = ()


@dataclass(frozen=True)
class Clear:
    node: str
    corridor: tuple[str, str]
    cut: tuple[tuple[float, float], tuple[float, float]]  # node to nearest point
    length: float
    need: float


@dataclass(frozen=True)
class Cuts:
    clear: list[Clear]
    pitch: float
    cas: float


def half_widths(g: Graph, pitch: float, cas: float) -> tuple[dict, dict]:
    """Half width per corridor, and per node the largest of its corridors'."""
    corr = {k: (len(e.routes) * pitch + cas) / 2 for k, e in g.edges.items()}
    node = dict.fromkeys(g.nodes, 0.0)
    for (a, b), h in corr.items():
        node[a] = max(node[a], h)
        node[b] = max(node[b], h)
    return corr, node


def test(g: Graph, pitch: float, cas: float) -> tuple[list[Clear], dict]:
    """Failing node-corridor pairs, and counts."""
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    pos = np.array([g.nodes[n].p for n in ids], dtype=float).reshape(-1, 2)
    edges = sorted(g.edges)
    hc, hn = half_widths(g, pitch, cas)
    ea = np.array([ix[a] for a, _ in edges], dtype=int)
    eb = np.array([ix[b] for _, b in edges], dtype=int)
    he = np.array([hc[e] for e in edges])
    hu = np.array([hn[n] for n in ids])

    # every node against every corridor not at it
    u, k = np.meshgrid(np.arange(len(ids)), np.arange(len(edges)), indexing="ij")
    u, k = u.ravel(), k.ravel()
    keep = (u != ea[k]) & (u != eb[k])
    u, k = u[keep], k[keep]

    a = pos[ea[k]]
    d = pos[eb[k]] - a
    t = np.einsum("ij,ij->i", pos[u] - a, d) / np.einsum("ij,ij->i", d, d)
    near = a + d * np.clip(t, 0, 1)[:, None]
    dist = np.hypot(*(near - pos[u]).T)
    need = hu[u] + he[k]
    bad = np.flatnonzero(dist < need)

    clear = [
        Clear(
            ids[u[j]],
            edges[k[j]],
            (tuple(pos[u[j]].tolist()), tuple(near[j].tolist())),
            float(dist[j]),
            float(need[j]),
        )
        for j in bad.tolist()
    ]
    clear.sort(key=lambda c: (c.node, c.corridor))
    counts = {
        "nodes": len(ids),
        "corridors": len(edges),
        "max lines": int(max((len(e.routes) for e in g.edges.values()), default=0)),
        "node-corridor pairs": len(u),
        "failing node-corridor pairs": len(clear),
    }
    return clear, counts


def issues(g: Graph, clear: list[Clear]) -> list[Issue]:
    out = []
    for c in clear:
        (a, b), n = c.corridor, c.node
        box = pad(bounds([g.nodes[n].p, g.nodes[a].p, g.nodes[b].p]))
        text = f"{n}-({a}-{b}): {c.length:.1f} m, half widths need {c.need:.1f} m"
        out.append(Issue("clearance", text, f"cut:{n}|{a}-{b}", box))
    return out


def bands(g: Graph, pitch: float, cas: float) -> list[str]:
    """Corridors as gray bands at their width."""
    parts = [f'<g fill="none" stroke="{BAND}" stroke-linecap="butt">']
    for (a, b), e in sorted(g.edges.items()):
        (ax, ay), (bx, by) = g.nodes[a].p, g.nodes[b].p
        w = len(e.routes) * pitch + cas
        tip = f"{a} - {b}: {len(e.routes)} lines, {w:.0f} m wide"
        parts.append(
            f'<path data-id="e:{escape(a)}|{escape(b)}" data-tip="{escape(tip)}"'
            f' stroke-width="{w:.1f}" d="M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}"/>'
        )
    parts.append("</g>")
    return parts


def panel(
    g: Graph, found: list[Issue], clear: list[Clear], pitch: float, cas: float
) -> str:
    parts = bands(g, pitch, cas)
    parts.append(f'<g fill="{NODE}">')
    for n in g.nodes.values():
        parts.append(
            f'<circle data-tip="{escape(n.id)}" cx="{n.p[0]:.1f}" cy="{n.p[1]:.1f}"'
            f' r="2"/>'
        )
    parts.append(f'</g><g stroke="{ISSUE}" stroke-width="2" stroke-linecap="round">')
    for c, i in zip(clear, found, strict=True):
        (x0, y0), (x1, y1) = c.cut
        parts.append(
            f'<path data-id="{escape(i.target)}" data-tip="{escape(i.text)}"'
            f' d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, raw: Raw, graph_corr: Corridors, style: Styled) -> Result:
    sp = style.params
    pitch, cas = sp["width"] + sp["casing"], sp["casing"]
    g = graph_corr.graph
    clear, stats = test(g, pitch, cas)
    found = issues(g, clear)
    key = [
        Key(line_swatch(BAND, 8), "corridor", "straight, N x pitch + casing wide"),
        Key(
            line_swatch(ISSUE, 2),
            "failing clearance",
            "a node to a corridor not at it, nearer than their two half widths",
        ),
        Key(dot_swatch(NODE, NODE, r=2), "node", "a kept node of graph_corr"),
    ]
    return Result(
        {"cuts": panel(g, found, clear, pitch, cas)},
        stats,
        found,
        Cuts(clear, pitch, cas),
        raw.frame,
        key={"cuts": key},
    )


STAGE = Stage("cuts", PARAMS, ("raw", "graph_corr", "style"), run, __doc__)
