# Graph branch plan

Read `sandbox/maps/docs/branches/graph.md` first. One box per agent, then stop.

## Box 1: the graph, measured

- [x] Stage `graph` (raw, pairs): stop nodes (pair groups merged), hop
      edges, straight at real positions; issues short, angle, cross,
      parallel. First run: 257 nodes, 311 edges, angle 64, cross 157,
      parallel 13, short 0.
- [x] Human: topology from the skeleton, before hubs, instead of stop
      hops.

## Box 2: the plain skeleton as a graph

- [x] Stage `graph_skel` (raw, pairs, skeleton, match): skeleton functions
      up to before hubs, patterns matched and stops snapped on it with
      match's code; junction and stop nodes, straight edges, same issues.
      First run: 407 nodes (163 junctions, 244 stops), 478 edges; short
      100, parallel 17, angle 10, cross 2 (stage graph: cross 157,
      angle 64).
- [x] Human: looks fine, but wants to see where it leads; one-way pairs
      stay two streets (merging them costs too much accuracy).

## Box 3: rough preview

- [x] Stage `graph_preview` (raw, graph_skel, style): edges under `snap`
      contracted, routes in slots (global trips rank) along straight
      edges, miter joins, stop dots. Throwaway, not the agreed style.
      First run: 309 nodes (98 merged away), 377 edges, widest 7.
- [x] Human: compare `graph_preview/preview` with `nocut_map/final`;
      continue the branch or park it. Continue, with per-edge slot order.

## Box 4: slot order per edge

- [x] `graph_preview` slots by order.py's rule on the contracted graph's
      walks (straight edges: direction is the whole edge, no tie rejudge);
      `crossing` and `cycle` issues. First run: crossings 35 (global rank
      374; main line order 52), cycles 2 (j213-j217, j63-j74).
- [x] Human: look at `graph_preview/preview` at j213 / j217 and j170 /
      j176; pick the next candidate. Corridors.

## Box 5: corridors

- [x] Stage `graph_corr` (feed, raw, graph_preview): nodes with two edges
      carrying the same routes folded into straight corridors between
      kept nodes, stops as fractions along them, real path faint; plain
      issues and per-corridor slot order. First run: 153 nodes, 221
      corridors; angle 15, cross 3, parallel 2, short 0; crossings 35,
      cycles 1; deviation max 410 m, 27 corridors over 30 m.
- [x] Human: look at `graph_corr/corridors` at j46-j66, j239-j256 and
      j50-j56 (largest deviations) and the cross at j33-j48; pick the
      next candidate. Agreed-style draw.

## Box 6: agreed-style draw

Decided: every node with 3 or more ends (T, crossing, fork, 5 and 6
ends) draws by per-line connectors: corridors at their real angles, each
end's lanes cut back for the widest turn there, each line a concentric
arc-line-arc connector from its lane in to its lane out, busier line on
top where lines cross. Branch scenes only; the main line keeps its rules.
Node kinds on graph_corr: end 32, bend 3, fork 46, T 45, crossing 25,
5+ ends 2.

- [x] Stage `graph_style` (feed, raw, graph_corr, style): graph_corr's
      corridors as a `scene.Scene` (straight corridors, routes as lines
      in their slot order, links from the walks, stops at their
      fractions) drawn by `built.Built(free=True)` with per-line
      connectors at every node of 3+ ends. First run: 217 corridors,
      113 free nodes; connector 154, room 57, open 57, slide 21; 37
      stop nodes unmarked.
- [x] Human: compare `graph_style` with `nocut_map/final`. Next: layout
      solver.

## Box 7: layout solver

Decided: free angles (no 45 deg snap), scipy `least_squares`, min
length from graph_style's cuts.

- [x] Stage `graph_layout` (feed, raw, graph_corr, style): graph_corr's
      kept nodes moved by `least_squares` against `hold` x each node's
      move: each corridor at least its end cuts, computed from the
      current positions (r x tan(turn / 2) plus S, as Built's free cuts),
      so a hairpin can open instead of stretching; no near parallels;
      rounds while room drops. Built keeps stops inside a shrunk lane.
      First run (hold 0.05): room 57 to 3, move median 9.6 m, max 366 m
      (node 121), cubic connectors 154 to 67, cross 0, parallel 0,
      corridors over 30 m off 27 to 38.
- [x] Human: compare `graph_layout/style` with `graph_style/style`, at
      the largest moves (121, j176, j94, j262) and the room left (j40-j41,
      j41-j42, 121-j260). Cleaner than graph_style; terminus loops like
      j59 (SL4 on j57-j59-j64) still broken.

## Box 8: lines are the union of their corridors

Decided: direction agnostic; a route's line ends only where it has no
other corridor at the node. Simplify the graph until robust before any
accuracy.

- [x] graph_corr: a walk starting or ending at a folded node keeps its
      corridor's far end (it was cut to the nearest kept node, losing the
      corridor). graph_style: at a node, a route's end that no walk links
      joins the route's straightest other end there (two ends: through;
      lollipop loops: a fork onto the stem). Open 57 to 31, all at a
      route's only corridor there; crossings 35 to 42; node stops
      unmarked 41 to 48 (a node stop is marked only where a line ends).
- [x] Human: `graph_layout/style` at j59 (SL4), j235 (CT3, 17, 18) and
      j170 (47); pick the next simplification. Loops stay (no dropping
      redundant corridors). graph_style looks close to prod ready: change
      it as little as possible. Next: transfers at junctions, then j235 /
      j166 simplification.

## Box 9: transfers at junctions

Decided: a transfer at every junction where one service can be changed
for another (the style's transfer). 42 kept nodes have a stop, 3+ ends
and 2+ routes (j59 among them); none draw one today.

Agreed: stops at the node only; the fewest ends whose bars cross every
route there; one end: no bar, the plain stop marker on it; more: a bar
on each, curves from the busiest bar leaving and entering along the bar
centerlines, apex near the node center.

- [x] graph_style: per kept stop node the fewest bars (two ends closest
      to 90 deg apart, then most trips); one: a stop on that end (slides
      out of the cuts); more: bars where all that end's lanes run, curve
      by `connector` (core transfer's construction, radius up to the bar
      gap). 13 transfers (2 bars each), node stops unmarked 41 to 0,
      slide 24 to 52; curve apex to node median 31 m, max 141 m (j50,
      bars 230 m apart; j160 64 m, 108 m apart): bars sit past the free
      cuts, so the apex follows the cuts.
- [x] Human: j160 paired 11 with itself, j153 too tight; transfers
      should follow a circle as on the main line.
- [x] graph_style: covers ranked by lines on two bars, ends inside the
      turn, then the smallest circle; each curve an arc about where the
      near lanes cross, radius at least `transfer_r` (30 m), bars on it
      where all lanes run (tangent); no clean spot: mid-lane bars and a
      `connector` (`transfer` issue); stops up to the farthest bar
      dropped. graph_preview draws runs with an out-and-back instead of
      skipping them (loops of 8 / 41). graph_layout: radius median 37 m,
      max 191 m (j213); `transfer` 4: j116, j68 no clean spot, j213, j74
      a line on two bars.
- [ ] Human: `graph_layout/style` at j160, j153, j74, j213, j116;
      `graph_preview/preview` at j257 (8, 41).

## Box 10: brush by lines on a path (j235, j166)

Idea (human): scale the skeleton brush by the number of lines on a path,
so busy one-way pairs like j232-j235 / j236-j239 merge into one street
while single routes keep the narrow brush. graph_skel rasterizes with
skeleton's `brush`, so it does reach the graph; branch-only param.

- [ ] Measure first: per brush rule, j235 and j166 before / after, nodes,
      corridors, open, crossings.
- [ ] Human: pick the rule.

## Box 11: wider bbox, transfers by distance

Decided (human): transfers by distance, not parent_station (less reliant
on the feed; walking distance for buses, longer when zoomed out for
trains); stops close enough merge into one node, so box 9 draws the
transfer.

- [x] raw.bbox [42.312, -71.083, 42.362, -71.05] to [42.30, -71.10,
      42.37, -71.03] (5.8 x 7.8 km, 59 routes). nocut_map out of STAGES
      (code kept). New cases, now drawn: a kept stop node whose corridors
      are all left out (Back Bay, 39: snapped onto a spur no walk runs
      on) has no stop; a line with no free end (55: loops at both ends)
      starts at its first lane; slid stops stay inside the lane between
      the cuts. Old bbox: graph_style / graph_layout stats unchanged.
      graph_layout on the wide bbox: rounds 2, room 140 to 145.
- [x] Human: graph_style and graph_layout similar and reasonable on the
      wide bbox; problems at big stations. Merge by loosening contract.
- [x] graph_preview `walk` (50 m): stop nodes under walk apart join
      snap's edges as contract candidates, shortest first, same guard
      (merged position within walk of every member). Merged away 188 to
      199: corner pairs (Washington St / E Berkeley St, Melnea Cass /
      Harrison), Ruggles, Dudley / Blue Hill Ave, City Point. walk 0 gives
      the old output. Bars: an end whose lanes share no point does not
      fit (Nubian, lanes shrunk by room to 1 m apart). At walk 55+
      graph_style raises "j429: no cover's bars fit" (Nubian): first case
      for box 12. Baseline `graph_wide` (check.py --until graph_layout).

## Box 12: big junctions (hand-off)

State: wide bbox [42.30, -71.10, 42.37, -71.03], walk 50, baseline
`graph_wide`. graph_style: room 138, cubic connectors 410, open 65,
slide 55, transfer 6. graph_layout: rounds 2, room 138 to 144 (it stops
when room stops dropping). Node ids shifted with the bbox (box 10's j235
/ j166 are other nodes now).

Problem: big stations are clusters of junctions joined by corridors
shorter than their turns need (room), so lanes shrink to a point,
connectors go cubic and transfer bars find no spot. Worst, by room +
cubic + ends:
- Nubian: j419, j423, j427, j429 (stop), j434, j436, j439; 3-4 ends,
  6-10 routes each, 2-4 room issues each.
- Haymarket / Surface Rd: j139, j145 (stop, transfer no clean spot),
  j147, j148 (stop).
- Also j388 (13 routes), j204 (6 ends, Lincoln St @ Essex St).

- [x] Agent: options for handling big junctions (no code yet): e.g.
      merging a cluster of junctions into one node (contract by
      cluster, not by edge), a station node drawn as one transfer, the
      layout solver growing short corridors, scaling snap / walk by
      routes at a node. For each: what it changes, measured on
      `graph_wide` where cheap (check.py --set ... --diff graph_wide),
      which of Nubian / Haymarket it fixes. Rules: principles over
      special cases, measured bbox-wide; simpler graph over stop
      accuracy; direction agnostic; unhandled cases raise; ask before
      style changes.
- [ ] Human: pick an option. Options measured: global / route-scaled
      snap (Nubian room 16 to 5-10, raises "no cover's bars fit"),
      room-cluster contraction (graph_corr raises on a ring), layout hold
      (no effect, keeps a worse round). Raster junction regions (corridors
      painted at routes x pitch, overlap at 30 deg+, compact faces filled,
      one pass): Nubian one region at any r, Haymarket only at face r 80.
      Deferred: Haymarket may stay split; line ends first (box 13).

Notes: the sandbox server is run by the human (never start a second
one); full check.py runs can be killed for memory while it runs, so use
--until graph_layout. sketch raises KeyError '1194' on the wide bbox (a
hand drawing for the old bbox). nocut_paths still runs (10-15 s).

## Box 13: lines ending past their stop

Open ends on graph_wide (65): map edge 26, a line ending at a kept stop
node whose stop slid out of the cuts 24 (South Station j199 SL1 / SL2 /
SL3 / SLW: stop 100 m before the transfer bar, line on to the node; the
other 20 on corridors shrunk by room at 17861, 17862, 64, 83091, 121,
74614), past the last stop to a junction 15.

- [x] graph_style: a line ending at a kept stop node ends at its marker
      on that end: the transfer's bar (stop under it, joined caps), else
      the stop where it slid; corridors shrunk by room left as they are.
      Open 65 to 61, slide 55 to 54 (graph_layout open 65 to 60).
- [ ] Human: `graph_style/style` at South Station (j199). Next: the 20
      on room-shrunk corridors (big junctions) or the 15 past the last
      stop.

Hand-off: the 20 open ends on room-shrunk corridors are at Ruggles
(17861, 17862: lines 15, 22, 23, 28, 44, 45, 65, 85), Nubian (64: 171),
Surface Rd @ Hanover St (83091: 89/93), JFK/UMass (121: 41) and Silver
Line Way (74614: SLW). Measurement scripts (run with PYTHONPATH=repo
root, scripts dir): `sandbox/maps/docs/branches/graph_tools/`:
`junctions.py` (param sets and contract variants, issues near sites,
room clusters; needs `proto.py`), `regions.py` (raster junction
regions), `ends.py` (open ends by cause).

## Box 14: big stops as one station node (Ruggles, Nubian)

Decided (human): a disk-merged station node; lose accuracy at big
junctions for which lines stop there and where they come from. Watch for
nodes glancing the disk's side. Haymarket: path of least resistance.

- [x] graph_preview `station` (1.0): each stop node, busiest first,
      takes nodes within station x routes x pitch and the far ends of
      edges from them shorter than that; only nodes whose routes all
      touch the station's stops. graph_style: no cover fits, a stop on
      the busiest end (`transfer` issue). graph_layout room 144 to 7,
      cubic 395 to 94, open 65 to 42; move max 77 to 267 m.
- [ ] Human: `graph_layout/style` at Ruggles (j376), Nubian (j415),
      Haymarket (j127, j139, j145), South Station (j199); the largest
      move; pick station 1.0 or 1.25; save a new baseline.

## Candidates (human picks after box 1)

- [x] Slot order per edge that avoids crossings (order.py's rule on this
      graph) instead of one global rank (box 4).
- [x] Contract degree-2 nodes into corridors: the junction graph, stops
      as positions along edges (box 5).
- [x] Draw the contracted graph in the agreed style via `scene.Scene` +
      `built.Built`; T and crossing nodes by per-line connectors (box 6).
- [ ] Layout solver: move nodes to clear the issues (min edge, min angle,
      45 deg entries), near real positions.
- [ ] Accuracy: pull edges toward the shapes while every rule holds.
- [ ] Zoom branch on graph_style instead of nocut_map (ZOOM_PLAN phase 2).
