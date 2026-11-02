# Graph stages

From the shapes' skeleton to a graph of stops and junctions, simplified,
laid out so the style rules hold, then drawn in the agreed style. Full
calculations: each module's docstring.

Chain: `graph_skel` (topology) -> `graph_contract` (merge what is too
close) -> `graph_corr` (fold pass-through nodes into corridors) ->
`graph_layout` (move kept nodes, draw with graph_style) -> `graph_levels`
(zoomed out, `levels.md`).

## Stages

- `graph_skel`: skeleton junctions and ends (`j<n>`) plus stop snaps as
  nodes, straight edges cut at the snaps, walks per pattern. Cross 2
  (2026-10-30).
- `graph_contract` (no panel): edges under `snap` and stop nodes under
  `walk` apart merged; then `cluster`: each stop node, busiest first,
  takes the nodes within cluster x its bundle width whose routes all
  touch its stops. Ruggles 10 nodes to 1, Nubian 12 to 1 (2026-10-31).
  Also `slot_order`: order.py's rule on the contracted walks.
- `graph_corr`: a node of two edges with the same routes is folded; a
  corridor runs straight between kept nodes, its stops as fractions;
  per-corridor slot order, `crossing` / `cycle` issues; deviation from
  the real path in tips and stats.
- `graph_layout`: scipy `least_squares` over kept node positions: hold x
  move, each corridor's shortfall from the cuts at its ends (a sharper
  turn needs more), near parallels apart; rounds while `room` drops.
  Residuals and an analytic sparse Jacobian in numpy (`system`). The
  solve is sensitive: rounding-level differences move nodes by metres
  and can change the round count. `laid_out` (the rounds) is reused by
  graph_levels. Panels `layout` (moves over real paths) and `style` (the
  map); its data `Layout` carries the params for graph_levels.
- graph_style.py (inside graph_layout): the corridors as a `scene.Scene`
  drawn by `Built(free=True)`: nodes of 3+ ends are free (per-line
  arc-line-arc connectors at real angles), lines z-ordered by trips,
  short corridors get their cuts shrunk (`room`), a line ending where no
  stop is ends flat (`open`). Transfers at kept stop nodes: the fewest
  ends whose bars cross every route; curves are arcs of at least
  `transfer_r` tangent to both bars. A line ending at a stop node ends at
  its marker there. `local` routes merge into one grey line, one lane per
  corridor, left out of transfers (graph_levels).

## Decisions (agreed with the human)

- One-way pairs stay two streets (merging costs accuracy) (2026-10-30).
- T, crossing, fork and 5+ end nodes draw by per-line connectors, not as
  hubs (2026-10-30).
- Layout: free angles (no 45 deg snap), least_squares, min length from
  the cuts (2026-10-30).
- Direction agnostic: a route's line is the union of its corridors and
  ends only where it has no other corridor at a node; never blame
  one-way streets (2026-10-30).
- Simplify the graph until robust before accuracy: fewer rules, params
  and stages over stop positions (2026-10-30).

## Open (from the old plan, not decided)

- Brush by lines on a path (j235, j166): measure each rule before and
  after, then the human picks.
- Big junctions (Nubian, Haymarket, South Station): options measured on
  2026-10-31 (global or route-scaled snap, room clusters, hold, raster
  regions); `cluster` took Ruggles and Nubian; the rest not picked.
- Lines ending past their last stop: map edge (26), room-shrunk
  corridors at big junctions (20), past the last stop to a junction (15)
  (2026-10-31, before `cluster`).
