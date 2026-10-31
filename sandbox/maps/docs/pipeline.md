# Pipeline

`pipeline.STAGES`, in page order. Each row: module, inputs, output data.
Issue counts and stats are in `baselines/main.json` (`check --diff main`).

| Stage | Module | Inputs | Data | What |
|---|---|---|---|---|
| style | style.py (+ built, hand, ring_draw, transfers, style_svg, geom) | - | `Styled(params, built)` | the look, on hand scenes; its params are shared by later stages |
| raw | raw.py | feed | `Raw` | patterns of one date in the bbox, trips, stops, frame |
| pairs | pairs.py | feed, raw | `Pairs` | opposite-side stop pairs per route |
| skeleton | skeleton.py | raw, style | `Skeleton` | raster, thinning, graph, bridges, hubs and zip forks |
| match | match.py | raw, pairs, skeleton | `Matched` | each pattern's path on the graph, stop snaps |
| order | order.py | raw, match | `Ordered` | route order per edge, crossings |
| corridors | corridors.py | raw, order, style | `Corridors` | tracks, slots, junction kinds, base offsets, links |
| hub_arms | rings.py | raw, corridors, style | `Arms` | per hub: arms, links, ring frame (E1-E4, F1-F3) on the skeleton disks |
| hub_rings | rings.py | raw, hub_arms | `Rings` | entries, bars, stop circle (Q1-Q6) |
| nocut_paths | nocut.py | raw, hub_rings, style | `Rings` | outer and inner paths, transfers (Q7-Q10); arms start at R + ring_run, no disk cut |
| nocut_map | nocut.py | raw, nocut_paths, style | `RingMap` | corridors run in to the hub paths: the map; panel `final` with stop dots |
| sketch | sketch.py (+ sketch_jfk) | feed, raw, style, hub_arms | `Sketched` | one area hand-drawn as strings round pegs (JFK, `hubs/jfk.md`) |

Branch zoom (off unless in `view.branches`): forked `zoom_*` stages on
primary routes, secondaries as an underlay; see `branches/zoom.md`.

Branch graph: stage `graph` (graph.py; feed, raw, pairs) after pairs,
the network as stop nodes and hop edges, no shapes; stage `graph_skel`
(graph_skel.py; feed, raw, pairs, skeleton, match) after match, the
skeleton before hubs as junction and stop nodes; stage `graph_preview`
(raw, graph_skel, style) a rough drawn map from it; stage
`graph_corr` (feed, raw, graph_preview) its pass-through nodes folded
into straight corridors; stage `graph_style` (feed, raw, graph_corr,
style) those corridors drawn by Built in the agreed style; see
`branches/graph.md`.

Not yet in the pipeline: stops outside hubs (markers, termini, transfers)
on `nocut_map`; zoom levels. See `backlog.md`.

## Modules (tokens ~ bytes / 4, 2026-10-26)

| Module | ~tok | Contents |
|---|---|---|
| pipeline.py | 1.1k | stage list, `VIEW`, `SCHEMA`, `load_feed` (pickled), `load_values` |
| check.py | 1.6k | headless runner, baselines |
| server.py | 3.8k | page server, hot reload, basemap extract, `hub` command |
| stages.py | 1.1k | `Stage`, `Result`, `Issue`, `Key`, `Runner` (cache of 4 per stage) |
| params.py | 0.7k | `Param`, `validate`, `resolve` |
| geo.py | 0.7k | `Frame` (lat/lon <-> m), `foot`, `locate` |
| draw.py | 4.2k | tracks, lanes, connectors, caps, path data |
| raw.py | 3.4k | stage raw |
| pairs.py | 7.8k | stage pairs |
| skeleton.py | 10.9k | stage skeleton |
| match.py | 8.5k | stage match (`Net`, `viterbi`, `snap_stops`, `colors`, `coverage`) |
| order.py | 4.7k | stage order (`walks`, `decide`, `order_edge`, `crossings`) |
| corridors.py | 4.4k | stage corridors (`route_links`, `build`) |
| geom.py | 4.2k | junction math: `classify`, `bases`, `Geo`, `set_cuts`, `link_segs`, swaps, `slide_out`, constants |
| style.py | 2.5k | stage style: docstring, `Styled`, `run` |
| style_params.py | 3.8k | style `PARAMS` |
| style_svg.py | 4.4k | scene SVG, caps, slots, tips, map key |
| built.py | 5.6k | `Built`: a scene's tracks, junctions, lanes, line paths, termini |
| hand.py | 3.2k | `HandMixin`: core rails, hand paths, hand / core transfers |
| ring_draw.py | 5.8k | `RingMixin`: Q5-Q10 drawing, `ring_connector` |
| transfers.py | 2.9k | `TransferMixin`: crossings, swaps, z-order, 2b `place` |
| ring.py | 2.8k | Q1-Q6 on plain inputs (`layout`) |
| hub.py | 2.5k | ring hub frame (`ring_hub`: F1-F3) |
| extract.py | 3.8k | skeleton hub to `HubX` and scene source (E1-E4) |
| rings.py | 7.5k | stages hub_arms, hub_rings; `build_rings`, `build_map`, hub drawing |
| nocut.py | 3.5k | stages nocut_paths, nocut_map: `NoCut(Built)`, `arms_inward`, circle issue |
| sketch.py | 4.4k | stage sketch: pegs, tangent strings, end circles, beads |
| sketch_jfk.py | 0.3k | the JFK sketch as data |
| lanes.py | 1.3k | corridor lanes as SVG (`lanes_at`, `lines_layer`) |
| scene.py | 3.1k | scene model and the basic scenes (split, turns, termini, crossings, secondary) |
| hub_scenes.py | 8.6k | hand and ring hub scenes (data), `SCENES` |
| static/app.js | 4.6k | page: params, panels, pan/zoom, hover, help, hot reload poll |

Style scenes, top to bottom in the style panel: split, turns, termini,
crossings, secondary (2a-2c basics); melnea, south_c (hand hubs); south_ring,
south_ring_w, melnea_ring, prudential (ring hubs).
