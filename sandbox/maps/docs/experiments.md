# Experiments

Newest on top. Each entry: date, change, `check --diff main` summary,
verdict. Kept changes also update their stage doc; dropped ones add a
line to Rejected. Entries before the graph-only cleanup name old stages
(`graph_preview` is now `graph_contract`, `graph_style` is drawn inside
`graph_layout`); their baselines are gone.

## 2026-11-02 graph_skel: snaps at an edge end

- Why: Herald St @ Tremont St broke every line through it (rail + bus):
  stop node 147 sat on junction j389 with no edge between them.
- Change: a snap's s (rounded to 3 decimals) is clamped to its edge's
  length, so the zero-length piece to the junction keeps its routes.
- Result: rail + bus 3 edges added (147-j389, 10101-j558, 74611-j279),
  bus 1; Herald's 7 open ends at j388-j398 gone. Verdict: pending.

## 2026-11-02 levels: long-distance laid out on its own

- Change: graph_levels lays out graph_contract's graph with only the
  long-distance routes (`graph.only`, then graph_corr's folding and
  graph_layout's `laid_out`) at each level's scaled params; the local
  routes draw as one thin grey line on graph_layout's corridors under it,
  no markers or transfer links. graph_style.run lost `gaps`. Built: a
  line's lane chain that is a loop no link reaches is walked from its a
  end (bus only raised "local has lanes no link reaches").
- Result (rail + bus): 10 long-distance corridors, 1 round, room 0 at
  metro and region (was 126 / 238 on graph_layout's corridors), about
  50 ms per level. Bus only: no long-distance route, thin line only.
  Other stages byte-identical. Verdict: pending, human looks.

## 2026-11-02 graph_layout: vectorized residuals, analytic Jacobian

- Why: perf step: 94% of graph_layout was the Python `residuals`, about
  25 calls per finite-difference Jacobian (rail + bus 1x 25.7 s, 4x
  427 s on a 2.7 x 5.6 km base bbox).
- Change: `system` builds numpy residuals and a sparse analytic Jacobian
  (`jac=`, no `jac_sparsity`). Residuals equal the old ones to 1e-13;
  the Jacobian matches 3-point differences to 1e-6 relative.
- Result: graph_layout bus 100.9 s to 4.6 s, rail + bus 234 s to 3.0 s.
  Not the same map: one solve on the same input lands up to 3 m from the
  old one even with finite differences over the new residuals (the
  problem is sensitive to rounding), so the rounds differ. Bus: rounds
  2 to 4, room 7 to 4, cross 4 to 8, parallel 1 to 0, move max 267 to
  417 m. Rail + bus: rounds 8 to 4, room 23 to 41, cross 23 to 17,
  angle 68 to 65, move max 1254 to 1077 m. Verdict: pending, human looks.

## 2026-11-01 levels: hand scene, rail feed, graph_levels

- levels (hand scene `scene.LEVELS`, region / metro / city): thin local
  lines in their own slot, `thin_gap`, heavier thin markers
  (`thin_border`), gradient transfer links under the markers, caps split
  by width. Verdicts: close; then wanted the larger gap, links tucked
  under markers, separate caps (all done; last verdict pending).
- Feed: `MAPS_RAIL=1` keeps MBTA tram, subway and commuter rail too.
- graph_levels v1 (graph_layout's corridors at metro and region,
  long-distance by stop spacing >= 5 x median): commuter rail long.
  Verdict: one thin line per corridor, every param scaled evenly. v2:
  local routes merged into one grey line, `levels.scale` per step out.
  Verdict: lay out the long-distance lines on their own (above).

## 2026-10-31 cleanup: graph only

- Change: main line archived (tag `maps-archive-2026-10-31`): stages
  order, corridors, hub_arms, hub_rings, nocut_paths, nocut_map, sketch,
  graph, graph_style (now drawn only inside graph_layout); graph_preview
  renamed graph_contract with no panel; hand and ring hubs out of Built
  and the style gallery; hubs, zips and refit out of skeleton, so
  graph_skel takes match's output instead of rematching.
- Result: graph_skel, graph_corr, graph_layout/layout byte-identical;
  graph_layout/style only a transfer tip text. match without disks: far
  1205 to 124, unmatched 53.7 to 0.6 km. Baselines reset to `main`.

## 2026-10-31 graph: big stops as one cluster node

- Why: Ruggles and Nubian were clusters of stop nodes and loop junctions
  40 to 150 m apart, closer than their 10 to 13 line bundles are wide:
  corridors shorter than their turns (room), cubic connectors, and at
  Ruggles the arrival / departure platforms (76 m apart) split the
  terminating lines into 16 open ends.
- Change: graph_preview `cluster` (1.0): after snap and walk, each stop
  node, busiest first, takes the nodes within cluster x routes x pitch,
  plus the far node of any edge from one of them shorter than that (at
  1.0 the disk edge fell between j382 / j388, 48 m apart, leaving an
  out-and-back spur); only nodes whose routes all touch the cluster's
  stops stay in (without it South Station took 501 / 504 / 505 passing
  by). Node at the mean of its stops. graph_style: a stop node where no
  cover's bars fit gets a stop on its busiest end and a `transfer` issue
  instead of raising (Haymarket j145).
- Result vs graph_wide: graph_corr nodes 270 to 237, crossings 235 to
  89, cycles 26 to 14. graph_style room 138 to 94, cubic 410 to 221,
  open 65 to 47, transfer 6 to 10. graph_layout room 144 to 7, cubic 395
  to 94, open 65 to 42, slide 59 to 78, move max 77 to 267 m, corridors
  over 30 m off 53 to 74. Ruggles one node, 4 ends, transfer fits;
  Nubian one node (16 routes, 6 ends), transfer no clean spot. K 1.25
  takes more (crossings 71) but at 1.5 Ruggles takes the Tremont St
  stops. Verdict: pending, human looks.

## 2026-10-31 graph: lines end at their stop marker

- Why: the human saw lines running past a stop marker or bar to end
  flat, and South Station with a bar and a separate stop.
- Change: `graph_style`: a line ending at a kept stop node ends at its
  marker on that end, the transfer's bar (stop under it) or the stop
  where it slid; corridors shrunk by room left as they are.
- Result: main line unchanged (only branch stages import graph_style).
  Open 65 to 61 (South Station SL1 / SL2 / SL3 / SLW), slide 55 to 54.
  Left: map edge 26, 20 on room-shrunk corridors at the big junctions,
  15 past the last stop to a junction. Big junction options measured
  (box 12): snap, route-scaled snap, room clusters, hold, raster regions.
  Verdict: pending, human looks.

## 2026-10-31 graph: wide bbox, stops merged by walk

- Why: South Station's stops sat at separate nodes with no transfer;
  the 2.7 x 5.6 km bbox was too small to judge big junctions.
- Change: raw.bbox to [42.30, -71.10, 42.37, -71.03] (5.8 x 7.8 km, 59
  routes); nocut_map out of STAGES. graph_preview `walk` (50 m): stop
  nodes under walk apart are contract candidates with snap's edges,
  edge or not. New cases from the wide bbox: a kept stop node with every
  corridor left out has no stop (Back Bay, 39 snapped onto a spur);
  Built starts a line with no free end at its first lane (55, loops at
  both ends); slid stops stay inside the lane between the cuts; a
  transfer cover whose end's lanes share no point does not fit.
- Result: main line unchanged vs q6_facing (old bbox). Merged away 188
  to 199 (corner pairs, Ruggles, Dudley). graph_style room 138, cubic
  410; graph_layout rounds 2, room 144. walk 55+: j429 (Nubian) no
  cover's bars fit. Baseline `graph_wide`.

## Rejected, do not retry without a new reason

Skeleton
- Lower brush to avoid neck rungs: rungs appear at every brush (15 at 20).
- Mask opening for necks: a union of brush disks is unchanged by it.
- Dropping edges no match uses: 695 is a Viterbi shortcut SL1 / SL3 need.
- Bridge test by heading alone: crossing links score 0 too.
- Brush 75: 19.5 km unmatched.

Main line (archived, tag `maps-archive-2026-10-31`)
- Shapes first, then hubs as disks laid out by ring rules (E/F/Q):
  hundreds of special cases at big junctions; the graph line replaced it.
  Its full Rejected list is in the archive's `experiments.md`.
