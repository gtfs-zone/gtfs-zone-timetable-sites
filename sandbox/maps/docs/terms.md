# Terms

Data
- **pattern**: one route's trips with the same stop sequence (after the
  500 km/h stop filter), with their most used shape and direction_id.
- **direction A / B**: the busiest pattern of each of a route's two
  direction_ids; B is laid reversed along A's line for pairing.
- **stop pair**: an A stop and a B stop on opposite sides of the street
  (`pairs.py`); a stop is in at most one pair (or shared within `twin`).
  **anchor**: a stop id both directions use. **reject**: an unmatched A
  stop's nearest B stop with a reason (`across`, `gap`, `pair`, `order`,
  `conflict`).

Graph
- **skeleton**: 1 px centerlines from thinning a raster of all pattern
  shapes drawn with brush `brush` m at `res` m/px. **skeleton graph**:
  nodes (junctions, ends) and edges (pixel chains as polylines in m), after
  pruning spurs under `spur` and removing neck **bridges**.
- **hub**: one or more skeleton junctions drawn as one **disk**. The
  skeleton's disk: at the junctions' mean, radius r = style.corner +
  (routes near it) x pitch; overlapping disks merge. hub_arms then centers
  it on the hub's core center, grown to hold the stop circle plus
  ring_run and the skeleton's disk. Inside a disk, shapes and stop
  positions are ignored.
- **arm**: an edge leaving a hub, a straight **spoke** from its center to
  where the edge leaves the disk. **zip**: arms beyond 4 joined in pairs
  of nearest heading into a trunk with a fork at r; a zip **branch** is
  one arm of it.
- **match**: a pattern's path through the skeleton graph (Viterbi over
  samples every `step` m); **piece**: a stretch of one edge, s0 to s1 m
  from node a; **walk**: a matched run as steps (edge, a to b or b to a).
- **snap**: a stop's position on the graph (edge, s); paired stops share one.
- **order**: left-to-right sequence of routes on an edge facing a to b.
  **crossing** (order): two routes on the same two edges in a row whose
  order flips at the node.

Drawing
- **line**: one drawn route, a colored stroke with a white **casing**.
  **pitch** = width + casing: neighbors share one casing of white.
  **bundle**: n lines side by side, n x width + (n - 1) x casing wide.
- **corridor**: a skeleton edge with routes, its routes in slots 0 (left
  facing a to b) to n - 1 around its track (simplified, filleted line).
- **junction kinds** (corridors, scenes): **bend** (2 ends), **fork** (two
  ends under `fork` deg apart), **T** (3), **crossing** (4). **through
  pair**: the two ends with most trips between them, within `straight` of
  the straightest pair.
- **slot swap**: two lines changing sides between two ends of a node,
  drawn as an X (`swap` deg, `swap_r`) on the trunk before a concentric
  turn.
- **stop marker**: white circle with a border in the line's color darkened
  by `darken`. **end cap**: a line's rounded end width / 2 past its last
  stop.
- **transfer** (2b): two crossing corridors' stop **slots** (white bars
  across their stopping lines) joined by a **corner arc** in the emptiest
  quadrant, in a gradient between the near lines' colors. **dominant**
  corridor = more trips, drawn on top.
- **secondary service**: a line past its primary stop, marked by a white
  cap across its end and colored dots in the markers past it.

Ring hubs (`hubs/rules.md`)
- **core frame**: a hub's axis (F1, on a 45 deg grid) and center (F2).
- **entry**: one of 8 radials, axis + 45 k, where lines cross the **stop
  circle** of radius R around the core center.
- **bar**: a stop as a chord of the circle across its stopping lines on
  one entry; bars are joined by **transfer arcs** of the circle.
- **zones**: outside (corridors, untouched), **outer** (disk edge to
  circle: arms bend and merge onto entries), **inner** (inside the circle:
  connections across).
- **block**: an arm's own lines moved together onto an entry
  (arc-line-arc). **ribbon**: a 45 deg diagonal crossing when a block
  cannot move sideways cleanly. **repeat**: a line a zipped partner already
  brings onto the entry.
- **E/F/Q rules**: extraction (E1-E4), frame (F1-F3) and ring layout
  (Q1-Q10). **R rules** (R1-R12): the older core-rail model, kept only for
  the hand scenes (`hubs/hand.md`).
