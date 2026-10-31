# Experiments

Newest on top. Each entry: date, change, `check --diff main` summary,
verdict. Kept changes also update their stage doc; dropped ones add a
line to Rejected. Entries before the graph-only cleanup name old stages
(`graph_preview` is now `graph_contract`, `graph_style` is drawn inside
`graph_layout`); their baselines are gone.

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

## 2026-10-31 graph: transfers on a circle

- Why: j160 paired 11 with itself (11 on both bars); j153's bars sat 5 m
  from the node; curves did not follow a circle.
- Change: graph_style ranks every minimal cover of ends by lines on two
  bars, ends inside the curve's turn, then the farthest bar (smallest
  circle). Each curve is an arc about where the two near lanes cross,
  radius at least `transfer_r` (30 m), bars that far along the lanes, so
  it is tangent to both bars; bars where every lane of the end runs.
  No such spot: bars mid-lane, `connector` curve, `transfer` issue. Stops
  on the node's ends up to the farthest bar are dropped (the transfer
  stands for them). graph_preview: runs with an out-and-back on one edge
  are drawn without it instead of skipped (8 and 41 lost 13 edges).
- Result: main line unchanged vs q6_facing. graph_layout: 13 transfers,
  radius median 36.8 m, max 191 m (j213); `transfer` 4 (j116, j68 no
  clean spot; j213, j74 a line on two bars); 9 stops dropped. j160:
  11 / SL4 / SL5 to 9. Verdict: pending, human looks.

## 2026-10-30 graph: transfers at junctions

- Why: a junction with a stop never drew a transfer; 41 node stops had
  no marker at all.
- Change: graph_style picks, per kept stop node, the fewest ends whose
  bars cross every route there (two: closest to 90 deg apart, then most
  trips). One: a stop on that end. More: a bar on each where all its
  lanes run, a curve from the busiest bar to each other along the bar
  centerlines (`connector`, as core transfers).
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0). 13
  transfers, unmarked 41 to 0, slide 24 to 52 (graph_layout), curve apex
  to node median 31 m, max 141 m (j50); far apexes follow long free cuts
  (bars 92 to 230 m apart). Verdict: pending, human looks.

## 2026-10-30 graph: lines as the union of their corridors

- Why: j59 (SL4), j235 (CT3, 17, 18), j166 / j170 (47) drew lines
  ending mid-network. Links came only from walks, and a terminus loop
  has no walk through it.
- Change: graph_corr keeps the corridor a walk starts or ends inside
  (its far end), instead of cutting the walk to the nearest kept node.
  graph_style links every unlinked end of a route at a node where the
  route has other corridors to its straightest one there.
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0). open 57
  to 31 (all left are a route's only corridor at the node), crossings
  35 to 42, graph_layout room 3 to 1, cubic connectors 67 to 66, node
  stops unmarked 41 to 48. Verdict: pending, human looks.

## 2026-10-30 graph: layout solver

- Why: the human picked a layout solver after graph_style: free angles,
  scipy least_squares, min length from graph_style's cuts.
- Change: stage `graph_layout` moves graph_corr's kept nodes. Residuals:
  hold x move; each corridor's shortfall from its two end cuts plus 1 m
  (at least min_edge), the cuts computed inside the residual from the
  positions as Built's free cuts (r x tan(turn / 2), plus the S on the
  branch end); near parallels as stage graph measures them. Rounds while
  room drops. Built: on a corridor with shrunk cuts, stops stay inside
  the lane left (a stop slid outside it raised "no line drawn").
- First try, fixed needs per round from the drawing plus a pairwise
  min_angle term: room only 57 to 41 over 5 rounds, needs up to 1488 m.
  The cuts come from near hairpins (j262: corridors 17 deg apart, a
  163 deg turn, 6.7 r), which stretching cannot meet; dropped for cuts
  from geometry.
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0);
  graph_style slide 21 to 16 from the Built change. hold 1 / 0.2 / 0.05
  / 0.01: room 53 / 41 / 3 / 3, move max 121 / 239 / 367 / 363 m. At
  0.05: move median 9.6 m, 97 of 153 nodes over 1 m, cubic connectors
  154 to 67, cross 0, parallel 0, angle 17 (measured only), corridors
  over 30 m off 27 to 38. Verdict: pending, human looks.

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
