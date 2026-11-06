# Pipeline

`pipeline.STAGES`, in page order. Each row: module, inputs, output data,
panel keys.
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
| cuts | cuts.py | raw, graph_corr, style | `Cuts(pins, failing, clear, pitch, cas)` | cut test with pins on graph_corr's corridors at `scale` x the style's widths, pin to pin and pin to corridor; panel `cuts` |
| merge | merge.py | raw, graph_corr, cuts | `Merged(graph, cuts, members, steps)` | nodes of failing cuts and clearances merged worst first, retested after each, until cuts' test passes; panel `merged` |
| bands | bands.py | raw, merge | `Bands(graph, cuts, paths, wraps)` | merge's corridors as tight bands around other nodes' pins at cuts' widths, checked with shapely; raises on a failing cut or clearance; panel `bands` |
| bands_map | bands_map.py (+ graph_style) | feed, raw, style, graph_corr, merge, bands | none | merge's graph drawn along the band paths, graph_corr's stops carried by fraction, with and without transfers; overlap check of the drawn pieces; panels `bands-map`, `bands-map-plain` |
| graph_layout | graph_layout.py (+ graph_style) | feed, raw, graph_corr, style | `Layout(corridors, params)` | kept nodes moved for room at turns; panels `layout` and `map` |

Library modules with no stage: graph.py (types, rule issues,
debug drawing), graph_style.py (corridors to a `scene.Scene` drawn by `Built`,
transfers at stop nodes), order.py (slot order rule).

## Cost (2026-11-02, bbox 5.8 x 7.8 km, all route types)

`check`: skeleton about 9 s, match about 7 s, cuts about 4 s, merge about 12 to 17 s, bands about 0.8 s, bands_map about 2 to 3 s (2026-11-05),
graph_layout about 3 s, the rest under 1 s each; peak about 2 GB. The before side runs the same
in its own process, about 30 s.

## Modules (tokens ~ bytes / 4, 2026-11-02)

| Module | ~tok | Contents |
|---|---|---|
| pipeline.py | 2.0k | stage list, `VIEW` and `FEED` groups, `SCHEMA`, `load_feed` (pickled per route types), `load_values`, `running`, `stage_json` |
| check.py | 1.7k | headless runner, baselines, `--json` |
| server.py | 4.5k | page server, hot reload and self-restart, `Before` worktree run, basemap extract |
| stages.py | 1.2k | `Stage`, `Result`, `Issue`, `Key`, `Runner` (cache of 4 per stage, unique panel keys) |
| params.py | 0.7k | `Param`, `validate`, `resolve` |
| geo.py | 0.7k | `Frame` (lat/lon <-> m), `foot`, `locate` |
| draw.py | 4.2k | tracks, lanes, connectors, caps, path data |
| raw.py | 3.4k | stage raw |
| pairs.py | 7.8k | stage pairs |
| skeleton.py | 6.8k | stage skeleton |
| match.py | 9.0k | stage match (`Net`, `viterbi`, `snap_stops`, `colors`, `coverage`) |
| order.py | 2.2k | `decide`, `order_edge`, `crossings` |
| graph.py | 2.7k | `Graph`, `Node`, `Edge`, `measure` (short, angle, cross, parallel), `svg` |
| graph_skel.py | 1.7k | stage graph_skel |
| graph_contract.py | 3.2k | stage graph_contract (`contract`, `clusters`), `slot_order` |
| graph_corr.py | 2.5k | stage graph_corr (`corridors`, `panel`) |
| cuts.py | 3.9k | stage cuts (`Cuts`, `crossing_lines`, `test`, `clearance`, `issues`, `panel`) |
| merge.py | 4.1k | stage merge (`State` incremental pin cuts, `contract`, `panel`) |
| bands.py | 3.8k | stage bands (`hulls`, `funnel`, `tight`, `facing`, `route`, `verify`, `panel`) |
| bands_map.py | 2.6k | stage bands_map (`carried`, `disks`, `pieces`, `overlaps`) |
| graph_style.py | 6.2k | `scene`, transfer covers and bars, `terminate`, `run` (the drawing) |
| graph_layout.py | 4.0k | stage graph_layout (`ends`, `system`, `solve`, `moved`, `laid_out`) |
| geom.py | 4.3k | junction math: `classify`, `bases`, `Geo`, `set_cuts`, `free_cuts`, `link_segs`, swaps, `slide_out`, constants |
| built.py | 5.8k | `Built`: a scene's tracks, junctions, lanes, line paths, stops, termini |
| transfers.py | 2.8k | `TransferMixin`: crossings, swaps, z-order, 2b `place` |
| scene.py | 2.4k | scene model and the style scenes (split, turns, termini, crossings, secondary) |
| style.py | 1.9k | stage style: docstring, `Styled`, `run` |
| style_params.py | 3.4k | style `PARAMS` |
| style_svg.py | 3.9k | scene SVG, caps, slots, tips, map key |
| static/app.js | 6.4k | page: running line, pipeline DAG (mermaid), params, panels and before panels, pan/zoom, hover, help, hot reload poll |
