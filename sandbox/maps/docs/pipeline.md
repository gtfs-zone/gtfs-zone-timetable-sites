# Pipeline

`pipeline.STAGES`, in page order. Each row: module, inputs, output data.
Issue counts and stats are in `baselines/main.json` (`check --diff main`).

| Stage | Module | Inputs | Data | What |
|---|---|---|---|---|
| style | style.py (+ built, transfers, style_svg, geom, scene) | - | `Styled(params, built)` | the look, on hand scenes; its params are shared by later stages |
| raw | raw.py | feed | `Raw` | patterns of one date in the bbox, trips, stops, frame |
| pairs | pairs.py | feed, raw | `Pairs` | opposite-side stop pairs per route |
| skeleton | skeleton.py | raw | `Skeleton` | raster, thinning, graph, spurs, bridges |
| match | match.py | raw, pairs, skeleton | `Matched` | each pattern's path on the graph, stop snaps |
| graph_skel | graph_skel.py | feed, raw, match | `Graph` | skeleton junctions and stop snaps as nodes, straight edges |
| graph_contract | graph_contract.py | graph_skel, style | `Graph` | short edges, close stops and big stops contracted; no panel |
| graph_corr | graph_corr.py | feed, raw, graph_contract | `Corridors` | pass-through nodes folded into straight corridors, slot order |
| graph_layout | graph_layout.py (+ graph_style) | feed, raw, graph_corr, style | `Corridors` | kept nodes moved for room at turns; panel `style` is the map |

Library modules with no stage: graph.py (types, rule issues, debug
drawing), graph_style.py (corridors to a `scene.Scene` drawn by `Built`,
transfers at stop nodes), order.py (slot order rule).

## Cost (2026-10-31, `main`, bbox 5.8 x 7.8 km, 59 routes)

graph_layout ~105 s of a ~2 min `check` (2 rounds; a graph_style draw is
~0.2 s, so nearly all of it is the solve, not profiled yet); skeleton 5 s,
match 4 s, the rest under 1 s each. Peak memory: see `backlog.md` (bbox).

## Modules (tokens ~ bytes / 4, 2026-10-31)

| Module | ~tok | Contents |
|---|---|---|
| pipeline.py | 1.2k | stage list, `VIEW`, `SCHEMA`, `load_feed` (pickled), `load_values` |
| check.py | 1.5k | headless runner, baselines |
| server.py | 3.5k | page server, hot reload, basemap extract |
| stages.py | 1.1k | `Stage`, `Result`, `Issue`, `Key`, `Runner` (cache of 4 per stage) |
| params.py | 0.7k | `Param`, `validate`, `resolve` |
| geo.py | 0.6k | `Frame` (lat/lon <-> m), `foot`, `locate` |
| draw.py | 4.1k | tracks, lanes, connectors, caps, path data |
| raw.py | 3.4k | stage raw |
| pairs.py | 7.8k | stage pairs |
| skeleton.py | 6.7k | stage skeleton |
| match.py | 8.9k | stage match (`Net`, `viterbi`, `snap_stops`, `colors`, `coverage`) |
| order.py | 2.2k | `decide`, `order_edge`, `crossings` |
| graph.py | 2.7k | `Graph`, `Node`, `Edge`, `measure` (short, angle, cross, parallel), `svg` |
| graph_skel.py | 1.7k | stage graph_skel |
| graph_contract.py | 3.1k | stage graph_contract (`contract`, `clusters`), `slot_order` |
| graph_corr.py | 2.5k | stage graph_corr (`corridors`, `panel`) |
| graph_style.py | 5.8k | `scene`, transfer covers and bars, `terminate`, `run` (the drawing) |
| graph_layout.py | 2.7k | stage graph_layout (`ends`, `solve`, `moved`) |
| geom.py | 4.3k | junction math: `classify`, `bases`, `Geo`, `set_cuts`, `free_cuts`, `link_segs`, swaps, `slide_out`, constants |
| built.py | 5.6k | `Built`: a scene's tracks, junctions, lanes, line paths, stops, termini |
| transfers.py | 2.8k | `TransferMixin`: crossings, swaps, z-order, 2b `place` |
| scene.py | 2.0k | scene model and the style scenes (split, turns, termini, crossings, secondary) |
| style.py | 1.9k | stage style: docstring, `Styled`, `run` |
| style_params.py | 3.3k | style `PARAMS` |
| style_svg.py | 3.8k | scene SVG, caps, slots, tips, map key |
| static/app.js | 5.5k | page: params, panels, pan/zoom, hover, help, hot reload poll |
