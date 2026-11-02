"""Stage `graph_levels`: the feed's map at metro and region, each route
full or thin per level by its stop spacing.

# Meaning
The feed's own map zoomed out: services with far apart stops lead, laid
out on their own at the level's scale (at region the whole of each line,
past the bbox); the rest merge into one thin grey
line underneath, on graph_layout's city layout. The further out, the
further apart a full line's stops. The two are independent
drawings, so where a full line moved the thin one does not follow, and a
thin line along a full one is hidden under it. The city level is
graph_layout's style panel.

# Calculation
- Spacing of a route: per pattern its length / (stops - 1), whole
  pattern (also outside the bbox), trip-weighted mean over its patterns.
- Full at region: spacing >= long x the median spacing over the routes;
  full at metro: spacing >= metro x the median (the region lines too).
  The rest of a level is thin.
- Per level, k = the median spacing of the routes in its own band (metro:
  metro to long x the median, region: long and up) / the median; the
  levels stage's scale per step out when the band is empty. Every m and
  m/px param (style's, graph_layout's, thin) x k:
  - full at region: a Raw with only the region's full routes, its box
    their bounds; pairs, skeleton, match, graph_skel, graph_contract and
    graph_corr run again on it (`reads` gives their params), each at its
    params x k, then graph_layout's rounds and graph_style's drawing;
  - full at metro: graph_contract's graph with only the level's full
    routes (graph.py `only`: their edges, patterns, trips and stops),
    folded into corridors as graph_corr, then graph_layout's rounds and
    graph_style's drawing at the scaled params;
  - thin: graph_layout's corridors with only the level's thin routes,
    merged into one grey line by graph_style, thin wide, no markers and
    no transfers;
  - the panel: thin under full in one drawing.

# Example
MBTA rail and bus on the default bbox: median spacing 338 m. Region (long
5, from 1690 m): the 12 commuter rail lines (1.9 to 27 km), k 15.7, laid
out on their own 101 x 135 km graph (raster 4201 x 5305 px at 31 m).
Metro (2.4, from 810 m): those plus rapid transit and the express buses
(Red 1440 to Blue 877 m), k 2.9 from the latter (D, 968 m). Green B, C, E
and the local buses stay thin at both.
"""

import math
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import replace
from itertools import pairwise

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from sandbox.maps import (
    graph_contract,
    graph_corr,
    graph_skel,
    graph_style,
    match,
    pairs,
    skeleton,
)
from sandbox.maps import graph_layout as layout_stage
from sandbox.maps.geo import bounds
from sandbox.maps.graph import Graph, only
from sandbox.maps.graph_corr import Corridors, corridors
from sandbox.maps.graph_layout import Layout, laid_out
from sandbox.maps.levels import PARAMS as LEVEL_PARAMS
from sandbox.maps.levels import at_scale, scaled
from sandbox.maps.params import Param
from sandbox.maps.raw import Raw
from sandbox.maps.stages import Key, Result, Stage, line_swatch
from sandbox.maps.style import Styled
from sandbox.maps.style_params import PARAMS as STYLE_PARAMS
from sandbox.maps.style_svg import key, svg

NAMES = ("region", "metro")

PARAMS = (
    Param(
        "long",
        "float",
        5.0,
        1,
        100,
        unit="x",
        help="a route is full at region from this multiple of the median stop spacing",
        doc="""
        # Meaning
        How much further apart a route's stops must be than a typical
        route's for it to lead at region.

        # Calculation
        - Full at region when the route's mean stop spacing >= long x the
          median over the routes of the map; thin otherwise.

        # Example
        Median 338 m, long 5: routes with stops 1690 m or more apart are
        full at region.
        """,
    ),
    Param(
        "metro",
        "float",
        2.4,
        1,
        100,
        unit="x",
        help="a route is full at metro from this multiple of the median stop spacing",
        doc="""
        # Meaning
        How much further apart a route's stops must be than a typical
        route's for it to lead at metro: rapid transit and the express
        buses spaced like it, besides the region lines.

        # Calculation
        - Full at metro when the route's mean stop spacing >= metro x the
          median; thin otherwise. Below long, or metro has no band of
          its own.

        # Example
        MBTA, median 304 m (4x the default bbox), metro 2.4: from 730 m,
        so 354 (754 m) and CT3 (730 m) are full, SLW and Green E (2.0x)
        thin.
        """,
    ),
)

STEP = {"region": "long", "metro": "metro"}
# Stages run again for region's own graph, in order.
REBUILT = (pairs, skeleton, match, graph_skel, graph_contract, graph_corr)


def spacing(raw: Raw) -> dict[str, float]:
    """Per route name, the trip-weighted mean stop spacing of its patterns
    in m."""
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for p in raw.patterns:
        length = sum(math.dist(a, b) for a, b in pairwise(p.line))
        acc = sums[p.name]
        acc[0] += p.trips * length / max(1, len(p.stop_ids) - 1)
        acc[1] += p.trips
    return {name: s / t for name, (s, t) in sums.items() if t}


def run(
    params: dict,
    feed: Feed,
    raw: Raw,
    graph_layout: Layout,
    levels: dict,
    style: Styled,
    reads: dict[str, dict],
) -> Result:
    sp = style.params
    by_route = spacing(raw)
    median = middle(by_route.values())
    if params["metro"] >= params["long"]:
        raise ValueError("graph_levels.metro must be below graph_levels.long")
    cuts = {n: params[STEP[n]] * median for n in NAMES}
    names = {p.name for p in raw.patterns}
    cs = graph_layout.corridors
    panels = {}
    stats = {
        "median spacing": round(median),
        **{f"{n} cut": round(cuts[n]) for n in NAMES},
    }
    for n in NAMES:
        full = {r for r in names if by_route[r] >= cuts[n]}
        local = frozenset(names - full)
        top = cuts["region"] if n == "metro" else math.inf
        band = [by_route[r] for r in full if by_route[r] < top]
        k = middle(band) / median if band else at_scale(n, levels)
        full_cs = thin_cs = None
        full_raw = raw
        if full and n == "region":
            full_raw = only_routes(raw, full)
            full_cs, own_stats = rebuilt(
                feed, full_raw, reads, scaled_style(style, k), k
            )
            stats |= {f"{n} {key}": v for key, v in own_stats.items()}
        elif full:
            full_cs, _ = corridors(subgraph(cs.real, full, raw))
        if local:
            g = subgraph(cs.graph, local, raw)
            kept = {e: c for e, c in cs.corridors.items() if e in g.edges}
            thin_cs = Corridors(g, kept, cs.real)
        stats[f"{n} k"] = round(k, 2)
        stats[f"{n} full lines"] = len(full)
        lp = scaled(sp, STYLE_PARAMS, k)
        own = scaled(levels, LEVEL_PARAMS, k)
        lay = scaled(graph_layout.params, layout_stage.PARAMS, k)
        st = scaled_style(style, k)
        built = []
        if thin_cs:
            b = graph_style.run(lay, feed, raw, thin_cs, st, local).data
            # the title and real paths once, from the full drawing
            b.scene = replace(b.scene, title="", refs=(), ref_stops=())
            built.append(b)
        if full_cs:
            t0 = time.perf_counter()
            real = {v: node.p for v, node in full_cs.graph.nodes.items()}
            moved, drawn, rounds, _ = laid_out(lay, feed, full_raw, full_cs, st)
            stats[f"{n} layout ms"] = round((time.perf_counter() - t0) * 1000)
            stats[f"{n} rounds"] = rounds
            stats[f"{n} move max"] = round(
                max(
                    math.dist(real[v], node.p) for v, node in moved.graph.nodes.items()
                ),
                1,
            )
            stats[f"{n} room issues"] = drawn.stats["room issues"]
            stats[f"{n} corridors"] = drawn.stats["corridors"]
            built.append(drawn.data)
        panels[n] = svg(
            built,
            lp,
            {graph_style.LOCAL: own["thin"]},
            lambda line, _: line.id != graph_style.LOCAL,
        )
        stats[f"{n} full"] = ", ".join(
            f"{r} {by_route[r] / 1000:.2f} km"
            for r in sorted(full, key=lambda r: -by_route[r])
            if by_route[r] < top
        )
        stats[f"{n} next thin"] = ", ".join(
            f"{r} {by_route[r] / 1000:.2f} km"
            for r in sorted(local, key=lambda r: -by_route[r])[:5]
        )
    rows = [
        *key(sp),
        Key(
            line_swatch(graph_style.LOCAL_COLOR, 2),
            "local lines, thin",
            "every local service merged into one grey line on graph_layout's"
            " city layout, under the long-distance lines, no stops",
        ),
    ]
    return Result(panels, stats, [], None, raw.frame, key=dict.fromkeys(NAMES, rows))


def scaled_style(style: Styled, k: float) -> Styled:
    return replace(style, params=scaled(style.params, STYLE_PARAMS, k))


def only_routes(raw: Raw, routes: set[str]) -> Raw:
    """raw with only routes' patterns and stops, its box their bounds."""
    ps = tuple(p for p in raw.patterns if p.name in routes)
    stops = {s: raw.stops[s] for p in ps for s in p.stop_ids}
    box = bounds([pt for p in ps for pt in p.line])
    return Raw(raw.frame, ps, stops, box)


def rebuilt(
    feed: Feed, raw: Raw, reads: dict[str, dict], style: Styled, k: float
) -> tuple[Corridors, dict[str, object]]:
    """raw's own corridors: pairs to graph_corr, each stage's run at its
    params with every m param x k, and their stats."""
    data: dict[str, object] = {"feed": feed, "raw": raw, "style": style}
    stats: dict[str, object] = {}
    for mod in REBUILT:
        stage = mod.STAGE
        t0 = time.perf_counter()
        result = stage.run(
            scaled(reads[stage.name], stage.params, k),
            **{i: data[i] for i in stage.inputs},
        )
        stats[f"ms {stage.name}"] = round((time.perf_counter() - t0) * 1000)
        kinds = Counter(i.kind for i in result.issues)
        stats[f"issues {stage.name}"] = (
            ", ".join(f"{kind} {c}" for kind, c in sorted(kinds.items())) or "none"
        )
        data[stage.name] = result.data
        if stage.name == "skeleton":
            stats["raster px"] = result.stats["raster px"]
    return data["graph_corr"], stats


def middle(values: Iterable[float]) -> float:
    """The median of values, the upper one of an even count."""
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def subgraph(g: Graph, routes: set[str], raw: Raw) -> Graph:
    """g with only routes, their patterns and stops."""
    ps = [p for p in raw.patterns if p.name in routes]
    return only(
        g, routes, {p.id: p.trips for p in ps}, {s for p in ps for s in p.stop_ids}
    )


STAGE = Stage(
    "graph_levels",
    PARAMS,
    ("feed", "raw", "graph_layout", "levels", "style"),
    run,
    __doc__,
    reads=tuple(m.STAGE.name for m in REBUILT),
)
