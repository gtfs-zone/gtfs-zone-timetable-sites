"""Box 12 measurement: graph stages under param sets, issues near the big
junctions, and clusters of kept nodes joined by room-short corridors."""

import json
import math
import re
import sys
from collections import Counter

from sandbox.maps.pipeline import STAGES, load_feed, load_values
from sandbox.maps.stages import Runner
import proto

R = 200.0  # m around a site
SITES = {
    "nubian": ["j419", "j423", "j427", "j429", "j434", "j436", "j439"],
    "haymarket": ["j139", "j145", "j147", "j148"],
    "j388": ["j388"],
    "j204": ["j204"],
}
names = [s.name for s in STAGES]
stages = STAGES[: names.index("graph_layout") + 1]
runner = Runner(stages)
key, feed = load_feed()


def run(sets: dict[str, dict]):
    values = load_values()
    for g, kv in sets.items():
        values[g] |= kv
    return runner.run_all({"feed": (key, feed)}, values)


def centre(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def clusters(cs, room_issues):
    """Kept nodes joined by room-short corridors, as union-find groups."""
    by_cid = {f"{a}-{b}": (a, b) for a, b in cs.corridors}
    root = {}

    def find(n):
        root.setdefault(n, n)
        while root[n] != n:
            n = root[n]
        return n

    for i in room_issues:
        cid = re.match(r"[^/]+/(\S+):", i.text).group(1)
        a, b = by_cid[cid]
        root[find(a)] = find(b)
    groups = {}
    for n in root:
        groups.setdefault(find(n), []).append(n)
    out = []
    g = cs.graph
    for ns in groups.values():
        ps = [g.nodes[n].p for n in ns]
        diam = max(math.dist(p, q) for p in ps for q in ps)
        routes = set().union(*(g.nodes[n].routes for n in ns))
        inside = set(ns)
        ends = sum(
            1 for a, b in cs.corridors if (a in inside) != (b in inside)
        )
        out.append((len(ns), round(diam), len(routes), ends, sorted(ns)[:3]))
    return sorted(out, reverse=True)


base = run({})
sites = {
    s: centre_of
    for s, ids in SITES.items()
    for centre_of in [
        tuple(
            sum(base["graph_corr"].result.data.graph.nodes[n].p[k] for n in ids)
            / len(ids)
            for k in (0, 1)
        )
    ]
}

CONFIGS = json.loads(sys.argv[1])
DOWN = ("graph_preview", "graph_corr", "graph_style", "graph_layout")


def fresh(sets):
    proto.SKIP.clear()
    for st in DOWN:
        runner.cache.pop(st, None)
    while True:
        out = run(sets)
        bad = [o for o in (out["graph_style"], out["graph_layout"]) if o.error]
        m = bad and re.search(r"graph/(\S+): no cover's bars fit", bad[0].error["exception"])
        if not m:
            return out
        proto.SKIP.add(m.group(1))
        runner.cache.pop("graph_style", None)
        runner.cache.pop("graph_layout", None)


for label, sets, *mode in CONFIGS:
    mode = mode[0] if mode else {}
    proto.MODE.update(w_route=mode.get("w_route", 0.0), cap=mode.get("cap", 0.0))
    proto.FORCED.clear()
    out = fresh(sets)
    for _ in range(mode.get("room_iters", 0)):
        o = out["graph_style"].result
        if o is None:
            break
        cs = out["graph_corr"].result.data
        by_cid = {f"{a}-{b}": (a, b) for a, b in cs.corridors}
        for i in o.issues:
            if i.kind == "room":
                proto.FORCED.append(by_cid[re.match(r"[^/]+/(\S+):", i.text).group(1)])
        out = fresh(sets)
    if mode.get("room_iters"):
        row_forced = len(proto.FORCED)
        print("forced pairs:", row_forced)
    row = {"label": label, "nofit": sorted(proto.SKIP)}
    for st in ("graph_corr", "graph_style", "graph_layout"):
        o = out[st]
        if o.result is None:
            row[st] = "ERROR " + (o.error["exception"] if o.error else "stale")
            continue
        r = o.result
        kinds = Counter(i.kind for i in r.issues)
        if st == "graph_corr":
            row[st] = f"nodes {r.stats['nodes']} corr {r.stats['corridors']} dev>30 {r.stats['corridors over 30 m off']} crossings {r.stats['crossings']}"
            continue
        s = r.stats
        p = "style " if st == "graph_layout" else ""
        row[st] = (
            f"room {kinds['room']} cubic {s[p + 'cubic connectors']} open {kinds['open']}"
            f" transfer {kinds['transfer']} slide {kinds['slide']}"
            + (f" move max {s['move max']} med {s['move median']} rounds {s['rounds']}" if p else "")
        )
        per = []
        for name, c in sites.items():
            near = [i for i in r.issues if i.box and math.dist(centre(i.box), c) < R]
            k = Counter(i.kind for i in near)
            kept = sum(
                math.dist(v.p, c) < R for v in r.data.graph.nodes.values()
            ) if hasattr(r.data, "graph") else "-"
            per.append(f"{name}: room {k['room']} conn {k['connector']} tr {k['transfer']} kept {kept}")
        row[st + " sites"] = "; ".join(per)
        if st == "graph_layout":
            row["clusters"] = clusters(r.data, [i for i in r.issues if i.kind == "room"])[:6]
    for k, v in row.items():
        print(f"{k}: {v}")
    print(flush=True)
