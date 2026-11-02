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
- **match**: a pattern's path through the skeleton graph (Viterbi over
  samples every `step` m); **piece**: a stretch of one edge, s0 to s1 m
  from node a; **walk**: a matched run as steps (edge, a to b or b to a),
  in the graph stages a node sequence.
- **graph** (graph.py): nodes (junctions `j<n>`, stop nodes named by their
  first stop id) and straight edges carrying routes. **contract**: merge
  nodes too close to draw apart; **cluster**: a big stop's nodes as one.
- **kept node**: a node where routes meet, part or end; the others are
  **folded** into corridors (graph_corr). **deviation**: a folded node's
  distance from its corridor's straight line.
- **layout**: kept nodes moved (graph_layout); **hold**: weight of a
  node's move against the rules; **room**: a corridor too short for the
  cuts at its ends.
- **snap**: a stop's position on the graph (edge, s); paired stops share one.
- **order**: left-to-right sequence of routes on an edge facing a to b.
  **crossing** (order): two routes on the same two edges in a row whose
  order flips at the node.

Drawing
- **line**: one drawn route, a colored stroke with a white **casing**.
  **pitch** = width + casing: neighbors share one casing of white.
  **bundle**: n lines side by side, n x width + (n - 1) x casing wide.
- **corridor**: a graph_corr edge between kept nodes, its routes in slots
  0 (left facing a to b) to n - 1 around its track.
- **junction kinds** (scenes): **bend** (2 ends), **fork** (two ends under
  `fork` deg apart), **T** (3), **crossing** (4). **through pair**: the two
  ends with most trips between them, within `straight` of the straightest
  pair. **free** node (graph_style): 3+ ends, per-line connectors at real
  angles. **cut**: where a line's lane stops before a node for its turn.
- **open** end: a line ending flat where no stop is.
- **slot swap**: two lines changing sides between two ends of a node,
  drawn as an X (`swap` deg, `swap_r`) on the trunk before a concentric
  turn.
- **stop marker**: white circle with a border in the line's color darkened
  by `darken`. **end cap**: a line's rounded end width / 2 past its last
  stop.
- **transfer** (2b): two crossing corridors' stop **slots** (white bars
  across their stopping lines) joined by a **corner arc** in the emptiest
  quadrant, in a gradient between the near lines' colors. **dominant**
  corridor = more trips, drawn on top. At a graph stop node: **bars** on
  the fewest ends that cross every route (a **cover**), joined by
  **curves** (arcs of at least `transfer_r`).
- **secondary service**: a line past its primary stop, marked by a white
  cap across its end and colored dots in the markers past it.

Levels
- **level**: one zoom panel, **region**, **metro** or **city** (today's
  bbox map); **scale**: how much bigger every m param draws per step out
  from city.
- **long-distance** / **local**: a route's class by its stop spacing
  against the feed's median (`graph_levels.long`), never by route_type.
  **full** / **thin** per level: full at region from `long`, at metro
  from `metro` x the median; a level's **k** is its own band's median
  spacing / the median.
- **thin line**: a local line zoomed out, `thin` wide; on the feed all
  local routes merge into one grey **LOCAL** line. **thin_gap**: a thin
  line's extra gap to its neighbors (hand scene). **transfer link**: at
  metro, a straight gradient line from a thin marker to the nearest
  long-distance marker or slot end (hand scene).
