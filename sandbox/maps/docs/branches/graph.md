# Branch graph

Goal: test building the map the other way round. The main line starts from
shapes and cleans up; this branch starts from a graph of stops and hops (no
shapes), lays it out so the style rules hold, then pulls it toward the real
shapes only where the rules still hold.

- Nodes: stops, pair groups from stage pairs merged into one node.
- Edges: consecutive stops of each pattern, shared by every route making
  the hop.
- First layout: real positions, straight edges, nothing moved; the style
  rules are measured as issues (`short`, `angle`, `cross`, `parallel`).

Stages:
- `graph` (graph.py): stop nodes and hop edges, no shapes. Hops skip
  stops and junctions, so it crosses itself (cross 157, 2026-10-30).
- `graph_skel` (graph_skel.py): the topology from the skeleton before
  hubs (no disks, merges, zips, spokes, refit), matched and snapped with
  match's code (params from `Matched.params`); junction and stop nodes,
  straight edges. The basis for later boxes (cross 2, 2026-10-30).
- `graph_preview` (graph_preview.py): a rough map from graph_skel, edges
  under `snap` and stop nodes under `walk` apart contracted, routes in
  slots along straight edges, miter joins. Throwaway, to judge the
  direction; not the agreed style. Slots per edge by order.py's rule on
  its walks (crossings 35 vs 374 for one global rank, 2026-10-30).
  Stations: each stop node, busiest first, takes the nodes within
  `station` x its bundle width (routes x pitch) and the far ends of
  edges from them shorter than that, keeping only nodes whose routes all
  touch the station's stops; one node at the mean of its stops. Ruggles
  10 kept nodes to 1, Nubian 12 to 1; graph_layout room 144 to 7
  (2026-10-31).
- `graph_corr` (graph_corr.py): graph_preview's graph with each node of
  two edges carrying the same routes folded into a corridor, drawn
  straight between kept nodes, stops as fractions along it; the real path
  faint underneath. 309 to 153 nodes, 221 corridors; crossings 35, cycles
  1; deviation from the real path up to 410 m, 27 corridors over 30 m
  (2026-10-30).
- `graph_style` (graph_style.py): graph_corr's corridors as a
  `scene.Scene` drawn by `built.Built(free=True)` in the agreed style:
  nodes of 3+ ends are free (per-line arc-line-arc connectors at real
  angles, each end's lanes cut together for its sharpest turn plus an S
  on the branch end), lines z-ordered by trips. A corridor too short for
  its cuts gets them shrunk (`room`), a line ending where no stop is ends
  flat (`open`). Room 57, cubic connectors 154, open 57 (2026-10-30).
  A kept stop node marks the fewest ends whose bars cross every route
  there: one end a stop, more a transfer; the cover with no line on two
  bars, then the smallest circle: each curve an arc about where the near
  lanes cross, radius at least `transfer_r`, tangent to both bars, which
  sit where all their lanes run; stops up to the farthest bar dropped.
  13 transfers, radius median 37 m, `transfer` 4 (2026-10-31).
  A line ending at a kept stop node ends at its marker on that end: the
  bar, else the stop where it slid; corridors shrunk by room are left as
  they are. Wide bbox: open 65 to 61 (South Station SL lines), slide 55
  to 54 (2026-10-31).
  A stop node where no cover's bars fit (an end's lanes share no point)
  gets a stop on its busiest end and a `transfer` issue instead of
  raising (Haymarket j145, 2026-10-31).
- `graph_layout` (graph_layout.py): graph_corr's kept nodes moved by
  scipy `least_squares` so each corridor is long enough for the cuts at
  its ends, computed from the current positions (a sharper turn needs
  more), against `hold` x each node's move; near parallels pushed apart;
  rounds while `room` drops. Panels: the moved corridors over the real
  paths, and graph_style's drawing of them. Room 57 to 3, move median
  9.6 m, max 366 m, cubic connectors 67 (2026-10-30).

Decided: one-way pairs stay two streets (merging costs accuracy). The
branch continues after the preview (2026-10-30). T, crossing, fork
and 5+ end nodes draw by per-line connectors, not as hubs (2026-10-30).
Layout: free angles (no 45 deg snap), least_squares, min length from the
cuts (2026-10-30). Direction agnostic: a route's line is the union of
its corridors and ends only where it has no other corridor at a node;
the graph is simplified until robust before accuracy (2026-10-30).

## Rules

- Plan: `/GRAPH_PLAN.md`. Do the next unticked box only, then stop and
  report: what changed, `check` output, which stage / panel / ids to look
  at. The human verifies on desktop.
- Main line untouched: `check --diff q6_facing` shows only branch stages.
- Branch stages carry `branch="graph"` and are named `graph*`.
- Log in `experiments.md` with a `graph:` prefix.

## Commands

```bash
uv run --group sandbox python -m sandbox.maps.check --diff q6_facing
uv run --group sandbox python -m sandbox.maps.check --until graph --issues graph:cross --limit 10
```
