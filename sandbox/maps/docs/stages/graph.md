# Graph stages

From the shapes' skeleton to a graph of stops and junctions, simplified,
laid out so the style rules hold, then drawn in the agreed style. Full
calculations: each module's docstring.

Chain: `graph_skel` (topology) -> `graph_contract` (node crossings,
merge what is too close) -> `graph_corr` (fold pass-through nodes into corridors) ->
`graph_layout` (move kept nodes, draw with graph_style).

## Stages

- `graph_skel`: skeleton junctions and ends (`j<n>`) plus stop snaps as
  nodes, straight edges cut at the snaps, walks per pattern. A snap at an
  edge end puts its stops on that junction (7 of 1141 snaps, among them
  North Station's rail stop on a D/E junction); cross 13 to 1
  (2026-11-03).
- `graph_contract` (no panel): first noded, a node wherever two edges
  meet away from a shared node (rule 1 of `clean.md`); then edges under
  `snap` and stop nodes under `walk` apart merged; then `cluster`: each
  stop node, busiest first, takes the nodes within cluster x its bundle
  width whose routes all touch its stops. Ruggles 10 nodes to 1, Nubian 12 to 1 (2026-10-31).
  Every merge takes in what its move would drag across (graph.grow,
  shared with `merge`), so noding holds after contraction at any zoom.
  Also `slot_order`: order.py's rule on the contracted walks.
- `graph_corr`: a node of two edges with the same routes is folded; a
  corridor runs straight between kept nodes, its stops as fractions;
  per-corridor slot order, `crossing` / `cycle` issues; deviation from
  the real path in tips and stats. Straight corridors crossing raise
  (none since noding, 2026-11-03).
- `graph_layout`: scipy `least_squares` over kept node positions: hold x
  move, each corridor's shortfall from the cuts at its ends (a sharper
  turn needs more), near parallels apart; rounds while `room` drops.
  Residuals and an analytic sparse Jacobian in numpy (`system`). The
  solve is sensitive: rounding-level differences move nodes by metres
  and can change the round count. Panels `layout` (moves over real
  paths) and `map`.
- graph_style.py (inside graph_layout): the corridors as a `scene.Scene`
  drawn by `Built(free=True)`: nodes of 3+ ends are free (per-line
  arc-line-arc connectors at real angles), lines z-ordered by trips,
  short corridors get their cuts shrunk (`room`), a line ending where no
  stop is ends flat (`open`). Transfers at kept stop nodes: the fewest
  ends whose bars cross every route; curves are arcs of at least
  `transfer_r` tangent to both bars. On a corridor with a transfer at
  both ends each bar keeps to the half nearer its node (they passed each
  other at zoom 4 and 8 and raised, 2026-11-05). A line ending at a stop
  node ends at its marker there. Also drawn by `merge_map` on merge's
  graph with straight corridors (with and without transfers).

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

## Rejected

- graph_contract `clusters` keeping out a non-stop node with 2+ edges
  leaving the cluster (2026-11-02): fixed South Station at region, but
  room issues rose (33 to 150, rail + bus). A fix for one place.
