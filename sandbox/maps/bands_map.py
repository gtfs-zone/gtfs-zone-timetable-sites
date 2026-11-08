"""Stage `bands_map`: merge's graph drawn in the agreed style along the
bands' paths, with and without transfers, and an overlap check of what is
drawn.

# Meaning
The clean chain (cuts, merge, bands) as a map the human can set beside
`map`: no layout, nodes where merge put them, every corridor along its
band. Between nodes it is clean by construction (merge's cuts pass,
bands verifies); inside a node, lines are joined by graph_style's free
connectors, which nothing guarantees yet (pins sit on the node point).
The overlap check measures both.

# Calculation
- Corridors: merge's graph, each corridor along bands' path a to b.
  A path of more than 2 points raises: Built rounds a polyline's corners
  with arcs, which cut inside the pin the band wraps.
- Stops along corridors: each graph_corr node maps to the merged node
  holding it (or itself). A stop at fraction f of graph_corr corridor a-b
  goes to fraction f of merge's corridor m(a)-m(b), 1 - f if that runs
  b to a; a corridor whose two ends merged into one node gives its stops
  to that node. A merged corridor with no merge edge raises.
- Drawing: graph_style on that graph (`transfer_r` as there), its real
  paths and stops from graph_corr faint underneath. Panel `bands-map`
  with transfers; `bands-map-plain` without, a node needing a transfer
  getting a stop on its busiest end.
- Overlap check, per panel: what Built draws, as pieces: each line's
  lanes (one per corridor, from its spans), its connectors (one per link,
  at that link's node) and each transfer curve (at its node). Each piece
  sampled every 1 m and buffered by (width + casing) / 2 - 0.25 m (arc
  for curves): lines side by side in a corridor are pitch apart, so they
  stay 0.5 m clear. Each intersecting part of two owners' pieces is an
  overlap. It is at a node n when each piece is a connector or curve at
  n or a lane of a corridor ending at n (two lanes of one corridor never
  are: side by side they do not meet). At a node it is inside if it meets
  n's rule-3 disk (clean.md rule 3: R_v the most over pairs of its
  corridors of h / sin(alpha / 2), h the larger half-width, alpha the
  angle between them), else past the disk; anything else is outside, an
  issue (`overlap`). Transfer bars, caps and markers are not checked.
- Stats: corridors, stops carried, stops given to nodes, and per panel
  overlaps inside, past disk and outside, plus graph_style's stats of the
  transfer panel.

# Example
At zoom 1 graph_corr's corridor 74614-j332 has stop node 74613 at 0.75.
74614 merged into 74614+j410+j419+j431+j438 and j332 into 17096+j332;
merge's corridor between them reads 17096+j332 first, so the stop sits
at 0.25 of it. On the plain panel no two lanes overlap outside a node;
all 116 outside overlaps are a connector reaching past its node (j406,
j373, j635 the most).
"""

import math
from collections import defaultdict
from dataclasses import replace

import shapely

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import draw, graph_style
from sandbox.maps.bands import Bands
from sandbox.maps.built import Built
from sandbox.maps.geo import Xy
from sandbox.maps.graph import Graph
from sandbox.maps.graph_corr import Corridor, Corridors
from sandbox.maps.merge import Merged
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Issue, Result, Stage
from sandbox.maps.style import Styled

type Seg = tuple[str, str]

STEP = 1.0  # m between samples of a drawn stroke
GAP = 0.25  # m off each stroke's half width: neighbors in a corridor clear


def carried(graph_corr: Corridors, merge: Merged) -> tuple[Corridors, int, int]:
    """merge's graph as Corridors with graph_corr's stops along corridors
    carried over, how many stops were carried and how many given to nodes."""
    g = merge.graph
    to = {m: n for n, ms in merge.members.items() for m in ms}
    along: dict[Seg, list[tuple[float, str]]] = defaultdict(list)
    extra: dict[str, set[str]] = defaultdict(set)
    real = graph_corr.real
    moved = given = 0
    for (a, b), c in sorted(graph_corr.corridors.items()):
        ma, mb = to.get(a, a), to.get(b, b)
        if ma == mb:
            for _, n in c.stops:
                extra[ma] |= set(real.nodes[n].stops)
                given += 1
            continue
        key = (min(ma, mb), max(ma, mb))
        if key not in g.edges:
            raise ValueError(f"{a}-{b} maps to {key[0]}-{key[1]}, not in merge's graph")
        flip = key != (ma, mb)
        for f, n in c.stops:
            along[key].append((1 - f if flip else f, n))
            moved += 1
    nodes = {
        n: replace(v, stops=tuple(sorted(set(v.stops) | extra[n])))
        for n, v in g.nodes.items()
    }
    corridors = {
        k: Corridor(*k, k, tuple(sorted(along[k])), 0.0) for k in sorted(g.edges)
    }
    return Corridors(Graph(nodes, g.edges, g.walks), corridors, real), moved, given


def disks(g: Graph, paths: dict[Seg, list[Xy]], pitch: float, cas: float) -> dict:
    """Rule 3's radius per node: the most over pairs of its corridors of
    h / sin(alpha / 2)."""
    at: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for k, e in g.edges.items():
        h = (len(e.routes) * pitch + cas) / 2
        p = paths[k]
        for n, (x0, y0), (x1, y1) in ((k[0], p[0], p[1]), (k[1], p[-1], p[-2])):
            at[n].append((math.atan2(y1 - y0, x1 - x0), h))
    out = {}
    for n, ends in at.items():
        r = max((h for _, h in ends), default=0.0)
        for i, (t1, h1) in enumerate(ends):
            for t2, h2 in ends[i + 1 :]:
                d = abs(t1 - t2) % (2 * math.pi)
                alpha = min(d, 2 * math.pi - d)
                if alpha < 1e-9:
                    raise ValueError(f"{n}: two corridors leave at the same angle")
                r = max(r, max(h1, h2) / math.sin(alpha / 2))
        out[n] = r
    return out


def pieces(b: Built) -> list[tuple[str, str | None, str | None, list]]:
    """What b draws as strokes: per line its lanes (owner, None, corridor,
    segs) and its connectors (owner, node, None, segs); per transfer its
    curve (owner, node, None, segs)."""
    out = []
    held = list(b.issues)
    for line in b.scene.lines:
        for cid, o, sa, sb in b.spans[line.id]:
            out.append((line.id, None, cid, draw.lane(b.tracks[cid], o, sa, sb)))
        for x, y, n in b.links[line.id]:
            out.append((line.id, n, None, b.link_segs(line, x, y)))
    b.issues[:] = held  # link_segs adds a connector issue per cubic again
    for pl in b.placed:
        n = pl.transfer.id.split(":")[1]
        out.append((f"transfer {pl.transfer.id}", n, None, pl.arc))
    return out


def overlaps(
    b: Built, sp: dict, g: Graph, radius: dict[str, float], label: str
) -> tuple[dict[str, int], list[Issue]]:
    """Parts where two owners' strokes meet: at a node (both strokes there)
    inside its rule-3 disk or past it, else outside, with an issue per
    outside part."""
    ends = {c.id: {c.a, c.b} - {None} for c in b.scene.corridors}
    drawn = []
    for owner, node, cid, segs in pieces(b):
        pts = [p for p, _ in draw.sample(segs, STEP)]
        if len(pts) < 2:
            continue
        w = sp["arc"] if owner.startswith("transfer") else sp["width"]
        r = w / 2 + sp["casing"] / 2 - GAP
        drawn.append((owner, node, cid, shapely.LineString(pts).buffer(r)))
    geoms = [d[3] for d in drawn]
    count = {"inside": 0, "past disk": 0, "outside": 0}
    issues: list[Issue] = []
    if not geoms:
        return count, issues  # nothing drawn: one node, no corridors
    tree = shapely.STRtree(geoms)
    left, right = tree.query(geoms, predicate="intersects")
    for i, j in zip(left.tolist(), right.tolist(), strict=True):
        (o1, n1, e1, g1), (o2, n2, e2, g2) = drawn[i], drawn[j]
        if i >= j or o1 == o2:
            continue
        # the node both strokes are at: a connector or curve there, or a
        # lane of a corridor ending there; two lanes of one corridor never
        at = ({n1} if n1 else ends[e1]) & ({n2} if n2 else ends[e2])
        if e1 and e1 == e2:
            at = set()
        both = shapely.intersection(g1, g2)
        for part in getattr(both, "geoms", [both]):
            if part.is_empty or part.area == 0:
                continue
            if at:
                n = min(at)
                inner = shapely.Point(g.nodes[n].p).distance(part) <= radius[n]
                count["inside" if inner else "past disk"] += 1
                continue
            count["outside"] += 1
            x0, y0, x1, y1 = part.bounds
            issues.append(
                Issue(
                    "overlap",
                    f"{label}: {o1} at {n1 or e1} and {o2} at {n2 or e2}"
                    " overlap off a node",
                    None,
                    (x0 - 40, y0 - 40, x1 + 40, y1 + 40),
                )
            )
    return count, issues


def run(
    params: dict,
    feed: Feed,
    raw: Raw,
    style: Styled,
    graph_corr: Corridors,
    merge: Merged,
    bands: Bands,
) -> Result:
    bent = sorted(k for k, p in bands.paths.items() if len(p) > 2)
    if bent:
        raise ValueError(f"bent bands, Built would round them into pins: {bent[:5]}")
    cs, moved, given = carried(graph_corr, merge)
    sp = style.params
    radius = disks(cs.graph, bands.paths, merge.cuts.pitch, merge.cuts.cas)
    panels, keys, issues = {}, {}, []
    stats: dict = {"corridors": len(cs.corridors), "stops carried": moved,
                   "stops given to nodes": given}  # fmt: skip
    for name, transfers in (("bands-map", True), ("bands-map-plain", False)):
        drawn = graph_style.run(
            params, feed, raw, cs, style, bands.paths, graph_corr, transfers
        )
        count, found = overlaps(drawn.data, sp, cs.graph, radius, name)
        panels[name] = drawn.panels["style"]
        keys[name] = drawn.key["style"]
        stats |= {f"{name} overlaps {k}": v for k, v in count.items()}
        issues += found
        if transfers:
            stats |= {f"style {k}": v for k, v in drawn.stats.items()}
            issues += drawn.issues
    return Result(panels, stats, issues, None, raw.frame, key=keys)


STAGE = Stage(
    "bands_map",
    graph_style.PARAMS,
    ("feed", "raw", "style", "graph_corr", "merge", "bands"),
    run,
    __doc__,
)
