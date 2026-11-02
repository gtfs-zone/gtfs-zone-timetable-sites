# Pipeline

`pipeline.STAGES`, in page order. Each row: module, inputs, output data.
A stage's `reads` are other stages whose resolved params it gets, part
of its cache key.
Issue counts and stats are in `baselines/main.json` (`check --diff main`).

| Stage | Module | Inputs | Data | What |
|---|---|---|---|---|
| style | style.py (+ built, transfers, style_svg, geom, scene) | - | `Styled(params, built)` | the look, on hand scenes; its params are shared by later stages |
| levels | levels.py | style | its params | hand scene `scene.LEVELS` at region / metro / city; `scale`, `thin` params shared with graph_levels |
| raw | raw.py | feed | `Raw` | patterns of one date in the bbox, trips, stops, frame |
| pairs | pairs.py | feed, raw | `Pairs` | opposite-side stop pairs per route |
| skeleton | skeleton.py | raw | `Skeleton` | raster, thinning, graph, spurs, bridges |
| match | match.py | raw, pairs, skeleton | `Matched` | each pattern's path on the graph, stop snaps |
| graph_skel | graph_skel.py | feed, raw, match | `Graph` | skeleton junctions and stop snaps as nodes, straight edges |
| graph_contract | graph_contract.py | graph_skel, style | `Graph` | short edges, close stops and big stops contracted; no panel |
| graph_corr | graph_corr.py | feed, raw, graph_contract | `Corridors` | pass-through nodes folded into straight corridors, slot order |
| graph_layout | graph_layout.py (+ graph_style) | feed, raw, graph_corr, style | `Layout(corridors, params)` | kept nodes moved for room at turns; panel `style` is the map |
| graph_levels | graph_levels.py | feed, raw, graph_layout, levels, style; reads pairs to graph_corr's params | - | long-distance routes laid out again at metro, at region on their own graph past the bbox (pairs to graph_corr run again), local ones thin under them |

Library modules with no stage: graph.py (types, rule issues, `only`,
debug drawing), graph_style.py (corridors to a `scene.Scene` drawn by `Built`,
transfers at stop nodes), order.py (slot order rule).

## Cost (2026-11-02, bbox 5.8 x 7.8 km)

`check` bus only: skeleton 8.6 s, graph_layout 4.6 s (2 to 4 rounds),
match 3.5 s, the rest under 1 s each. With `MAPS_RAIL=1`: skeleton 9.3 s,
match 6.9 s, graph_layout 3.0 s, graph_levels 5.9 s (region's own
graph: skeleton 3.7 s, match 0.9 s; peak 2.2 GB). graph_layout was
100.9 s / 234 s before its residuals and Jacobian were vectorized
(`experiments.md`). Scaling with bbox area and peak memory: `backlog.md`
(bbox).

## Modules (tokens ~ bytes / 4, 2026-11-02)

| Module | ~tok | Contents |
|---|---|---|
| pipeline.py | 1.3k | stage list, `VIEW`, `SCHEMA`, `ROUTE_TYPES` (`MAPS_RAIL`), `load_feed` (pickled), `load_values` |
| check.py | 1.6k | headless runner, baselines |
| server.py | 3.5k | page server, hot reload, basemap extract |
| stages.py | 1.1k | `Stage`, `Result`, `Issue`, `Key`, `Runner` (cache of 4 per stage) |
| params.py | 0.7k | `Param`, `validate`, `resolve` |
| geo.py | 0.7k | `Frame` (lat/lon <-> m), `foot`, `locate` |
| draw.py | 4.2k | tracks, lanes, connectors, caps, path data |
| raw.py | 3.4k | stage raw |
| pairs.py | 7.8k | stage pairs |
| skeleton.py | 6.8k | stage skeleton |
| match.py | 9.0k | stage match (`Net`, `viterbi`, `snap_stops`, `colors`, `coverage`) |
| order.py | 2.2k | `decide`, `order_edge`, `crossings` |
| graph.py | 2.9k | `Graph`, `Node`, `Edge`, `only`, `measure` (short, angle, cross, parallel), `svg` |
| graph_skel.py | 1.7k | stage graph_skel |
| graph_contract.py | 3.2k | stage graph_contract (`contract`, `clusters`), `slot_order` |
| graph_corr.py | 2.5k | stage graph_corr (`corridors`, `panel`) |
| graph_style.py | 6.1k | `scene`, transfer covers and bars, `terminate`, `run` (the drawing) |
| graph_layout.py | 4.0k | stage graph_layout (`ends`, `system`, `solve`, `moved`, `laid_out`) |
| graph_levels.py | 1.7k | stage graph_levels (`spacing`, `subgraph`, `run`) |
| levels.py | 2.9k | stage levels (`level`, `drawn`, `links`, `scaled`, `at_scale`, `key_rows`) |
| geom.py | 4.3k | junction math: `classify`, `bases`, `Geo`, `set_cuts`, `free_cuts`, `link_segs`, swaps, `slide_out`, constants |
| built.py | 5.8k | `Built`: a scene's tracks, junctions, lanes, line paths, stops, termini |
| transfers.py | 2.8k | `TransferMixin`: crossings, swaps, z-order, 2b `place` |
| scene.py | 2.4k | scene model and the style scenes (split, turns, termini, crossings, secondary, `LEVELS`) |
| style.py | 1.9k | stage style: docstring, `Styled`, `run` |
| style_params.py | 3.4k | style `PARAMS` |
| style_svg.py | 4.2k | scene SVG (per-line widths, marker filter, borders), caps, slots, tips, map key |
| static/app.js | 5.6k | page: params, panels, pan/zoom, hover, help, hot reload poll |
