# History

Not read by default. What each phase did, in a line or two; decisions
still in force are in the stage docs.

## Old sandbox (stop graph, deleted 2026-10-25)

`sandbox/maps_prev/`: nodes from stops, edges between consecutive stops,
fold, stems, lanes by a divergence comparator, CPH markers, 11 feeds
(Calgary as acceptance). Kept lessons: scale is everything (merge and
simplify in px at the level, never per feed); `share` drops rare paths
cleanly; lane ordering by the divergence comparator is correct and cheap
(ported to order.py); the basemap is the page weight; pairs.py, draw.py's
tracks / connectors and the Range server came from it.

## This sandbox (restarted 2026-10-17)

- 0: harness: params schema in code, params.json values, per-stage cache,
  help docs, map keys, pmtiles basemap via go-pmtiles and MapLibre.
- 1: stop pairing (pairs.py).
- 2a-2c: CPH style on synthetic scenes: bundles, corners, splits,
  transfers with slots and corner arcs, secondary service.
- 3a: skeleton from a raster of shapes. 3b: route matching (Viterbi).
- 4: ordering on skeleton edges.
- 5a: junction situations (T, fork, swap, node crossing) as scenes.
- 5b: corridors on MBTA. 5c: trim and connect (stage junctions, forced T).
  5d: stops on the junctions drawing. 5e: fixes: concentric turns, slot
  swap X, neck bridges, junction refit, straightest through pair, plain
  frame (unforced), route union links, tight corners.
- 5f: junction disks: hubs replace junction merging, zip forks.
- 5g: hub 1056 solved by hand (melnea). 5h: R1-R12 proposer, South
  Station by hand. 5i-5j: South Station transfer, SL4 Y, south_c fixes.
- 6a-6b: ring model prototype and outer zone joins. 6c-6e: rules from
  skeleton to ring hub (E, F), hub 861. 6f: ring hubs on the MBTA map
  (stages hub_arms to ring_map).
- 2026-10-25 reset: ring is the main line; junctions, stops, plain, the
  proposer, the 5a scenes and maps_prev removed; style.py split; check.py,
  baselines and hot reload added; docs moved to `sandbox/maps/docs/`.
- 2026-10-29 trim: the disk-cut stages hub_paths and ring_map and
  hub_arms' recenter rounds removed (nocut replaced them; last in
  baseline `busiest_fork`). Recentered disks, as measured then:

Measured 2026-10-26, `main` before and after (hub_paths / ring_map):

| | skeleton disks | recentered |
|---|---|---|
| circle past the disk / under ring_run | 22 / 53 | 1 / 10 |
| ring issues | 390 | 265 |
| bends outside / capped arcs / cubic joins | 167 / 70 / 48 | 108 / 45 / 37 |
| 45 deg pairs / nothing fits / ribbons | 47 / 19 / 32 | 42 / 6 / 20 |
| hubs failed | 0 | 1 (88: route 43 has no room on n) |
| room / lane | 0 / 3 | 7 / 4 |
| hub notes | 115 | 136 |
| frozen (`cycle`) | - | 8: 184 812 838 885 950 967 1010 1036 |
| overlap / swallow | 0 / 0 | 18 / 7 (722/732 by 293 m, 221/1064 219 m) |
