"""Stage `graph_layout` (branch graph): graph_corr's kept nodes moved so
every corridor has room for the turns its lines make.

# Meaning
The corridor graph laid out for drawing: each kept node moves from its
real position as little as it can while every corridor is long enough for
the turns at both its ends, and corridors sharing no node are not near
and parallel. A turn's room grows as the turn sharpens, so the solve can
open a hairpin instead of stretching its corridors. Stops stay at their
fractions along the moved corridors; the real paths show faint
underneath, to see what the moves cost.

# Calculation
- Turns: graph_style's drawing of the current layout; at each free node,
  each line's turn from one corridor end to another with its radius r and
  S, as Built's free cuts take them. An end at any other node keeps its
  drawn cut.
- Solve: scipy `least_squares` over the kept nodes' positions, residuals
  in m:
  - hold x each node's move from its real position, per axis;
  - each corridor's shortfall from its need: the cut at each end (the
    most any turn there needs, r x tan(turn / 2), plus the S on the
    branch end, from the current positions) summed, plus 1 m, at least
    min_edge;
  - each two corridors sharing no node within min_angle of the same
    heading: at 11 points along the shorter, how far each is inside near
    of the other.
- Rounds: draw, take turns and nearby corridor pairs, solve; again while
  graph_style's `room` count drops.
- Issues: stage graph's on the moved corridors (`angle` only measured),
  and graph_style's on its drawing of them.
- Panels: `layout`, graph_corr's panel on the moved nodes with a thin line
  from each moved node's real position; `style`, graph_style's drawing.

# Example
Two corridors 17 deg apart at a node, with a line turning from one onto
the other (a 163 deg turn), need 6.7 r each; the solve spreads them
until both are long enough for their now gentler turn.
"""

import math
from collections import defaultdict
from dataclasses import replace

import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import draw, graph_style
from sandbox.maps import graph as plain
from sandbox.maps.geo import foot
from sandbox.maps.graph import Graph, Node
from sandbox.maps.graph_corr import Corridors, panel
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Key, Result, Stage, line_swatch
from sandbox.maps.style import Styled

PARAMS = (
    *plain.PARAMS,
    *graph_style.PARAMS,
    Param(
        "hold",
        "float",
        0.05,
        0,
        10,
        help="weight of a node's move from its real position against the rules",
        doc="""
        # Meaning
        How strongly each kept node stays at its real position. Low lets
        the rules win with large moves; high keeps the real positions and
        leaves issues.

        # Calculation
        - Residual per node and axis: hold x its move in m, next to the
          rules' shortfalls in m.

        # Example
        At 0.05, a 10 m room shortfall is worth a 200 m move of one node.
        """,
    ),
)

MOVE = "#1f77b4"
SAMPLES = plain.SAMPLES
MIN_RAD = math.radians(1.0)  # corridors closer than this cut as if 1 deg apart

End = tuple[str, int]  # corridor id, 0 at its first node or 1 at its second
# At node n, the turn from the corridor to u onto the one to v: radius and
# the S added on this end.
Turn = tuple[str, str, str, float, float]


def moved(cs: Corridors, pos: dict[str, tuple[float, float]]) -> Corridors:
    """cs with its kept nodes at pos, deviations from the new lines."""
    g = cs.graph
    nodes = {n: Node(n, pos[n], v.stops, set(v.routes)) for n, v in g.nodes.items()}
    out = {}
    for k, c in cs.corridors.items():
        a, b = pos[c.a], pos[c.b]
        pts = [cs.real.nodes[n].p for n in c.path[1:-1]]
        dev = max((foot(q, a, b)[0] for q in pts), default=0.0)
        out[k] = replace(c, deviation=dev)
    return Corridors(Graph(nodes, g.edges, g.walks), out, cs.real)


def ends(
    drawn: Result, cs: Corridors
) -> tuple[dict[End, float], dict[End, list[Turn]]]:
    """Per corridor end from graph_style's drawing: the cut at a node that
    is not free, and the turns through it at a free node."""
    b = drawn.data
    key = {graph_style.cid(k): k for k in cs.corridors}

    def nodes(e: End) -> tuple[str, str]:
        """The end's node and its corridor's other node."""
        a, z = key[e[0]]
        return (z, a) if e[1] else (a, z)

    fixed: dict[End, float] = {}
    turns: dict[End, list[Turn]] = defaultdict(list)
    for (_, e), v in b.cut.items():
        fixed[e] = max(fixed.get(e, 0.0), v)
    for j in b.junctions.values():
        if j.kind != "free":
            continue
        for line, _, x, y in b.link_tuples(j.node):
            r = max(b.geo.radius[x[0]], b.geo.radius[y[0]])
            s = draw.s_length(b.geo.v_in(x, line) - b.geo.v_out(y, line), r)
            branch = x if len(b.geo.offsets[x[0]]) < len(b.geo.offsets[y[0]]) else y
            n, u = nodes(x)
            v = nodes(y)[1]
            for e in (x, y):
                turns[e].append((n, u, v, r, s if e == branch else 0.0))
                fixed.pop(e, None)
    return fixed, turns


def solve(
    cs: Corridors,
    real: dict[str, tuple[float, float]],
    fixed: dict[End, float],
    turns: dict[End, list[Turn]],
    params: dict,
) -> dict[str, tuple[float, float]]:
    """The kept nodes' positions after one least_squares solve from cs."""
    g = cs.graph
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    x0 = np.array([c for n in ids for c in g.nodes[n].p])
    r0 = np.array([c for n in ids for c in real[n]])
    hold, near, min_edge = params["hold"], params["near"], params["min_edge"]
    keys = sorted(cs.corridors)
    cids = [graph_style.cid(k) for k in keys]
    pairs = sorted(plain.candidates(g, max(near, 100.0)))

    def p(x: np.ndarray, n: str) -> np.ndarray:
        i = 2 * ix[n]
        return x[i : i + 2]

    def cut(x: np.ndarray, e: End) -> float:
        out = fixed.get(e, 0.0)
        for n, u, v, r, s in turns.get(e, ()):
            d1, d2 = p(x, u) - p(x, n), p(x, v) - p(x, n)
            ang = math.atan2(abs(d1[0] * d2[1] - d1[1] * d2[0]), float(d1 @ d2))
            # Turn = 180 deg - ang; its tangent length is r x tan(turn / 2).
            ang = max(ang, MIN_RAD)
            out = max(out, r / math.tan(ang / 2) + s)
        return out

    def residuals(x: np.ndarray) -> np.ndarray:
        out = list(hold * (x - r0))
        for k, c in zip(keys, cids, strict=True):
            need = max(min_edge, cut(x, (c, 0)) + cut(x, (c, 1)) + 1.0)
            length = float(np.linalg.norm(p(x, k[1]) - p(x, k[0])))
            out.append(max(0.0, need - length))
        for k1, k2 in pairs:
            a, b = tuple(p(x, k1[0])), tuple(p(x, k1[1]))
            c, d = tuple(p(x, k2[0])), tuple(p(x, k2[1]))
            turn = abs((plain.heading(a, b) - plain.heading(c, d) + 90) % 180 - 90)
            if math.dist(a, b) > math.dist(c, d):
                a, b, c, d = c, d, a, b
            for i in range(SAMPLES):
                if turn > params["min_angle"]:
                    out.append(0.0)
                    continue
                t = i / (SAMPLES - 1)
                q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                out.append(max(0.0, near - foot(q, c, d)[0]))
        return np.array(out)

    rows = 2 * len(ids) + len(keys) + SAMPLES * len(pairs)
    sparsity = lil_matrix((rows, len(x0)), dtype=int)
    row = 0

    def mark(nodes: set[str], n_rows: int = 1) -> None:
        nonlocal row
        for r in range(row, row + n_rows):
            for n in nodes:
                sparsity[r, 2 * ix[n]] = sparsity[r, 2 * ix[n] + 1] = 1
        row += n_rows

    for n in ids:
        sparsity[row, 2 * ix[n]] = 1
        sparsity[row + 1, 2 * ix[n] + 1] = 1
        row += 2
    for k, c in zip(keys, cids, strict=True):
        mark(
            {*k}
            | {n for e in ((c, 0), (c, 1)) for t in turns.get(e, ()) for n in t[:3]}
        )
    for k1, k2 in pairs:
        mark({*k1, *k2}, SAMPLES)

    fit = least_squares(residuals, x0, jac_sparsity=sparsity, method="trf")
    return {
        n: (float(fit.x[2 * i]), float(fit.x[2 * i + 1])) for i, n in enumerate(ids)
    }


def run(
    params: dict, feed: Feed, raw: Raw, graph_corr: Corridors, style: Styled
) -> Result:
    real = {n: v.p for n, v in graph_corr.graph.nodes.items()}
    cs = graph_corr
    drawn = graph_style.run(params, feed, raw, cs, style)
    room0 = drawn.stats["room issues"]
    rounds = 0
    while True:
        pos = solve(cs, real, *ends(drawn, cs), params)
        nxt = moved(cs, pos)
        nxt_drawn = graph_style.run(params, feed, raw, nxt, style)
        rounds += 1
        if rounds > 1 and nxt_drawn.stats["room issues"] >= drawn.stats["room issues"]:
            break
        cs, drawn = nxt, nxt_drawn
        if not drawn.stats["room issues"]:
            break

    g = cs.graph
    issues = plain.measure(g, params) + drawn.issues
    flagged = {i.target for i in issues if i.target}
    moves = sorted(math.dist(real[n], g.nodes[n].p) for n in g.nodes)
    devs = sorted(c.deviation for c in cs.corridors.values())
    parts = [f'<g stroke="{MOVE}" stroke-width="1">']
    for n in sorted(g.nodes):
        (x0, y0), (x1, y1) = real[n], g.nodes[n].p
        if math.dist((x0, y0), (x1, y1)) > 1:
            parts.append(f'<path d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}"/>')
    parts.append("</g>")
    stats = (
        {
            "rounds": rounds,
            "room before": room0,
            "nodes moved over 1 m": sum(m > 1 for m in moves),
            "move max": round(moves[-1], 1) if moves else 0.0,
            "move median": round(moves[len(moves) // 2], 1) if moves else 0.0,
            "deviation max": round(devs[-1], 1) if devs else 0.0,
            "corridors over 30 m off": sum(d > 30 for d in devs),
        }
        | {k: sum(i.kind == k for i in issues) for k in plain.KINDS}
        | {f"style {k}": v for k, v in drawn.stats.items()}
    )
    key = [
        Key(
            line_swatch(MOVE, 1),
            "move",
            "from a kept node's real position to its laid-out one",
        ),
    ]
    return Result(
        {
            "layout": panel(cs, feed, params, flagged) + "".join(parts),
            "style": drawn.panels["style"],
        },
        stats,
        issues,
        cs,
        raw.frame,
        key={"layout": key, "style": drawn.key["style"]},
    )


STAGE = Stage(
    "graph_layout",
    PARAMS,
    ("feed", "raw", "graph_corr", "style"),
    run,
    __doc__,
    branch="graph",
)
