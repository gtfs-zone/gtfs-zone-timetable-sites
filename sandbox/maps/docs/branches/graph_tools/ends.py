"""Line ends past their last stop, and duplicated station markers, on
graph_style (graph_wide values)."""

import math
from collections import Counter, defaultdict

from sandbox.maps.pipeline import STAGES, load_feed, load_values
from sandbox.maps.stages import Runner

names = [s.name for s in STAGES]
key, feed = load_feed()
out = Runner(STAGES[: names.index("graph_style") + 1]).run_all(
    {"feed": (key, feed)}, load_values()
)
cs = out["graph_corr"].result.data
pv = out["graph_preview"].result.data
b = out["graph_style"].result.data
sc = b.scene
g, real = cs.graph, cs.real
by_cid = {f"{a}-{z}": (a, z) for a, z in cs.corridors}
stops_on = defaultdict(list)  # corridor -> [(s, stop id)]
for st in sc.stops:
    tr = b.tracks.get(st.corridor)
    if tr is None:
        continue
    s = tr.length if st.s == float("inf") or st.s > tr.length else st.s
    stops_on[st.corridor].append((s, st.id))

print("open ends:", len(b.open))
kinds = Counter()
rows = []
for line, c, end in sorted(b.open):
    a, z = by_cid[c]
    n = z if end else a
    tr = b.tracks[c]
    node_stops = g.nodes[n].stops
    here = sorted(stops_on[c])
    # distance from this end to the nearest stop marker on the corridor
    d = min((tr.length - s if end else s for s, _ in here), default=None)
    kind = "end at stop node" if node_stops else "end at junction"
    folded = [x for x in cs.corridors[(a, z)].path[1:-1] if real.nodes[x].stops]
    kinds[kind] += 1
    rows.append((kind, line, c, "ab"[end], n, None if d is None else round(d), len(folded)))
raw = out["raw"].result.data
vals = load_values()
la0, lo0, la1, lo1 = vals["raw"]["bbox"]
(xa, ya), (xb, yb) = raw.frame.xy(la0, lo0), raw.frame.xy(la1, lo1)
def edge(p):
    return round(min(abs(p[0] - xa), abs(p[0] - xb), abs(p[1] - ya), abs(p[1] - yb)))
detail = Counter()
for line, c, end in sorted(b.open):
    a, z = by_cid[c]
    n = z if end else a
    tr = b.tracks[c]
    sp = next(x for x in b.spans[line] if x[0] == c)
    s_end = sp[3] if end else sp[2]
    near = []
    for st in sc.stops:
        if st.corridor != c:
            continue
        s0 = min(st.s, tr.length)
        s1 = b.stop_s(st)
        near.append((st.id, round(s0), round(s1)))
    e = edge(g.nodes[n].p)
    if e < 150:
        k = "map edge"
    elif g.nodes[n].stops and any(x[0].startswith(n + "@") for x in near):
        k = "node stop slid off the line end"
    elif g.nodes[n].stops:
        k = "stop node, no stop on this end"
    else:
        k = "past last stop to junction"
    detail[k] += 1
    print(f"  [{k}] {line} {c} end {'ab'[end]} node {n} lane end s={s_end:.0f} len={tr.length:.0f} edge {e} m stops {near}")
print(detail)

# Every line end: drawn lane end beyond the nearest stop on that corridor
past = []
for line in sc.lines:
    for c, o, sa, sb in b.spans[line.id]:
        tr = b.tracks[c]
        for end in (0, 1):
            if line.id not in {r for (cc, e), rs in [] for r in rs}:
                pass
print()

# South Station
ss = [s for s in feed.stops.values() if "South Station" in s.name]
print("South Station stops in feed:", [(s.stop_id, s.name) for s in ss][:20])
ids = {s.stop_id for s in ss}
for n, v in pv.nodes.items():
    if ids & set(v.stops):
        kept = n in g.nodes
        print(" preview node", n, "kept" if kept else "folded", v.stops, [round(x) for x in v.p])
for st in sc.stops:
    if "South Station" in st.name:
        print(" scene stop", st.id, st.name, st.corridor, round(st.s) if st.s != float('inf') else 'END')
for pl in b.placed:
    lab = pl.transfer.name
    if "South Station" in str(lab):
        print(" placed transfer", pl.transfer, [s.corridor for s in pl.slots])
