"""Junction regions from a raster of drawn widths, one pass: each corridor
painted at its bundle width (routes x pitch), a px is junction where two
footprints of different headings overlap; small enclosed faces filled.
Components are regions; reports members, ports, size, room inside."""

import json
import math
import re
import sys

import numpy as np
from scipy import ndimage

from sandbox.maps.pipeline import STAGES, load_feed, load_values
from sandbox.maps.stages import Runner

PITCH = 11.0
RES = 2.0
BINS = 12  # 15 deg heading bins

names = [s.name for s in STAGES]
key, feed = load_feed()
values = load_values()
out = Runner(STAGES[: names.index("graph_style") + 1]).run_all({"feed": (key, feed)}, values)
cs = out["graph_corr"].result.data
g = cs.graph
room = set()
for i in out["graph_style"].result.issues:
    if i.kind == "room":
        room.add(re.match(r"[^/]+/(\S+):", i.text).group(1))

xs = [v.p[0] for v in g.nodes.values()]
ys = [v.p[1] for v in g.nodes.values()]
x0, y0 = min(xs) - 300, min(ys) - 300
cols = int((max(xs) + 300 - x0) / RES)
rows = int((max(ys) + 300 - y0) / RES)


def run(scale: float, min_bins: int, hole_r: float, end_cap: bool):
    bits = np.zeros((rows, cols), dtype=np.uint16)
    cover = np.zeros((rows, cols), dtype=bool)
    for (a, b), c in cs.corridors.items():
        n = len(g.edges[(a, b)].routes)
        half = max(n, 1) * PITCH * scale / 2
        (ax, ay), (bx, by) = g.nodes[a].p, g.nodes[b].p
        h = math.degrees(math.atan2(by - ay, bx - ax)) % 180
        bit = np.uint16(1 << int(h // (180 / BINS)))
        c0 = max(0, int((min(ax, bx) - half - x0) / RES))
        c1 = min(cols, int((max(ax, bx) + half - x0) / RES) + 2)
        r0 = max(0, int((min(ay, by) - half - y0) / RES))
        r1 = min(rows, int((max(ay, by) + half - y0) / RES) + 2)
        yy, xx = np.mgrid[r0:r1, c0:c1]
        px, py = xx * RES + x0, yy * RES + y0
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy or 1.0
        t = ((px - ax) * dx + (py - ay) * dy) / L2
        if not end_cap:
            t = np.clip(t, 0, 1)
            d = np.hypot(px - (ax + t * dx), py - (ay + t * dy))
            m = d <= half
        else:
            d = np.abs((px - ax) * dy - (py - ay) * dx) / math.sqrt(L2)
            m = (d <= half) & (t >= 0) & (t <= 1)
        bits[r0:r1, c0:c1] |= np.where(m, bit, 0).astype(np.uint16)
        cover[r0:r1, c0:c1] |= m
    # junction px: two set bins at least min_bins apart (circular)
    junc = np.zeros_like(cover)
    for i in range(BINS):
        for j in range(i + min_bins, BINS):
            if min(j - i, BINS - (j - i)) < min_bins:
                continue
            junc |= ((bits >> i) & 1).astype(bool) & ((bits >> j) & 1).astype(bool)
    if hole_r:
        holes = ndimage.binary_fill_holes(cover) & ~cover
        lab, k = ndimage.label(holes)
        objs = ndimage.find_objects(lab)
        fit = [i + 1 for i, sl in enumerate(objs)
               if math.hypot(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) * RES <= 2 * hole_r]
        small = np.isin(lab, fit)
        junc |= small
        junc = ndimage.binary_dilation(junc, iterations=1) & (cover | small)
    lab, k = ndimage.label(junc, structure=np.ones((3, 3)))
    member = {}
    for nid, v in g.nodes.items():
        c = int((v.p[0] - x0) / RES)
        r = int((v.p[1] - y0) / RES)
        member[nid] = int(lab[r, c])
    regions = {}
    for nid, l in member.items():
        if l:
            regions.setdefault(l, []).append(nid)
    res = []
    for l, ns in regions.items():
        inside = set(ns)
        ports = sum((a in inside) != (b in inside) for a, b in cs.corridors)
        internal = [f"{a}-{b}" for a, b in cs.corridors if a in inside and b in inside]
        ps = [g.nodes[n].p for n in ns]
        diam = max((math.dist(p, q) for p in ps for q in ps), default=0)
        area = float((lab == l).sum()) * RES * RES
        ext = 2 * math.sqrt(area / math.pi)
        routes = set().union(*(g.nodes[n].routes for n in ns))
        stops = sum(bool(g.nodes[n].stops) for n in ns)
        res.append(dict(n=len(ns), ports=ports, internal=len(internal),
                        room_in=sum(c in room for c in internal), diam=round(diam),
                        disk=round(ext), routes=len(routes), stops=stops, ids=sorted(ns)[:4], all=set(ns)))
    res.sort(key=lambda r: -r["n"])
    room_total = len(room)
    room_in = sum(r["room_in"] for r in res)
    unassigned = sum(1 for l in member.values() if not l)
    multi = [r for r in res if r["n"] > 1]
    print(f"scale {scale} min_bins {min_bins} hole_r {hole_r} cap {end_cap}: regions {len(res)}"
          f" multi {len(multi)} nodes in multi {sum(r['n'] for r in multi)}/{len(g.nodes)}"
          f" room inside {room_in}/{room_total} nodes outside any {unassigned}")
    for r in multi[:8]:
        print("   ", {k: v for k, v in r.items() if k != "all"})
    for site, ids in (("nubian", ["j419", "j423", "j427", "j429", "j434", "j436", "j439"]),
                      ("haymarket", ["j139", "j145", "j147", "j148"]), ("j388", ["j388"]), ("j204", ["j204"])):
        hit = [(r["n"], r["ports"], r["disk"], r["room_in"]) for r in res if r["all"] & set(ids)]
        print(f"    {site}: regions (nodes, ports, disk m, room inside) {hit}")
    sizes = sorted((r["disk"] for r in multi), reverse=True)
    print("    disk sizes m:", sizes[:15])
    def has(*ids):
        for r in res:
            if set(ids) & set(r["ids"]) or any(i in r["ids"] for i in ids):
                return r
    sys.stdout.flush()


for cfg in json.loads(sys.argv[1]):
    run(*cfg)
