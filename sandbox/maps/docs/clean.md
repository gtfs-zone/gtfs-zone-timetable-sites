# Clean: rules and methods

What "clean" means as geometry, and the methods that could guarantee it.
From chat, 2026-11-03. GOALS.md defines clean; this says how to prove it.

## Rules

Fat shapes (a centerline with a half-width) are disjoint iff
`dist(A, B) >= a + b` for centerlines A, B and half-widths a, b. So clean
needs no stroke intersection, only centerline distances.

1. Topology: every real crossing of two corridors is a node, so the graph
   is planar with the geographic embedding (cyclic edge order per node).
2. Fat corridors: n lines have half-width `h = (n * pitch + casing) / 2`.
3. Node disks: every connector, swap and transfer at v is drawn inside
   radius R_v. Two corridors of half-width h at angle alpha clear outside
   it if `R_v >= h / sin(alpha / 2)`.
4. Separation: non-adjacent corridors `>= h_i + h_j`; disk to a corridor
   not at it `>= R_v + h_j`; disk to disk `>= R_u + R_v`; a corridor at
   least `R_u + R_v` plus its room long.
5. Inside a disk two lines meet only if their ends interleave around the
   node: a known crossing.

Reach (Federer): if the union of the centerlines has reach r outside the
node disks, every stroke of half-width under r is clean (tube theorem).
A curve's reach is at most 1 / curvature; sharp turns and near misses are
what lower it. Every method below raises the reach to h without changing
the topology. The reach check is the independent test of any of them.

## Methods

1. Topological (rubber-band) routing, VLSI. Chosen to try first.
   Wires with width and spacing on one layer, their topology fixed (which
   side of each feature they pass), then pulled tight. Theorem (Leiserson
   and Maley 1985; Gao, Jerrum, Kaufmann, Mehlhorn, Rulling 1988): a
   topological routing is drawable with its widths iff every cut (segment
   between two features) is at least as long as the widths of the wires
   that must cross it. Linear inequalities on a triangulation; a failing
   cut names where to contract. The drawing: tight bands, concentric arcs
   around features with radii the widths stacked inside. Related: river
   routing (bundles, exact), thick non-crossing paths (Polishchuk and
   Mitchell 2007), SURF (Dai, Dayan, Staepelaere 1991).
2. Incremental Potential Contact, physics (Li et al. 2020; codimensional
   IPC 2021 for thick rods). A barrier energy unbounded as distance nears
   the thickness, plus continuous collision checks on every step: clean
   at the start stays clean. For us: the noded real geometry is clean at
   width near 0; grow widths to target (zooming out is more growth) with
   springs to the real positions; merge where the push gets too big.
   Library `ipctk`. Numerical, conservative guarantee.
3. Homotopic thickening and filters, digital topology (Couprie and
   Bertrand). Grow each corridor's pixels, adding only simple points (a
   change that cannot alter the topology). Clean to one pixel, then
   vectorize. The closest to image processing; resolution against cost.
4. Curve-shortening flow, differential geometry (Grayson 1987; network
   flow, Mantegazza and others). Embedded curves stay embedded and round
   out; an edge shrinking to nothing maps to a contraction, flow time to
   zoom. No target reach, shrinks loops: inspiration only.
5. Stream function, fluids. Level sets never cross: lines as consecutive
   level values, pitch guaranteed by bounding the gradient; a fork is a
   saddle; a true crossing needs a second layer (the known crossing).
   Speculative, no known transit map built this way.

Not a guarantee: image-based edge bundling (KDEEB, Hurter 2012) blurs a
density map and follows its gradient, free to change topology.

## Uniform width, 2026-11-08

The current method. The pin cuts, clearance, bands and merge sections
below are history: widths grew with merges, so zoomed out merges
cascaded (scale 4: one node of 73 members, 1.3 km moves).

- A cap alone guarantees nothing: zooming out shrinks room without
  limit. The guarantee is a repair that always ends: each merge lowers
  the node count, and one node is clean.
- Cap: a corridor carries at most K full lines, every other route runs
  in one thin line. Every corridor is at most
  `W = K * pitch + thin + casing` wide, so every test is against one
  constant `D = W` (rule 4: half widths summed).
- Merges never widen past W (excess drops to thin), so a merge makes
  no new failure by widening, only by moving nodes.
- One test. Two non-touching straight segments are nearest at an
  endpoint of one, so in a planar drawing:
  - non-adjacent corridors are `>= D` apart iff every node is `>= D`
    from every corridor not at it;
  - adjacent corridors at u clear past radius R iff the point at R on
    one is `>= D` from the other (rule 3 as a point-segment test).

  Pin cuts, collisions, pin hulls and `bands` are not needed.
- Full choice: global, per zoom. Routes ranked by mode, then trips; a
  route is full only if every corridor of its walk is still under K
  full, else thin along its whole length. After a merge, only demote.
- Continuity: a route is full along its whole walk or thin along it, so
  no line changes style partway; "every walk step has a connector"
  checks for gaps.
- Open lemma (gap 2): lines inside a node disk, ports on its circle in
  corridor order, meet only where ports interleave, for a connector
  shape and `R_v >= f(degree, W)`. Prove it, or check per node and grow
  R_v (then merge) on failure.

Clean-up, 2026-11-08: `bands` dropped, `cuts` is the point-segment
clearance at each pair's two half widths (constant once widths are
capped), merge retests it whole after each merge, `merge_map` draws
merge's straight corridors. Before (pin cuts, clearance, bands) against
after; outside overlaps plain / with transfers:

| zoom | bus | merges | largest | move median / max | nodes | outside before | outside after |
|---|---|---|---|---|---|---|---|
| 1 | yes | 19 to 30 | 5 to 4 | 37 / 99 to 30 / 99 m | 283 to 274 | 116 / 139 | 122 / 161 |
| 1 | no | 3 | 3 | 56 / 57 m | 31 | 1 / 0 | 1 / 0 |
| 2 | yes | 4 to 7 | 3 | 106 / 133 to 75 / 133 m | 194 to 191 | 147 / 177 | 148 / 180 |
| 2 | no | 1 to 2 | 2 to 3 | 71 / 71 to 113 / 113 m | 34 to 33 | 3 / 0 | 3 / 0 |
| 4 | yes | 3 to 4 | 4 | 432 / 691 to 173 / 691 m | 77 to 76 | 64 / 83 | 37 / 56 |
| 4 | no | 2 | 2 | 138 / 157 m | 27 | 6 / 6 | 6 / 6 |
| 8 | yes | 1 to 0 | 2 to 1 | 1328 m to none | 23 to 24 | 51 / 51 | 59 / 59 |
| 8 | no | 1 | 2 | 641 m | 15 | 0 / 0 | 0 / 0 |
| 16, 40 | both | 0 | 1 | none | unchanged | unchanged | unchanged |

- No zoom raises. cuts takes about 10 ms (was 4 s), merge under 0.4 s
  (was 12 s at zoom 1 with buses).
- No outside overlap is two lanes (zoom 1 and 8 with buses checked): all
  are a connector or transfer curve at a node (gap 2). The rises at zoom
  1, 2 and 8 are nodes the pin test merged by touching bars or stacked
  crossing lines, which the exact test leaves apart (zoom 8: the 1328 m
  merge is gone).

## LOOM (ad-freiburg), 2026-11-03

Run on the sandbox bbox, all four route types, from raw's patterns
(`sandbox/cache/loom/sandbox-bbox/`, docker image `loom:latest`): topo
5.7 s, loom 0.7 s (512 crossings), octi 3.4 s (cells about 168 m, 5
topo-violations). Neither `geo.svg` nor `octi.svg` is clean: transitmap
picks widths without the grid size, so 10 to 13 line bundles collide.
Worth taking: planarize first, line order as its own stage (order.py),
a layout whose spacing comes from the bundle width.

## Cut test, 2026-11-03

All four route types, default params, straight corridors between kept
nodes; widths scaled x1, x2, x4 as zooming out. Strict: lines crossing
segment uv need `N * pitch + casing <= |uv|`, necessary for any drawing at
these positions with this topology. Disk: plus a disk at u and v of half
the widest bundle there (also rule 4's disk to disk). 305 nodes, 464
corridors, 46360 cuts, max 9 lines on a corridor.

| | rule 1 | x1 strict | x1 disk | x2 strict | x2 disk | x4 strict | x4 disk |
|---|---|---|---|---|---|---|---|
| graph_corr (real) | 2 | 0 | 24 | 3 | 137 | 153 | 1044 |
| graph_layout (moved) | 21 | 0 | 13 | 2 | 69 | 223 | 1132 |

- At x1 every strict cut passes: the real topology at the real positions
  leaves room for a clean drawing; what fails is nodes closer than their
  disks (e.g. j417-j426, 43 m apart, disks 100 m).
- Zooming out, strict cuts fail where many lines pass between two close
  nodes (x2 worst: j193-j206, 328 m, 21 lines, short 136 m): there the
  map must contract or move, by the cut that fails.
- graph_layout makes rule 1 worse (2 to 21 crossings away from nodes)
  and x4 strict cuts worse (153 to 223): its soft solve trades clean.

## Cut test with pins, 2026-11-03

History: replaced by "Uniform width" (tag maps-archive-2026-11-08).

Features are pins, as in circuit board routing: per corridor at each of
its nodes, a bar through the node across the corridor, as wide as its
bundle. A cut is the shortest segment between two pins of different
nodes; corridors crossing it, other than those at its two nodes, need
`N * pitch + casing <= |cut|`. Two pins of different nodes touching is a
collision and fails. Pins of one node are not cut against each other
(rule 5 is the check inside a node). Run then by a script (since
replaced by the `cuts` stage), 928 pins, 428990 pin cuts. Failing node pairs (a pair has a cut per pin
pair), collisions in brackets:

| | x1 strict | x1 disk | x1 pins | x2 strict | x2 disk | x2 pins | x4 strict | x4 disk | x4 pins |
|---|---|---|---|---|---|---|---|---|---|
| graph_corr (real) | 0 | 24 | 2 (1) | 3 | 137 | 45 (17) | 153 | 1044 | 771 (71) |
| graph_layout (moved) | 0 | 13 | 0 (0) | 2 | 69 | 11 (1) | 223 | 1132 | 929 (38) |

- At x1 the real graph fails at two places, both pins really colliding:
  148-j426 (43 m apart, j426's 9-line bar to j417 is 100 m wide and
  reaches 148) and 74614-j438 (55 m apart, bars 45 m and 34 m face each
  other, j438-j419's 2 lines need 23 m and get 15 m). The disk test's
  x1 failures (24 pairs) are mostly disks overlapping where no pins meet.
- Zooming out, pins fail at fewer pairs than disks (x4 real 771 against
  1044) and more than strict, which ignores the nodes' own room.
- graph_layout clears x1 and fails less at x2, but more at x4 (929
  against 771), as with strict.

## Noding, 2026-11-03

Rule 1 in graph_corr was 2. One was not a crossing: graph_skel made a
stop snapped at a skeleton edge's end (North Station's BNT-0000) its own
node, at the same point as the junction there (j165, D/E). Such a snap
now puts its stops on the junction (7 of 1141 snaps; graph_skel cross 13
to 1). The other is SL1/SL3 crossing itself (j412-j431 x j419-j438):
graph_contract nodes first, before snap, which merges the new node into
j419 5 m away. graph_corr raises on any straight corridor crossing left.

| | rule 1 | x1 pins | x2 pins | x4 pins |
|---|---|---|---|---|
| graph_corr (real) | 0 (was 2) | 2 (1) | 45 (17) | 771 (70) |
| graph_layout (moved) | 18 (was 21) | 0 (0) | 11 (3) | 883 (37) (was 929) |

- The real graph's pin failures are unchanged: the two x1 failures
  (148-j426, 74614-j438) are close nodes, not crossings.

## Stage `cuts`, 2026-11-03

History: replaced by "Uniform width" (tag maps-archive-2026-11-08).

The pin test runs as stage `cuts` after graph_corr, on its graph only,
with one param `scale` (widths scale x style.width and style.casing).
Issues are one per failing node pair at its worst cut: `collision` if
pins touch, else `cut`. On the noded graph (930 pins, 430851 pin cuts) it
gives the "Noding" numbers: scale 1 2 (1), 2 45 (17), 4 771 (70), in
about 4 s at any scale (a numpy crossing test per corridor over all cuts).

## Stage `bands`, 2026-11-05

History: replaced by "Uniform width" (tag maps-archive-2026-11-08).

Method 1's drawing, bbox-wide: every corridor of merge's graph is one band
at bundle width, at cuts' widths, keeping its straight line's topology,
pulled tight (funnel through gates) around other nodes' pin hulls grown
by its clearance; bands wrapping one node stack as concentric arcs; a
shapely check (`verify`) tests band bodies against pins and each other. A
failing cut or clearance raises. Output `Bands(graph, cuts, paths, wraps)`.

| zoom | bands | bent | wraps | ms | bands without buses |
|---|---|---|---|---|---|
| 1 | 431 | 0 | 0 | 760 | 36 |
| 2 | 298 | 0 | 0 | 570 | 40 |
| 4 | 112 | 0 | 0 | 150 | 30 |
| 8 | 33 | 0 | 0 | 12 | 14 |
| 16 | 1 | 0 | 0 | 0 | 7 |
| 40 | 0 | 0 | 0 | 0 | 0 |

- No zoom raises; every run settles in 2 rounds (1 with no bands) and
  `verify` passes. No band bends: with merge's clearances passing, no
  straight line comes within its clearance of another node's pins, so
  bands has nothing to wrap. The clearance test is stricter than the
  theorem, so bands today only confirms straight lines are clean.
- History, NE corner only (2500 m square), cuts' scale 1, before the
  clearance test (2026-11-03): 4 of 80 bands bent, none stacked:
  j174-j189 (9 lines) around j188, 6535-j274 around j273, j294-j328
  around j307, j346-j359 around j352 and j354. Bands end flat at their
  pins, so pins past a band's end (j274 32 m past j273) do not push it;
  hulls are clipped to the band's strip.

## Stage `bands_map`, 2026-11-05

Now stage `merge_map` (panels `merge-map`, `merge-map-plain`), drawing
merge's straight corridors; the numbers below are bands_map's.

merge's graph in the agreed style (graph_style, Built free nodes) along
bands' paths, graph_corr's stops carried by fraction, panels `bands-map`
(transfers) and `bands-map-plain`. Overlap check on what Built draws:
lanes, connectors and transfer curves as pieces, strokes at pitch / 2 -
0.25 m; a part is at a node when both pieces are there (connector or
curve at it, or a lane of a corridor ending at it), inside if it meets
the rule-3 disk, else past it; anything else outside. Same check on
`map` for comparison. Counts inside / past disk / outside:

| zoom | bus | plain | with transfers | `map` |
|---|---|---|---|---|
| 1 | yes | 1368 / 68 / 116 | 1364 / 138 / 139 | 1306 / 220 / 199 |
| 1 | no | 73 / 1 / 1 | 65 / 4 / 0 | 89 / 4 / 27 |
| 2 | yes | 1024 / 41 / 147 | 1029 / 112 / 177 | 1083 / 132 / 324 |
| 2 | no | 80 / 1 / 3 | 65 / 8 / 0 | 69 / 7 / 4 |
| 4 | yes | 512 / 15 / 64 | 527 / 63 / 83 | 354 / 55 / 110 |
| 4 | no | 67 / 1 / 6 | 67 / 3 / 6 | 78 / 3 / 9 |

- No two lanes overlap outside a node at any zoom: corridor-level clean
  reaches the drawing. Every outside overlap is a connector or transfer
  curve reaching past its node into another node's strokes (gap 2: pins
  sit on the node point, so cuts and merge give a node's connectors no
  room; Built's cuts run 80 to 290 m out at zoom 1, rule 3's R_v 20 to
  100 m).
- Rule 3's R_v blows up at shallow angles (2582 m at j143 on `map`),
  and Built's reach on a `room` corridor nearly its length (3469 m at
  5861), so disks alone cannot classify: pieces do.
- Lanes of two corridors meet near their shared node (within 3 to 20 m),
  counted at the node: they run to the node point.

## Clearance, 2026-11-03

History: replaced by "Uniform width" (tag maps-archive-2026-11-08).

The pin cuts left out corridors at a cut's own two nodes, so a corridor
passing another node's pin near its own end failed no cut (j174-j189's
line 0.6 m from j188's pins). Rule 4 with pins for disks closes it: per
pin and corridor not at its node, the pin clipped to the corridor's strip
(it ends flat), and the shortest segment from it to the corridor's line
needs the corridor's half width plus pitch x the lines of the other
corridors crossing it (not at the pin's node). Issue kind `clearance`,
one per node-corridor pair. Counting corridors at a cut's own nodes
instead was tried as a probe: 46 new pairs at scale 1, flagging j273,
j352 and j354 but not j188 or j307, and bands drew all four cleanly, so it
overcounts where a bundle fans out of its pin.

| scale | failing node pairs (collisions) | failing node-corridor pairs | pin-corridor cuts |
|---|---|---|---|
| 1 | 2 (1), unchanged | 33 | 21633 |
| 2 | 45 (17), unchanged | 158 | 23363 |
| 4 | 771 (70), unchanged | 742 | 26682 |

- With every clearance passing, no band's straight line comes within its
  clearance of another node's pins, so bands has nothing to bend around
  except where a node's hull (the pins' convex hull, which bands uses)
  reaches nearer than its pins. Two bands overlapping away from any pin
  is not covered; bands' final check still tests both. A bend that would
  fit now fails too: the test is stricter than the theorem.
- All four scale-1 bends are new failures: j188-(j174-j189) 0.6 m of
  50 m, j273-(6535-j274) 17 of 22.5, j307-(j294-j328) 25 of 33.5,
  j352-(j346-j359) and j354-(j346-j359) 0 of 11.5 (pins touching the
  line).
- The stage takes about 4 s at any scale (+0.3 s).

## Stage `merge`, 2026-11-03

History: replaced by "Uniform width" (tag maps-archive-2026-11-08).

Contraction by failing cuts: stage `merge` after cuts merges the nodes of
the worst failure (most short), a cut or collision its two nodes, a
clearance the node and the corridor's nearer end, at the members'
line-weighted mean, and retests until nothing fails; `bands` reads its
graph. The retest is incremental (only changed pins' cuts, and changed
corridors' lines on the rest) and matched cuts' full test at every step at
scale 1.

- Scale 1: 22 merges, all by clearance (both node-pair failures went with
  them), 17 merged nodes (largest 74614+j410+j419+j431+j438, 5 nodes),
  moves median 40 m, max 132 m (1224+j560). 283 nodes, 431 corridors.
  `bands` draws: 50 piece nodes, 72 bands, none bent, none stacked.
  About 15 s (4 s of it the final full test).
- Scale 2 and 4 first raised on the first merge: the mean moved
  j188+j206 (303 m apart) so j166-j188+j206 crossed j174-j189. Not a
  straight-line accident: j188 was dragged across j174-j189 and j206
  across j189-j202, a change of which side lines pass. Topological routing
  moves a part only if no pin is dragged through a wire, so a merge now
  takes in what it drags: a crossed corridor's end nearer the merged
  position, and any node a member's corridor sweeps. Scale 1 ends at the
  same graph (panel `merged` unchanged), in 20 merges, 2 nodes joined by
  drags.

| scale | merges | joined by drags | merged nodes | largest | move median / max | nodes left | `bands` |
|---|---|---|---|---|---|---|---|
| 1 | 20 | 2 | 17 | 5 | 40 / 132 m | 283 of 305 | 72 bands, none bent |
| 2 | 54 | 13 | 37 | 13 | 59 / 272 m | 238 | 53 bands, none bent |
| 4 | 79 | 97 | 24 | 73 | 190 / 1306 m | 129 | 8 bands, none bent |

- Every scale ends with cuts and clearances passing and no straight
  crossing; merge takes about 12 to 17 s.
- Scale 4 is clean but not a map: one merged node of 73 members (148 to
  j274 and on), 1.3 km moves. Drags cascade: each merge moves the mean
  further, dragging more. Merged names are members joined by `+`, too long
  at that size.
