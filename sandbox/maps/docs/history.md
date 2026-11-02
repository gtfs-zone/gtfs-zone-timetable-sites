# History

Not read by default. What each phase did, in a line or two; decisions
still in force are in the stage docs.

## Archive

Zoom levels and everything up to the 2026-11-02 reset (stages `levels`
and `graph_levels`, `MAPS_RAIL`, the old plan, `backlog.md`,
`experiments.md`, `rules.md`, `terms.md`, every baseline then) are in the
local tag `maps-archive-2026-11-02`. The old plan's copy is also at
`sandbox/cache/plans/2026-11-02.md` (untracked).

Everything removed on 2026-10-31 is in the local tag
`maps-archive-2026-10-31` (`git show maps-archive-2026-10-31:<path>`):
the main-line stages and their docs (`docs/hubs/`, `docs/stages/nocut.md`,
`rings.md`, `corridors.md`), the old plans (`docs/plans/`: CURRENT_PLAN,
GRAPH_PLAN, ZOOM_PLAN, TODO), the zoom branch design
(`docs/branches/zoom.md`), the graph measuring scripts
(`docs/branches/graph_tools/`) and every old baseline. Read it only when a
task names something from there.

## Old sandbox (stop graph, deleted 2026-10-25)

`sandbox/maps_prev/`: nodes from stops, edges between consecutive stops,
fold, stems, lanes by a divergence comparator, CPH markers, 11 feeds
(Calgary as acceptance). Kept lessons: scale is everything (merge and
simplify in px at the level, never per feed); `share` drops rare paths
cleanly; lane ordering by the divergence comparator is correct and cheap
(ported to order.py); the basemap is the page weight; pairs.py, draw.py's
tracks / connectors and the Range server came from it.

## Main line: shapes first, hubs as disks (2026-10-17 to 2026-10-30)

- 0: harness: params schema in code, params.json values, per-stage cache,
  help docs, map keys, pmtiles basemap via go-pmtiles and MapLibre.
- 1: stop pairing (pairs.py). 2a-2c: CPH style on synthetic scenes.
- 3a: skeleton from a raster of shapes. 3b: route matching (Viterbi).
  4: ordering on skeleton edges.
- 5a-5e: junctions trimmed and connected (forced T), stops, concentric
  turns, slot swaps, neck bridges. 5f: junction disks (hubs), zip forks.
- 5g-5j: hubs by hand (melnea, South Station). 6a-6f: ring hub model
  (rules E, F, Q) on the MBTA map; nocut (no disk cut) its last form.
- Lesson: every big junction needed its own rule; the hub rules kept
  growing. Dropped for the graph line.

## Graph line (2026-10-30 on)

Built as a branch next to the main line, the only line since 2026-10-31.

- `graph`: stops and hops, no shapes: crosses itself (cross 157). Dropped
  for the skeleton as topology.
- `graph_skel`: the skeleton before hubs with stops on it (cross 2).
- `graph_preview`: snap contraction and a rough miter-joined map; then
  per-edge slot order by order.py's rule (crossings 374 to 35 vs one
  global rank). Now `graph_contract`, no panel.
- `graph_corr`: pass-through nodes folded into straight corridors (309 to
  153 nodes).
- `graph_style`: the corridors drawn by `Built(free=True)` in the agreed
  style, T / crossing / 5+ ends by per-line connectors. Now drawn only
  inside `graph_layout`.
- `graph_layout` (2026-10-30): scipy least_squares over kept nodes, the
  cuts computed inside the residual from the positions (fixed needs per
  round could not open hairpins); hold 0.05 took room 53 to 3. Then
  lines as the union of their corridors (a line ends only where it has
  no other corridor at a node), transfers at junctions as bars on the
  fewest ends crossing every route, then on a circle (minimal covers
  ranked, arcs of at least `transfer_r` tangent to both bars), clusters, the wide
  bbox (later ones in `experiments.md`).

## Zoom levels (2026-10-31 to 2026-11-02, parked)

Long-distance vs local services by stop spacing, full and thin lines per
level (region, metro), region laid out on its own graph past the bbox,
and a faster graph_layout solve (vectorized residuals, analytic
Jacobian; kept). Parked at the reset: per-place fixes (South Station)
were growing the system before the base map was clean. Tag
`maps-archive-2026-11-02`.

## Reset (2026-11-02)

GOALS.md written; one command (`pnpm run maps`), feed types as a param,
unique panel keys, a pipeline DAG, before panels from the accepted line.
