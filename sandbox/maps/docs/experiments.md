# Experiments

Newest on top. Each entry: date, change, `check --diff main` summary,
verdict. Kept changes also update their stage doc; dropped ones add a
line to Rejected.

## 2026-10-31 graph: big stops as one station node (branch graph)

- Why: Ruggles and Nubian were clusters of stop nodes and loop junctions
  40 to 150 m apart, closer than their 10 to 13 line bundles are wide:
  corridors shorter than their turns (room), cubic connectors, and at
  Ruggles the arrival / departure platforms (76 m apart) split the
  terminating lines into 16 open ends.
- Change: graph_preview `station` (1.0): after snap and walk, each stop
  node, busiest first, takes the nodes within station x routes x pitch,
  plus the far node of any edge from one of them shorter than that (at
  1.0 the disk edge fell between j382 / j388, 48 m apart, leaving an
  out-and-back spur); only nodes whose routes all touch the station's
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

## 2026-10-31 graph: lines end at their stop marker (branch graph)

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

## 2026-10-31 graph: wide bbox, stops merged by walk (branch graph)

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

## 2026-10-31 graph: transfers on a circle (branch graph)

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

## 2026-10-30 graph: transfers at junctions (branch graph)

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

## 2026-10-30 graph: lines as the union of their corridors (branch graph)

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

## 2026-10-30 graph: layout solver (branch graph)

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

## 2026-10-30 graph: corridors in the agreed style (branch graph)

- Why: the human picked drawing the corridor graph in the agreed style,
  T and crossing nodes (and 5+ ends) by per-line connectors.
- Change: stage `graph_style` builds a `scene.Scene` from graph_corr
  (lanes in its slot order, links from the slot order's walks, stops at
  their fractions) and draws it with `Built(free=True)`. Free mode: every
  node of 3+ ends is a `free` junction (geom `free_cuts`, `free_radius`):
  each end's lanes stop at the most any link through it needs (concentric
  turn tangent, plus an S between offsets on the end with fewer lines),
  one connector per line; no corridor crossings found; a short corridor's
  cuts shrink (`room`); a line end with no stop ends flat (`open`).
  Built.line_paths also starts a further chain from a link off a drawn
  lane when no lane has a free end (it raised there before).
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0). 217
  corridors (4 only walked out and back left out), 39 lines, 190 stops;
  free nodes 113, bends 8; connector 154, room 57, open 57, slide 21;
  37 kept stop nodes have no marker (every line goes on). S on both ends
  instead: room 70, connector 144. Verdict: pending, human looks.

## 2026-10-30 graph: corridors between kept nodes (branch graph)

- Why: the human picked folding degree-2 nodes into corridors after the
  per-edge slot order.
- Change: stage `graph_corr` on graph_preview's graph: a node with two
  edges carrying the same routes is folded; corridors joining the same
  two nodes (or a node to itself) keep their middle folded node. Straight
  corridors, stops as fractions, plain issues and per-corridor slot order.
  graph_preview's slot order and crossing / cycle issues moved to
  functions both stages call (graph_preview output unchanged).
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0). Nodes 309
  to 153, 221 corridors, 155 stops along, 1 node kept to split; short 0,
  angle 15, cross 3, parallel 2; crossings 35, cycles 1 (j213-j217, j63-j74
  gone). Deviation max 410 m (j46-j66, route 43), median 0, 27 over 30 m.
  Verdict: pending, human looks.

## 2026-10-30 graph: slot order per edge (branch graph)

- Why: the human continued the branch after the preview and picked
  per-edge slot order over one global trips rank.
- Change: `graph_preview` orders each edge's routes with order.py's
  comparator on the contracted graph's walks (straight edges, so reach is
  the whole edge and tie 0); `crossing` and `cycle` issues, stat
  `crossings global rank` for comparison.
- Result: main line unchanged vs q6_facing (PYTHONHASHSEED=0). Crossings
  374 to 35, cycles 2 (j213-j217, j63-j74). Verdict: pending, human looks.

## 2026-10-30 graph: rough preview map (branch graph)

- Why: the human wants to see where the graph branch leads before more
  boxes.
- Change: stage `graph_preview`: snap contraction (30 m), global slot
  order, straight offset lines, miter joins. Page search now finds any
  data-id or tip text, not only hubs.
- Result: main line unchanged. 309 nodes, 377 edges. Verdict: continue.

## 2026-10-30 graph: plain skeleton as the graph (branch graph)

- Why: stage graph's hops skip stops and junctions (cross 157, angle 64);
  the human asked for the raster skeleton as the basis.
- Change: stage `graph_skel`, the skeleton before hubs with stops snapped
  on it, straight edges; `Matched.params` added (no panel changes).
- Result: main line unchanged vs q6_facing. 407 nodes, 478 edges; cross
  2, angle 10, parallel 17, short 100. Verdict: pending, human looks.

## 2026-10-30 graph: stops-and-hops graph, measured (branch graph)

- Why: test starting from a graph and pushing toward the shapes, instead
  of cleaning up shapes.
- Change: stage `graph` (pair groups merged, hops as straight edges).
- Result: main line unchanged vs q6_facing. 257 nodes, 311 edges; angle
  64, cross 157, parallel 13, short 0. Verdict: pending, human looks.

## 2026-10-30 Keep hub-to-itself edges that leave the disk (839 west, dropped)

- Why: as above, without overlapping disks: merge as before, but keep an
  edge between two members of one hub as a loop corridor when part of it
  runs outside r.
- Measure first: 67 such edges at 25 hubs (839: 10, 32-551 m outside).
- Change: `skeleton.hubs` removes a loop only when nothing of it is past r.
- Result: skeleton raises (`zip_arms`: hub 772, a self-loop among more
  than 4 arms). Arm ends with loops kept: 839 26, 873 22, 1092 21,
  1140 18, 943 15; a zip holds at most 12 (4 groups of 3), and 25 hubs
  go over 4. Needs a new arm model (an arm per edge end) through zip,
  refit, match and hub_arms.
- Dropped: the loops make the merged hubs' arm counts unworkable.

## 2026-10-30 Hub merge must cover its members (839 west, dropped)

- Why: 839 merged 10 junctions in a chain; the farthest (61) is 337 m
  from its center, r 133. Edges between members became loops and were
  removed (merged lines 36, 37, 39-41), so the streets 501 / 504 / 505
  use west of the hub vanished and they matched nw -> 839 -> w with a
  205 m out-and-back on 1265. Same spread at 1092 (+132 m past r), 915
  (+110).
- Change: `skeleton.hubs`: skip a merge whose disk, at its placed center
  (`busiest`), leaves a member outside r.
- Diff vs `q6_facing`: hubs 87 -> 110, edges removed in disks 178 -> 134;
  34 hub pairs left overlapping (up to 112 m); nocut_paths raises
  (`streets`: hub 31 has no traced chain, all its edges run to
  overlapping neighbors). 501 no longer enters 839 (now 838 / 848 / 830),
  but keeps 34-47 m and 84 m out-and-backs near 848.
- Dropped: disks may no longer overlap after merging, and later stages
  rely on that.

## 2026-10-30 Q6 gap skips lines turning into the neighbor (839)

- Why: 839's R 110 came only from the nw / w gap, whose facing lanes are
  the same lines (501, 504, 505 nw -> w, not stopping). Human: their
  hairpin may reach the hub center; keep it simple and general.
- Change: `ring.fits`: per neighboring entry pair, the facing side's
  outermost lanes whose lines run between the two entries are left out
  of the gap test (none left: no test). Drawing unchanged.
- Diff vs `pair_clothoid`: R 839 110 -> 43, 828 51 -> 40, 233 and 1025
  45 -> 40; ring issues 46 -> 44 (ribbons 828 n, 839 w gone); bends
  zones overlap 1 -> 0. 839's hairpins cap to 4-12 m (were 14-31).
  Not yet looked at by the human.

## 2026-10-30 Hub pair S falls back to a clothoid (839 / 828)

- Why: 847 (839 ne to 828 sw) skipped its pair S as cubic (bars 20 m
  sideways, 22 deg apart, 43 m between circles), so Q9's per-line cubics
  on 3 m of street drew a squiggle.
- Change: `pair_track`: where only a cubic fits, one G1 clothoid bar to
  bar (847: center min r 26 m). Q9 cubic issues on paired lines dropped.
- Diff vs `pre_pair_clothoid`: pairs drawn 92 -> 94 (847, 948), skipped
  cubic 2 -> 0, ring issues 62 -> 46 (stale cubics), lane starts 204 ->
  186. Not yet looked at by the human.

## 2026-10-29 Corridor ends bend onto their entries (Q11)

- Why: the 43 cubic joins were arms reaching R + ring_run beside their
  entry's radial (2-22 m), with no room for an S; where Q9 found room the
  S sat outside the hub instead (267 nw, 15 / 41). Human: curve the
  corridor onto the entry, merging corridors or dropping short ones.
- Tried first: Q9 never leaves the arm outside the arm start, the step
  done inside (radial run shortened, then up to 180 deg). Cubic 43 ->
  229, 7 cut issues: the step only moved to just inside R + ring_run.
  Human: "not the goal". Reverted.
- Change: nocut_paths runs twice. Pass 1 as before gives entries, R and
  offsets; each plain arm's corridor end is then replaced by a G1
  clothoid (pyclothoids) from its lanes' center on the entry's radial at
  R + ring_run out to the street, the first that keeps its smallest
  radius >= `bend_r` (100 m) within `reach`; two bends with under 2 x
  reach between them join as one clothoid, unless its lanes would not
  leave both zones. Pass 2 on those corridors, Q1's far points pinned.
- Diff vs `q1_pairs`: nocut_paths ring 104 -> 80 (cubic 43 -> 17,
  ribbon 5 -> 7: + 784 se, 818 n, 1135 nw, - 850 ne; the rest same),
  starts median 30 -> 5 m, over 50 m 36 -> 4; bends 164, joined 39,
  under bend_r 39, zones overlap 1 (818 / 829, street kept); nocut_map
  lane 1 -> 0, stops off drawn lanes 11 -> 9.
- Left cubics: 818 / 829 (10, corridor 836 kept), 37, 767, 784, 790,
  928 (2), 952. Not yet looked at by the human.

## 2026-10-29 Q1 avoids 45 deg pairs (Q8a)

- Change: `ring.entries`: an arm alone on its nearest entry may take the
  free neighbor its angle leans toward; the pick has the fewest links on
  neighboring or one entry, then the fewest moves, then the least error.
- Diff vs `trim`: nocut_paths ring 154 -> 104 (45 deg 34 -> 17, inner arc
  capped 37 -> 20, ribbon 13 -> 5, on one entry 21 -> 16, cubic 43 -> 43),
  hub_rings ring 55 -> 39, style ring 10 -> 8; nocut_map lane 0 -> 1 (SL3
  on edge 972 ends inside a collapsed corner). Cleared 194, 219, 228, 971,
  1046; fewer at 231, 252, 767, 790, 800, 1110. Traded one entry for a
  45 deg pair: 889, 898. New cubic: 89.
- Left (17): merged hubs 739, 767, 790, 829; bundled arms (not moved)
  1012, 928; 233, 889, 898. Human: "pretty much all looks good". Kept,
  baseline `q1_pairs`.

## 2026-10-29 Q1 entry from the arm's point 60 m out (194)

- Why: 194 (route 11 split onto a one-way pair) had F2's core 65 m out
  (disk r 56), past nw's start, so nw and se both took entry 7 by angle
  from the core and se lost its lane.
- Tried: entry by the arm's heading (tangent at start, or over 60 m):
  ring 154 -> 170-177, 3 express; zip branches leave one fork heading
  apart (1102 ne2 / sw2 -91 / +87) and arms leave the disk off-radial.
- Kept: angle from the core of the track's point 60 m out (`FAR`). Diff
  vs `pre_q1h`: ring 154 -> 146 (hub_rings 55 -> 51, style 10 -> 8),
  pairs drawn 77 -> 78, starts over 50 m 30 -> 33. 23 hubs move an arm.
  194 5 -> 0; worse by 1-2: 790, 767, 889, 89, 898, 971.

## 2026-10-30 Hub r from the widest arm (trial, G1: 1102 / 1355)

- Change: skeleton param `arm_r`: r = corner + (most routes on one arm,
  corner m out) x pitch, not all routes near the junction; a merged hub
  takes its members' largest. True in params.json for the human's look.
  `sketch_jfk.ENDS` re-picked for it (n 1360, w 1194, e 1191, same points).
- Diff vs `pre_arm_r`: hubs 80 -> 87, unmatched km 40.5 -> 38.6, crossings
  64 -> 52, corner 43 -> 37, nocut ring 80 -> 62, zips 36 -> 31; overlap
  3 -> 5, circle 1 -> 3, passer 27 -> 31, swallow 0 -> 1, ending lanes
  30 -> 34, start max 80 -> 165 m. Sketch unchanged. Baseline `arm_r`.
- 1102: 207 r 100 -> 89, 211 111 -> 100, 189 < 208 m: two plain crossings
  (hubs 207, 211), no zip fork 1355. 1096 still merged (195 / 206).

## 2026-10-29 Sketch end n re-picked

- Change: `sketch_jfk.ENDS` n 1391 -> 1378 (route 16's corridor into the
  JFK hub, renumbered by busiest; same hub end, 401.6 m out lands on the
  same point).
- Diff: sketch runs again; string lengths as in `split`, max bead shift
  14.8 -> 9.5 m (corridors moved with busiest).

## 2026-10-29 Trim: nocut is the only map

- Change: stages hub_paths and ring_map removed, and hub_arms' recenter
  rounds (param `recenter`, off); sketch takes hub_arms' corridors (what
  ring_map passed it).
- Diff vs the pre-trim tree (PYTHONHASHSEED=0): only the hub_arms panel
  (plain dashed disks, no move vectors) and its recenter stats. Sketch's
  KeyError '1391' is unchanged. Baseline `trim`.

## 2026-10-29 Final panel with stops (F1)

- Change: nocut_map panel `final`: lanes and hubs as nocut_map, no stop
  circles, disks or skeleton. Bars only at hubs; other stops a white dot
  (`stop_dot` 2.5 m) per serving line, on its lane or along a hub pair's
  S. Tips: hub bars list the hub's stops and lines, dots stop names, ids
  and lines.
- Diff vs `pre_final`: only the new panel; 368 dots, 10 stops off drawn
  lanes. Awaiting the human's look.
- Fix 1: page prefixes each panel's def ids and url(#) refs with its key
  (a ref into a hidden panel's defs drew no arc gradient or bar border);
  dots bordered like style markers, under the arcs and bars.

## 2026-10-29 Merged hub at its busiest member (trial, G1: 1102)

- Change: skeleton param `busiest`: after merging (unchanged, at the
  members' mean), a hub of 2+ junctions moves to the mean of its members
  with the most routes within brush / 2; r unchanged. In params.json for
  the human's look.
- Diff vs `no_recenter`: unmatched km 47.4 -> 40.5, far 1154 -> 949,
  conflict 57 -> 68, crossings 56 -> 60, corner 50 -> 53, hub 46 -> 43,
  overlap 0 -> 3 (37 / 784 0 m, 818 / 829 68 m, 850 / 889 18 m), nocut
  ring 157 -> 145, nocut failed 0 -> 1 (1214 in this tree: sw has no
  corridor past R + ring_run), circle 0 -> 1. `sketch` errors: its JFK
  scene names node 1391, which this tree numbers differently.
- 1102: at 211 (lower crossing, 6 routes), which reads cleanly. 207 (upper
  crossing) is 208 m out, past r 111: its streets reach the hub through a
  zip fork on the avenue nw, and the upper crossing is drawn as a corridor
  junction with a stub ending at it.
- Verdict: human (2026-10-29): "1102 looks good now, but 1355 is in the
  wrong place". Kept, true in params.json.
- Follow-up, zip fork where its arms part (kept, unreviewed): 1355 is
  1102's zip fork, placed at r along the avenue (-645, 299), 90 m short of
  207 where its three arms (avenue nw, upper street ne / sw) part. A zip
  group whose lines share points from the hub out past r now forks at
  their last shared point (`shared_run`), trunk along the shared points,
  branches from there; else at r as before. Diff vs `no_recenter`:
  busiest off: crossings 56 -> 60, corner 50 -> 43, nocut ring 157 -> 147
  (one refit, 8.8 m). busiest on: nocut ring 154 (145 without the fork
  rule), crossings 64, corner 43, failed 1, overlap 3. Baseline
  `busiest_fork`. Skeleton 1102: fork on 207. nocut_map there: a cut tick
  across the bundle at the fork and a green lane stopping short of it.

## 2026-10-28 No recenter (kept), zip by street heading (dropped), G1: 1102 / 1096

- Change: three params, written to params.json for the human's look.
  hub_arms `recenter` false: disks stay the skeleton's. skeleton
  `zip_street`: zip pairs arms by their street's heading over the first
  40 m past r, not by the direction from the hub center. skeleton
  `zip_near`: a zip branch joins its street at its first point past r,
  not ahead of the fork within fork / 2 or at 2 r.
- Defaults (true / false / false) reproduce `split` exactly.
- Diff vs `split`, each on top of the previous:
  - recenter off: cycle 9 -> 0, overlap 11 -> 0, swallow 3 -> 0, hub 68 ->
    46, ending lanes 42 -> 31, hub_arms 28 s -> 2 s; nocut ring 142 -> 157,
    circle 5 -> 0; hub_paths ring 267 -> 392. 1096 stays on its upper T
    (was 225 m NE: its arm 1098 lost room in round 1, then its two arms on
    one street let the core slide).
  - zip_near alone (with recenter off): unmatched km 47.4 -> 42.3, nocut
    ring 137, circle 1, corridors corner 50 -> 91.
  - all three: unmatched km 41.2, crossings 56 -> 78, corner 91, ending
    lanes 34, nocut ring 119, circle 1, lane 5. 1102 a clean X through the
    stop (R 81 -> 47), but its zip branches hook sharply past the forks.
  - zip_street without zip_near: unmatched km 72.6 (branches cut across
    blocks to 2 r).
- Tried and dropped (scratch): no disk-overlap merge (hubs 80 -> 221,
  crossings 237, nocut errors); merge by fixed center distance 90 / 120 /
  150 m and merge r with half the bundle (overlaps up, nocut KeyError on
  corridor 1193). Merge distances run 20 to 215 m with no gap; 1102's
  crossings overlap by 3 m (r 100 + 111, 208 m), 1072 / 1096 clear by
  17 m (r 100 + 100, 217 m).
- Verdict: human (2026-10-29) on 1102's X: "looks very bad, I liked it
  much better before". zip_street / zip_near removed from the code;
  recenter false kept in params.json. Human: "1096 looks great".
  Baseline `no_recenter`.
- The hub_arms panel hash varies with PYTHONHASHSEED (two draw orders,
  same stats): a panel-only diff there is noise.

## 2026-10-28 Parallel edges between close hubs merged (kept, 880)

- Change: skeleton param `split` (90 m). After hubs, before zips: two hubs
  joined by 2+ edges with under split between their disks (centers - both
  r) keep only the shortest edge; a hub left under 3 edges is dissolved.
- Skeleton gaps: 917 / 952 12, 1072 / 1096 17, 811 / 818 32, 1029 / 1046
  36, 256 / 1177 41, 270 / 273 44, 818 / 829 56 (1287 an empty duplicate),
  790 / 800 57, 856 / 880 83 merged; 20 / 739 100 next. Hubs 256 (JFK),
  270, 273 dissolve.
- Diff vs `e1_tails`: edges 240 -> 219, hubs 83 -> 80, unmatched km 44.1
  -> 47.4 (dropped streets, bridged by jump), ending lanes 52 -> 42,
  overlap 16 -> 11, swallow 6 -> 3, nocut failed 2 -> 0, nocut ring 173
  -> 142, circle 15 -> 5. New overlaps 1029 / 1046, 1072 / 1096 (1096's
  disk swallows 1072, corridor 1098 ends inside it: 3 lines stop there).
- 856 / 880: 501 / 504 one bundle from 856 into 880, fork there.
- `sketch_jfk.ENDS` n moved to 1391 (1425 joined into it).
- Verdict: waiting for the human's look. Baseline `split`.

## 2026-10-28 Walks that end off the skeleton leave the hub (kept, E1)

- Change: E3 counts a walk's first or last visit as leaving the disk when
  the walk starts or ends inside it, the pattern's first or last stop lies
  past r + corner, and the shape reaches that stop (not cut by the raster).
- Diff vs `e1_loops`: only 829; ending lanes 55 -> 52. 501 / 504 / 505
  dir 1 arrive on sw2 and end at stop 6551, 280 m out past nw over a street
  not in the skeleton: their walk stopped at nw 88 m (r 184), so sw2 was a
  hub end drawn as a loop to the bar. Now linked sw2 -> nw.
- Without the shape check, 159 (4, 7) and 1012 (742) at the bbox's east
  edge got stubs and a hairpin to the edge.
- 829's R stays 75: set by 11 and 7 (nw to entry 0, outermost in its
  7-line bundle), not by the loop; hub ends are not in Q6.
- Verdict: loop gone in pictures; waiting for the human's look. Baseline
  `e1_tails`.

## 2026-10-28 Terminal loops linked through (kept, E1)

- Change: E3 links a route through a hub when its patterns start at a
  stop within r + corner leaving on one arm and end there arriving on
  another, 45 deg or more apart, with no link on either (`extract.py`).
- Diff vs `b1_pairs`: ending lanes 63 -> 55, links 444 -> 440; nocut ring
  issues unchanged (173); hub_paths ring 306 -> 309 ("bends outside the
  disk", not in nocut). Linked: 46 (43 s / ne, SL5 s / se), 790 (354
  w / e), 952 (39 ne / n; 952 still fails, A1b).
- Under 45 deg it is a U-turn: 880's 55 (w / w3, 7 deg) landed on one
  entry and was not drawn; 829's SL4 (sw / w, 26 deg) became a hairpin.
  Both keep two hub ends.
- Verdict: 46 and 790 run straight through the stop in pictures; waiting
  for the human's look. Baseline `e1_loops`.

## 2026-10-28 Hub pairs drawn as one S; match.jump 250 (kept, A4b / A5 / B1)

- Change: match.jump 150 -> 250 (818: route 4's 100-200 m match gaps
  left single visits on ne / n, drawn as hub ends that looped). nocut
  `pair_s`: a corridor between plain arms of two laid out hubs is one S
  per line bar to bar (params pair_run 5, pair_max 1000).
- Diff vs `a3_inner`: crossing 78 -> 63, hub 81 -> 74, overlap 13 -> 16,
  nocut ring 156 -> 173 (jump), circle 13 -> 15; pairs drawn 73, skipped
  8; pair_max 50 / 100 / 200 / 400 draws 5 / 10 / 20 / 48.
- Verdict: human: 37 / 784, 267 / 268, 889 / 850, 1110 / 215 "look
  great"; 818 loops gone. Baseline `b1_pairs`.

## 2026-10-28 No cut: inner fillets shrink before R grows (looked at, A3)

- Change: nocut param `inner` (20 m): at each R, Q6 tries the inner
  fillets 0, 5, ... m tighter, down to an inside edge of `inner`, before
  growing R; Q8 draws them with that shrink.
- Diff vs `a1_cut`: only nocut; ring 177 -> 156, failed 4 -> 2 (37, 784
  back), room 1 -> 0; 40 hubs smaller (818 72 -> 48, 863 100 -> 75).
  inner 30: same counts, 818 57. inner 10: express 2 -> 3.
- Verdict: no visible fix (human: 818 "no", 37 / 784 "still broken");
  kept in nocut for now, R is not the cause there.

## 2026-10-28 No cut: no lane leaves its arm inside R + ring_run (kept, A1)

- Change: issue `cut`; last exit measured on each lane at its offset, not
  the centerline; also for zip branches and arms starting at a zip fork
  (818 sw had s 0 at its fork); an arm with no corridor past R + ring_run
  fails its hub.
- Diff vs `pre_a`: only nocut; cut 26 -> 0, ring 192 -> 177, circle
  15 -> 13, starts over 50 m 138 -> 123, failed 0 -> 4 (37, 784, 917,
  952: overlapping zones).
- Verdict: kept, pending the human's look at 818 and the 4 failed hubs.

## 2026-10-28 No cut: spokes as traced streets (pending, phase 2 item 7)

- Change: `skeleton.Skeleton.inner` keeps each hub's traced lines inside
  the disk (junction out to the first point past r); nocut replaces each
  laid out hub's non-zip spoke by its line (from the core when the line
  starts R + ring_run or more from it), spans moved along. 6 of 243 arms
  keep their spoke (corridor starts at another node, or a neighbor's zip
  rebuilt it).
- Diff vs `last_exit`: only nocut; cubic 53 -> 54, ribbon 18 -> 19,
  express 1 -> 2, starts over 50 m 132 -> 138, circle 15.
- Verdict: waiting for the human's look. At R + ring_run the arms' heading
  off radial barely changes (267 sw 4 deg both, 928 nw 52 both): the
  spoke's shape is not what makes the cubics.

## 2026-10-28 No cut: spokes re-aimed at the core (dropped, phase 2 item 7)

- Change: in nocut, each laid out hub's non-zip spoke runs straight from
  the core center (all 83 cores are off their skeleton junction, median
  22 m) to where the corridor leaves the skeleton disk.
- Diff vs `last_exit`: only nocut; cubic 53 -> 55, circle 15 -> 20 (818),
  express 1 -> 2.
- Verdict: dropped; the spoke's aim is not what makes the cubics.

## 2026-10-28 No cut rings (pending, phase 1)

- Change: new stages nocut_paths / nocut_map (`nocut.py`): same rings,
  no disk cut; arms start at R + ring_run and Q9 takes the innermost start
  that fits (reach 200 m). Zips as today. `stages/nocut.md`.
- Diff vs `pre_nocut`: only the new stages. Bends outside 114 -> starts
  (median 30 m, 137 over 50 m), cubic joins 41 -> 63, express 1 -> 5,
  circle 32, room 1.
- Last exit (arm starts where the corridor leaves R + ring_run for good):
  cubic 63 -> 53, express 5 -> 1, circle 32 -> 15; 1079 clean (its spokes
  aim at the skeleton's center and crossed the circle).
- Verdict: waiting for the human's look. Inside the old disk the corridor
  is a skeleton spoke, not the street.

## 2026-10-27 Hub merge only along a short edge (dropped)

- Measure first: hub_arms `passer` issue (kept): a route through a hub
  near none of its member junctions (3: hubs 20, 216, 971), or a bundle
  crossing it with no route joining, leaving or ending (25, e.g. SL1-SL3
  and SLW at 1012, 1 at 172 / 192 / 983 / 1060).
- Change: overlapping disks merge only when a skeleton edge between their
  junctions is shorter than r_i + r_j (edge alone chain-reacts: hub 739,
  26 arms). Before vs after on the same tree (match.jump in): hubs 83 ->
  86, passer 28 -> 29, overlap 13 -> 20, swallow 5 -> 7, hub notes 81 ->
  96, ring 50 / 290 -> 40 / 271, room 7 -> 11, component 1 -> 2.
- Verdict: passers are not from merging; they are bundles a hub cuts
  although nothing happens to them there. Dropped.

## 2026-10-26 Hand sketch of the JFK area (pending)

- Change: new stage `sketch` (`sketch.py`, data `sketch_jfk.py`): hubs
  242 / 1100 as strings round 3 pegs, no disk; log in `hubs/jfk.md`.
- Diff: only `sketch` new (4 strings, 3 beads, max bead shift 15.9 m).
- Verdict: waiting for the human's look; main baseline not saved.

## 2026-10-26 Drop E3's zip-loop rule (kept)

- Change: removed "a loop into one zip branch and out by another ends in
  the hub on its busiest branch"; same-zip visits stay links.
- Diff: hub notes 136 -> 90 (21 loop notes plus cascaded drops), arms
  301 -> 314, zips 41 -> 48, hub_paths ring 265 -> 328 (27 "X and Y on one
  entry"), lane 4 -> 3, overlap 18 -> 17, swallow 7 -> 5; 984 / 1100
  change via neighbor disks under recenter.
- Of the 21 firings: 8 terminus loops (450, 92, 93, SLW, 47), 10 match /
  zip artifacts (SL1-SL3 at 838; 8, 19, 47, CT3 at 1017 walk n, nw, sw,
  s), 3 unclear (4 at 699 / 761, 10 at 861). Human: drop for now, replace
  later (backlog).

## 2026-10-26 Recenter: the disk centered on its ring (promoted)

- Change: hub_arms moves each disk onto its F2 core, r = max(R +
  ring_run, move + skeleton r) so the skeleton's disk stays inside;
  re-extracted until every hub changes under 1 m (MAX_ROUNDS 12, same
  panels as 15). Forks kept (cutting zip branches at the disk edge breaks
  F3). 8 hubs cycle and keep the skeleton disk.
- Diff vs old main: circle past disk 22 -> 1, ring 390 -> 265 (bends
  outside 167 -> 108, cubic joins 48 -> 37, capped arcs 70 -> 45), hub
  notes 115 -> 136, room 0 -> 7, lane 3 -> 4, overlaps 18, 1 hub fails
  (88), hub_arms ~23 s. Human: looks way better; promoted, looks good.

## 2026-10-26 Branch pod: clamped core, peapod hubs (dropped)

- Change: on fit's hooks, F2's core clamped within `drift` of the disk
  center; overlapping disks merged only when stop circles plus ring_run
  overlap, else peas cut at their radical line, with waist corridors as
  1 m arms of both peas.
- Round 1 (skeleton disks), ring issues at drift 0 / 20 / 50 / free: 77 /
  81 / 90 / 91. 70 of 73 hubs still need to grow at every drift (need
  median 129-141 m, max 613 m at hub 925, core 3 m off). Outer-zone paths
  set the size, not the core offset.
- Full loop: see Rejected. The best variant (no forced merge, no push)
  converged in 7 rounds: 66 hubs, pods of 2 / 2 / 16 / 38 peas, r median
  170 m, 58% of the bbox in cuts, ring 238 (203 on waist arms), cross 90,
  through 130, waist seam 39 m. Dropped; main byte-identical.

## 2026-10-25 Branch fit: hubs as big as their drawing (dropped)

- Change: R grew with no cap (45 deg pairs as 135 deg fillets), r grew
  until every hub path started inside the disk, a grown disk took in every
  node inside it, overlapping disks merged into their enclosing circle.
- Round 1: 70 of 73 hubs need to grow, mostly 150-500 m. Uncapped, merging
  chain-reacts into one disk over the bbox (r 3.3-4.5 km at corner 5-45).
- `cap` 150 / 250 / 400: ring 105 / 22 / 10 (main 390), 28 / 47 / 61% of
  the bbox in disks, 0 / 4 / 22 merges. Dropped; main byte-identical.

## 2026-10-25 Sandbox reset

- Removed stages plain, plain_stops, junctions, stops; ring stages are the
  main line. Removed the hub proposer, scenes tee / fork / swap / node,
  `sandbox/maps_prev/`. Split style.py into style, style_params, geom,
  built, hand, ring_draw, transfers, style_svg; hub scenes into
  hub_scenes.py. Added `check.py`, `pipeline.py`, hot reload.
- Diff: every kept stage byte-identical; style panel changed only by the
  removed scenes. Baseline `main` saved.

## Rejected, do not retry without a new reason

Skeleton
- Skip hub merges that leave a member outside r (2026-10-30): disks
  then overlap (34 pairs) and nocut_paths breaks.
- Keep member-to-member edges leaving a merged disk as loops (2026-10-30):
  839 gets 26 arm ends, 5 hubs over the zip's 12.
- Lower brush to avoid neck rungs: rungs appear at every brush (15 at 20).
- Mask opening for necks: a union of brush disks is unchanged by it.
- Dropping edges no match uses: 695 is a Viterbi shortcut SL1 / SL3 need.
- Bridge test by heading alone: crossing links score 0 too.
- Hub merge by fixed center distance or a half-bundle r, or no merge:
  overlaps up, nocut errors (G1, 2026-10-28).
- Zip pairing by street heading (+ branches at the first point past r):
  1102's X through the stop "looks very bad" (human, 2026-10-29).
- Brush 75: 19.5 km unmatched.
- Refit guard skipping moves away from a shape through the node: skips 57
  and gives back most gains. Lower `straight`: no help (far 163 at 5 deg).
- `junction` 50 for split crossings: chains 4 nodes into one 6-way node
  (moot since hubs replaced merging).

Junctions (stage removed 2026-10-25)
- Forced right-angle T / crossing with trimmed stubs, tight corners and
  room scaling: short edges between junctions cannot hold a forced 90 deg
  turn (a 4-line turn at corner 45 needs ~70 m per side), so hundreds of
  `room` / `connector` issues and stops sliding up to 500 m. Replaced by
  hub disks (5f). The `plain` unforced variant halved the issues but kept
  the same squiggle at short edges.

Hubs
- nocut spokes re-aimed at the core center (2026-10-28): cubic 53 to 55,
  circle 15 to 20.
- Merging overlapping disks only along a short skeleton edge (2026-10-27):
  passer 28 to 29, overlap and swallow up.
- A bar per arm at the disk edge (`hub_stop`), busway ends at the zip
  fork, a ferry spur style, side-by-side SL4 variants (see intentions).
- Busway ending east of 7's turn (`south_e`): the human picked south_c.
- Single-turn arms (no S): sw2 needed a 256-318 m disk.
- z-order per crossing (nearest bar): cycles. One order per hub instead.
- `draw.connector`'s 15 deg step ranking for ring S's: picked 17 m over
  50 m. Largest radius that fits instead.
- Ring center at the disk center; a room rule moving the center toward the
  disk; Q5 bars slid to their arms (all 861 log, 2026-10-23). Clamping
  F2's core within 0-50 m of the disk center (pod, 2026-10-26): ring
  issues 91 to 77 at most, hubs still grow as much.
- Hubs as big as their drawing (fit, 2026-10-25): merging by enclosing
  circle chain-reacts into one disk; capped, half the bbox is synthetic.
- Pod hubs (radical-line cuts between overlapping disks): merging a pea
  whose center falls on its neighbor's side chains into one disk (73 to
  2, r 3 km); growing a pea to push its radical line is an arms race
  (both grow, the line stays, r 19 km); 1 m waist arms hold no S or
  ribbon and share entries (203 of 238 ring issues).

Old sandbox (stop graph, maps_prev)
- LOOM (topo out of memory on big bus networks), vector snapping, loupe,
  warp, area radios, MapLibre lines, merge tiers. Stems on shared runs
  raised crossings (MBTA bus 140 to 176).
