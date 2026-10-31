# Stage match

Each pattern's path on the skeleton graph, and stops snapped to it.
Params step, radius, detour, jump (+ drawing tol, width, gap, dot).

- `Net`: edge segment arrays, KD-tree on segment midpoints, all-pairs node
  distances (scipy dijkstra). Shapes clipped to the raster, resampled
  every `step` m.
- Viterbi: candidates = nearest point per edge within `radius`; cost =
  sum of distances + `detour` x |graph - shape distance| per step. A
  sample with no candidate is skipped (the next one steps from the last
  matched sample) until more than `jump` m of shape is unmatched; that,
  or a step with no path, ends a run. `connect` lays pieces along the
  shortest path, through a bridged gap too.
- Snaps: a stop goes to the nearest point of the edges its patterns'
  pieces use; a pair group moves to the mean s on one edge, else a `pair`
  issue. Stops outside the raster are not snapped.
- Route colors: golden-ratio hues over sorted route ids (`colors`), used
  by every later panel.
- Bridging (`jump`): runs used to break 28-92 m short of a node and
  restart past it where a shape cuts a junction's corner, leaving holes
  in the lanes. Skipped samples still count as `unmatched`.
- On the skeleton without disks (2026-10-31): far 124, unmatched 0.6 km.

## Slot order (order.py, run by graph_contract)

- From the old sandbox's `lanes.decide` / `lanes.order`: the ordered unit
  is the route, voting with all its patterns' walks.
- An out-and-back on one edge (a Viterbi U-turn into a stub) is dropped
  from the walk: it flipped the route's own sides.
- Votes are taken in the first route's walk direction and turned to the
  edge's a to b. Same-way walk pairs decide; opposite-way pairs count
  only when all same-way pairs vote 0. Vote 0 tie-break: on the first
  shared stretch, facing from the end node with the smaller id, the
  smaller route id is left.
- Summing votes per edge is not consistent across edges when walk pairs
  differ; deciding each route pair once per shared stretch would be.
