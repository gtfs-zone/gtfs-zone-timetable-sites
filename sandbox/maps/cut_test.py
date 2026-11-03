"""Cut test on graph_corr (real) and graph_layout (moved) corridors:
rule 1 crossings away from nodes, then cuts at widths x1, x2, x4.

Features are pins: per corridor at each of its nodes, a bar across the
corridor through the node, as wide as its bundle. A cut is the shortest
segment between two pins of different nodes; the corridors crossing it
(other than those at either node) must fit: N * pitch + casing <= length.
Two pins of different nodes touching is a collision. Strict (point
features) and disk (node disks of the widest bundle) are kept to compare.

Run: PYTHONPATH=. uv run --group sandbox --with shapely python
sandbox/maps/cut_test.py [param=value ...]"""

import sys
import time
from collections import Counter

import numpy as np
import shapely
from shapely import STRtree

from sandbox.maps.check import parse_set
from sandbox.maps.pipeline import STAGES, load_feed, load_values
from sandbox.maps.stages import Runner


def crossing_lines(
    tree: STRtree,
    ea: np.ndarray,
    eb: np.ndarray,
    lines: np.ndarray,
    cuts: np.ndarray,
    iu: np.ndarray,
    iv: np.ndarray,
) -> np.ndarray:
    """Lines of corridors crossing each cut, skipping corridors at its nodes."""
    ci, ei = tree.query(cuts, predicate="crosses")
    inc = (
        (ea[ei] == iu[ci])
        | (eb[ei] == iu[ci])
        | (ea[ei] == iv[ci])
        | (eb[ei] == iv[ci])
    )
    ci, ei = ci[~inc], ei[~inc]
    return np.bincount(ci, weights=lines[ei], minlength=len(cuts))


def report(
    name: str,
    ids: list,
    slack: np.ndarray,
    iu: np.ndarray,
    iv: np.ndarray,
    N: np.ndarray,
    L: np.ndarray,
    extra: str = "",
) -> None:
    """Print failing cuts, the nodes most in them and the worst three."""
    bad = slack < 0
    nodes = Counter(np.concatenate([iu[bad], iv[bad]]).tolist())
    worst = np.argsort(slack)[:3]
    ws = ", ".join(
        f"{ids[iu[j]]}-{ids[iv[j]]} {L[j]:.0f} m, {int(N[j])} lines, {slack[j]:.0f} m"
        for j in worst
        if slack[j] < 0
    )
    pairs = len({(min(a, b), max(a, b)) for a, b in zip(iu[bad], iv[bad], strict=True)})
    top = ", ".join(f"{ids[n]} {m}" for n, m in nodes.most_common(3))
    print(
        f"    {name}: {int(bad.sum())} failing cuts, {pairs} node pairs{extra},"
        f" {len(nodes)} nodes in them"
        f" (top {top or '-'}); worst {ws or '-'}"
    )


def test(label: str, g: object, w: float, c: float) -> None:
    """Run rule 1 and the cut tests on one graph."""
    ids = sorted(g.nodes)
    ix = {n: i for i, n in enumerate(ids)}
    pos = np.array([g.nodes[n].p for n in ids])
    edges = sorted(g.edges)
    lines = np.array([len(g.edges[e].routes) for e in edges])
    ea = np.array([ix[a] for a, _ in edges])
    eb = np.array([ix[b] for _, b in edges])
    segs = shapely.linestrings(np.stack([pos[ea], pos[eb]], axis=1))
    tree = STRtree(segs)

    # rule 1: corridors crossing away from nodes
    q, r = tree.query(segs, predicate="crosses")
    keep = q < r
    q, r = q[keep], r[keep]
    share = (ea[q] == ea[r]) | (ea[q] == eb[r]) | (eb[q] == ea[r]) | (eb[q] == eb[r])
    x1 = int((~share).sum())

    # node pairs for strict and disk
    nu, nv = np.triu_indices(len(ids), 1)
    ncuts = shapely.linestrings(np.stack([pos[nu], pos[nv]], axis=1))
    nL = np.hypot(*(pos[nu] - pos[nv]).T)
    nN = crossing_lines(tree, ea, eb, lines, ncuts, nu, nv)

    # pins: one per corridor end, node index pn, corridor index pe,
    # unit normal across the corridor
    pn = np.concatenate([ea, eb])
    pe = np.concatenate([np.arange(len(edges))] * 2)
    d = pos[eb] - pos[ea]
    d = d / np.hypot(*d.T)[:, None]
    normal = np.concatenate([np.stack([-d[:, 1], d[:, 0]], axis=1)] * 2)
    pu, pv = np.triu_indices(len(pn), 1)
    other = pn[pu] != pn[pv]
    pu, pv = pu[other], pv[other]
    cu, cv = pn[pu], pn[pv]

    print(
        f"\n{label}: {len(ids)} nodes, {len(edges)} corridors, {len(pn)} pins,"
        f" max lines {lines.max()}, rule 1 crossings away from nodes {x1},"
        f" node cuts {len(nL)}, pin cuts {len(pu)}"
    )
    for k in (1, 2, 4):
        pitch, cas = k * (w + c), k * c
        h = (lines * pitch + cas) / 2
        print(f"  x{k}")

        need = np.where(nN > 0, nN * pitch + cas, 0)
        report("strict", ids, nL - need, nu, nv, nN, nL)
        r_n = np.zeros(len(ids))
        np.maximum.at(r_n, ea, h)
        np.maximum.at(r_n, eb, h)
        report("disk", ids, nL - need - r_n[nu] - r_n[nv], nu, nv, nN, nL)

        half = (normal * h[pe][:, None])[:, None, :]
        bars = shapely.linestrings(
            pos[pn][:, None, :] + np.concatenate([-half, half], axis=1)
        )
        cuts = shapely.shortest_line(bars[pu], bars[pv])
        L = shapely.length(cuts)
        hit = shapely.intersects(bars[pu], bars[pv])
        N = crossing_lines(tree, ea, eb, lines, cuts, cu, cv)
        need = np.where(N > 0, N * pitch + cas, 0)
        # a collision fails even with no lines between the pins
        slack = np.where(hit, np.minimum(L - need, -1e-9), L - need)
        pairs = {(min(a, b), max(a, b)) for a, b in zip(cu[hit], cv[hit], strict=True)}
        report(
            "pins",
            ids,
            slack,
            cu,
            cv,
            N,
            L,
            f" ({int(hit.sum())} pin collisions, {len(pairs)} node pairs)",
        )
        if pairs:
            gap = np.hypot(*(pos[[a for a, _ in pairs]] - pos[[b for _, b in pairs]]).T)
            near = sorted(zip(gap, pairs, strict=True))[:5]
            print(
                "      collisions: "
                + ", ".join(f"{ids[a]}-{ids[b]} {gm:.0f} m" for gm, (a, b) in near)
            )


def main() -> None:
    """Run the stages up to graph_layout and test both graphs."""
    values = load_values()
    parse_set(sys.argv[1:], values)
    names = [s.name for s in STAGES]
    stages = STAGES[: names.index("graph_layout") + 1]
    key, feed = load_feed(values["feed"])
    t0 = time.time()
    out = Runner(stages).run_all({"feed": (key, feed)}, values)
    print(f"stages {time.time() - t0:.0f} s")
    sp = values["style"]
    w, c = sp["width"], sp["casing"]
    test("graph_corr (real)", out["graph_corr"].result.data.graph, w, c)
    test("graph_layout (moved)", out["graph_layout"].result.data.corridors.graph, w, c)


if __name__ == "__main__":
    main()
