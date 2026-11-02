"""Stage `graph_layout`: graph_corr's kept nodes moved so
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
  Residuals and their sparse Jacobian are computed in numpy, the
  Jacobian analytically (at a max, the derivative of the larger side;
  0 where a shortfall is 0).
- Rounds: draw, take turns and nearby corridor pairs, solve; again while
  graph_style's `room` count drops.
- Issues: graph.py's on the moved corridors (`angle` only measured),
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
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import coo_matrix, csr_matrix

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


@dataclass(frozen=True)
class Layout:
    corridors: Corridors  # graph_corr's, kept nodes moved
    params: dict  # this stage's, graph_style's among them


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


def system(
    cs: Corridors,
    real: dict[str, tuple[float, float]],
    fixed: dict[End, float],
    turns: dict[End, list[Turn]],
    params: dict,
) -> tuple[list[str], np.ndarray, Callable, Callable]:
    """The kept node ids, their start positions, and the solve's residuals
    and sparse Jacobian as functions of the flat positions."""
    g = cs.graph
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    x0 = np.array([c for n in ids for c in g.nodes[n].p])
    r0 = np.array([c for n in ids for c in real[n]])
    hold, near, min_edge = params["hold"], params["near"], params["min_edge"]
    min_angle = params["min_angle"]
    keys = sorted(cs.corridors)
    cids = [graph_style.cid(k) for k in keys]
    pairs = sorted(plain.candidates(g, max(near, 100.0)))
    nn, nc, npr = len(ids), len(keys), len(pairs)

    # corridor ends: index 2 x corridor + side
    ka = np.array([ix[k[0]] for k in keys], dtype=int)
    kb = np.array([ix[k[1]] for k in keys], dtype=int)
    fix = np.array([fixed.get((c, side), 0.0) for c in cids for side in (0, 1)])
    flat = [
        (2 * i + side, ix[n], ix[u], ix[v], r, s)
        for i, c in enumerate(cids)
        for side in (0, 1)
        for n, u, v, r, s in turns.get((c, side), ())
    ]
    t_end, t_n, t_u, t_v = (np.array([t[j] for t in flat], dtype=int) for j in range(4))
    t_r, t_s = (np.array([t[j] for t in flat], dtype=float) for j in (4, 5))
    # pairs' nodes, sample fractions
    pa, pb, pc, pd = (
        np.array([ix[p[i][j]] for p in pairs], dtype=int).reshape(npr)
        for i, j in ((0, 0), (0, 1), (1, 0), (1, 1))
    )
    ts = np.linspace(0.0, 1.0, SAMPLES)
    row_c = 2 * nn
    row_p = row_c + nc

    def turn_parts(pts: np.ndarray) -> tuple:
        d1, d2 = pts[t_u] - pts[t_n], pts[t_v] - pts[t_n]
        cr = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
        dt = (d1 * d2).sum(axis=1)
        ang = np.arctan2(np.abs(cr), dt)
        # Turn = 180 deg - ang; its tangent length is r x tan(turn / 2).
        val = t_r / np.tan(np.maximum(ang, MIN_RAD) / 2) + t_s
        return d1, d2, cr, dt, ang, val

    def cuts(val: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Per end the cut, and per end the winning turn (-1: fixed)."""
        out = fix.copy()
        np.maximum.at(out, t_end, val)
        win = np.full(2 * nc, -1)
        hit = np.flatnonzero((val >= out[t_end]) & (val > fix[t_end]))
        # first turn in order wins a tie, as a running max does
        for i in hit[::-1]:
            win[t_end[i]] = i
        return out, win

    def pair_parts(pts: np.ndarray) -> tuple:
        a, b, c, d = pts[pa], pts[pb], pts[pc], pts[pd]
        h1 = np.degrees(np.arctan2(b[:, 1] - a[:, 1], b[:, 0] - a[:, 0])) % 360
        h2 = np.degrees(np.arctan2(d[:, 1] - c[:, 1], d[:, 0] - c[:, 0])) % 360
        turn = np.abs((h1 - h2 + 90) % 180 - 90)
        swap = np.linalg.norm(b - a, axis=1) > np.linalg.norm(d - c, axis=1)
        s = swap[:, None]
        ia = np.where(swap, pc, pa)
        ib = np.where(swap, pd, pb)
        ic = np.where(swap, pa, pc)
        id_ = np.where(swap, pb, pd)
        a, b, c, d = (np.where(s, y, x) for x, y in ((a, c), (b, d), (c, a), (d, b)))
        q = a[:, None, :] + (b - a)[:, None, :] * ts[None, :, None]
        e = d - c
        n = (e * e).sum(axis=1)
        safe = np.where(n > 0, n, 1.0)
        tau = ((q - c[:, None, :]) * e[:, None, :]).sum(axis=2) / safe[:, None]
        tau = np.where(n[:, None] > 0, np.clip(tau, 0.0, 1.0), 0.0)
        f = c[:, None, :] + tau[:, :, None] * e[:, None, :]
        gap = q - f
        dist = np.sqrt((gap * gap).sum(axis=2))
        live = (turn <= min_angle)[:, None]
        res = np.where(live, np.maximum(0.0, near - dist), 0.0)
        return res, live, gap, dist, tau, (ia, ib, ic, id_)

    def residuals(x: np.ndarray) -> np.ndarray:
        pts = x.reshape(-1, 2)
        out = [hold * (x - r0)]
        val = turn_parts(pts)[5]
        cut = cuts(val)[0]
        need = np.maximum(min_edge, cut[0::2] + cut[1::2] + 1.0)
        length = np.linalg.norm(pts[kb] - pts[ka], axis=1)
        out.append(np.maximum(0.0, need - length))
        out.append(pair_parts(pts)[0].reshape(-1))
        return np.concatenate(out)

    def jacobian(x: np.ndarray) -> csr_matrix:
        pts = x.reshape(-1, 2)
        rows = [np.arange(2 * nn)]
        cols = [np.arange(2 * nn)]
        vals = [np.full(2 * nn, hold)]

        def add(r: np.ndarray, node: np.ndarray, g: np.ndarray) -> None:
            for axis in (0, 1):
                rows.append(r)
                cols.append(2 * node + axis)
                vals.append(g[:, axis])

        d1, d2, cr, dt, ang, val = turn_parts(pts)
        cut, win = cuts(val)
        need_cut = cut[0::2] + cut[1::2] + 1.0
        diff = pts[kb] - pts[ka]
        length = np.linalg.norm(diff, axis=1)
        active = np.maximum(min_edge, need_cut) - length > 0
        ci = np.flatnonzero(active)
        w = diff[ci] / np.where(length[ci] > 0, length[ci], 1.0)[:, None]
        add(row_c + ci, ka[ci], w)
        add(row_c + ci, kb[ci], -w)
        # turns that set an active corridor's cut, when the cuts beat min_edge
        ends = np.flatnonzero(win >= 0)
        ends = ends[active[ends // 2] & (need_cut[ends // 2] > min_edge)]
        ti = win[ends]
        if len(ti):
            a = ang[ti]
            dv = np.where(a > MIN_RAD, -t_r[ti] / (2 * np.sin(a / 2) ** 2), 0.0)
            sg = np.sign(cr[ti])
            y, z = np.abs(cr[ti]), dt[ti]
            den = y * y + z * z
            den = np.where(den > 0, den, 1.0)
            e1, e2 = d1[ti], d2[ti]
            dy1 = sg[:, None] * np.stack([e2[:, 1], -e2[:, 0]], axis=1)
            dy2 = sg[:, None] * np.stack([-e1[:, 1], e1[:, 0]], axis=1)
            g1 = (z[:, None] * dy1 - y[:, None] * e2) / den[:, None] * dv[:, None]
            g2 = (z[:, None] * dy2 - y[:, None] * e1) / den[:, None] * dv[:, None]
            r = row_c + ends // 2
            add(r, t_u[ti], g1)
            add(r, t_v[ti], g2)
            add(r, t_n[ti], -(g1 + g2))
        res, _, gap, dist, tau, (ia, ib, ic, id_) = pair_parts(pts)
        pi, si = np.nonzero((res > 0) & (dist > 0))
        if len(pi):
            gd = -gap[pi, si] / dist[pi, si][:, None]  # d res / d q
            t, u = ts[si][:, None], tau[pi, si][:, None]
            r = row_p + pi * SAMPLES + si
            add(r, ia[pi], gd * (1 - t))
            add(r, ib[pi], gd * t)
            add(r, ic[pi], -gd * (1 - u))
            add(r, id_[pi], -gd * u)
        shape = (2 * nn + nc + SAMPLES * npr, 2 * nn)
        return coo_matrix(
            (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
            shape=shape,
        ).tocsr()

    return ids, x0, residuals, jacobian


def solve(
    cs: Corridors,
    real: dict[str, tuple[float, float]],
    fixed: dict[End, float],
    turns: dict[End, list[Turn]],
    params: dict,
) -> dict[str, tuple[float, float]]:
    """The kept nodes' positions after one least_squares solve from cs."""
    ids, x0, fun, jac = system(cs, real, fixed, turns, params)
    fit = least_squares(fun, x0, jac=jac, method="trf")
    return {
        n: (float(fit.x[2 * i]), float(fit.x[2 * i + 1])) for i, n in enumerate(ids)
    }


def laid_out(
    params: dict, feed: Feed, raw: Raw, cs: Corridors, style: Styled
) -> tuple[Corridors, Result, int, int]:
    """cs after the solve rounds, graph_style's drawing of it, the rounds
    and the room issues before the first."""
    real = {n: v.p for n, v in cs.graph.nodes.items()}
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
    return cs, drawn, rounds, room0


def run(
    params: dict, feed: Feed, raw: Raw, graph_corr: Corridors, style: Styled
) -> Result:
    real = {n: v.p for n, v in graph_corr.graph.nodes.items()}
    cs, drawn, rounds, room0 = laid_out(params, feed, raw, graph_corr, style)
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
        Layout(cs, params),
        raw.frame,
        key={"layout": key, "style": drawn.key["style"]},
    )


STAGE = Stage(
    "graph_layout",
    PARAMS,
    ("feed", "raw", "graph_corr", "style"),
    run,
    __doc__,
)
