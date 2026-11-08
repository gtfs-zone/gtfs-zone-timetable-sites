# Maps sandbox

Code in `sandbox/maps/`, `src/` untouched. The feed is MBTA
(`f-1f748c5476`, cached in `sandbox/cache/`), its routes picked by type in
the page's `feed` group (all four by default), inside `raw.bbox`.

## Read first, every agent

1. `sandbox/maps/GOALS.md`: the goal and where we are. Never edit it
   unless the human says so.
2. This file.
3. `/CURRENT_PLAN.md`: the step in progress.
4. Only the docs the step touches (map at the end).

Context budget: stay under 20% of the window.
- Modules over ~5k tokens (sizes in `pipeline.md`): grep for the function
  and read only that range.
- Never print SVG, HTML, GTFS or baseline JSON. `check` prints summaries.
- Issues: `check --issues stage:kind --limit 10`, not the page.
- Archive tags (`history.md`) are read only when a step names them.

## Run

```bash
pnpm run maps                                   # the page, http://localhost:8000/
uv run --group sandbox python -m sandbox.maps.check --diff main
uv run --group sandbox python -m sandbox.maps.check --set feed.bus=false --diff main
uv run --group sandbox python -m sandbox.maps.check --until graph_corr --issues graph_corr:crossing
```

- `pnpm run maps` is the only command. The human runs it; a second start
  says one already runs and exits. It hot reloads everything:
  - a `.py` change reloads the changed modules and reruns only the stages
    whose code or inputs changed
  - a `server.py` change restarts the process
  - a `params.json` written by someone else is reread
  - a `static/` change reloads the page, keeping the view
  - a reload error shows in the page's message bar
- The top of the side panel says what runs: the branch, commit and
  uncommitted files, the feed's route types, the last reload, and the
  before commit.
- `check` runs every stage on `params.json` (plus `--set`, never
  written). Its first line is the same "what runs" line. Per stage it
  prints ms, issue counts by kind, stats and a 10-char hash per panel.
  - `--diff NAME` prints only what differs from `baselines/NAME.json`
    (same hash = byte-identical panel).
  - `--save NAME` writes a baseline; `main` is the accepted state.
  - `--json PATH` writes the outcomes as the page gets them.
  - The feed is pickled once per set of route types.

## Branches, before and after

- `exp/maps-sandbox` is the accepted line. Each change gets its own
  branch off it, `exp/maps-<topic>`, and is merged fast-forward once the
  human accepts it. Local only: never push.
- Before/after: while the working tree is not the accepted commit itself
  (another branch, or uncommitted files), the server checks the accepted
  commit out in a worktree (`sandbox/.before/`, sharing `sandbox/cache`),
  runs its own `check --json` with its own `params.json`, and shows
  `<key> before` next to each shown panel, in the same view.

## Panels

Every panel has one key, unique across stages, and docs and chat name a
panel only by it:

| Key | Stage | Shows |
|---|---|---|
| `scenes` | style | hand scenes in the agreed look |
| `shapes` | raw | kept patterns' shapes and stops |
| `pairs` | pairs | opposite-side stop pairs |
| `mask` | skeleton | raster of the shapes |
| `centerlines` | skeleton | thinned raster |
| `skeleton` | skeleton | skeleton graph, spurs, bridges |
| `matched` | match | each pattern's path on the skeleton |
| `match-error` | match | distance of shapes from their match |
| `graph` | graph_skel | junctions and stop nodes, straight edges |
| `corridors` | graph_corr | corridors between kept nodes |
| `cuts` | cuts | pins, failing cuts, clearances and collisions (cut test) |
| `merged` | merge | merged nodes and their moves, the passing graph |
| `bands` | bands | merge's corridors as tight bands around pins |
| `bands-map` | bands_map | merge's graph in the agreed style along the bands |
| `bands-map-plain` | bands_map | the same without transfers |
| `layout` | graph_layout | node moves over the real paths |
| `map` | graph_layout | the map |

The page's Pipeline section draws the stages from their inputs, with
each stage's panel keys; clicking a key shows or hides that panel.

## Experiment loop

1. Write the hypothesis, the goal it serves and the measure in
   `/CURRENT_PLAN.md`.
2. Branch off `exp/maps-sandbox`. `check --diff main` is empty before
   you start (else say what differs).
3. Param first (`--set`), code second. One change at a time.
4. `check --diff main`: the numbers that should move, and nothing else.
5. Commit on the branch. If it changes the look, stop: the human looks at
   the panels side by side with their before. Say which panel keys and
   ids to look at. No browser automation, no checkbox for it in the plan.
6. Kept: update the stage doc and module docstring, merge into
   `exp/maps-sandbox`, `check --save main`. Dropped: delete the branch,
   add one line to the stage doc's "Rejected".

Principles (from the human, see GOALS.md):
- Clean first; accuracy and stop markers give way to it.
- A fix is a general rule measured bbox-wide, never a one-off case.
- Fewer rules, params and stages.
- Find root causes.
- Ask before changing the agreed style.
- Anything the code does not handle raises.

## Rules

- Units: every distance and width is in m (ground m at the bbox center,
  Web Mercator scaled so 1 unit = 1 m there, y down). `view.m_per_px` is
  the target phone zoom; the page shows each m param as CSS px at it.
- Map-accurate: panels zoom by viewBox only. Strokes, radii and text are
  in m and scale with the map. All panels share one view.
- Stages are pure (no I/O); only `server.py`, `check.py` and
  `pipeline.py` read feeds and files. A stage is a `Stage` in
  `pipeline.STAGES`; its inputs are root `feed` or earlier stages' data.
  It returns `Result(panels, stats, issues, data, frame, side, key)`.
- Params: the schema is in code (each stage's `PARAMS`, plus the `view`
  and `feed` groups). `params.json` (tracked) holds values only. An edit
  in the page writes the file and reruns that stage and later ones. An
  invalid stage value shows as that stage's error; an invalid `view` or
  `feed` value is refused.
- Every param has `help` (one line) and `doc` with `# Meaning`,
  `# Calculation` (exactly what the code does) and `# Example` (real
  numbers). A stage's module docstring is its overview, same format.
  A change is not done until these match the code.
- Every panel has a map key (`Result.key[panel]`, rows built from the
  drawing's own colors with `line_swatch` / `dot_swatch`).
- Failure: a raising stage shows its exception, traceback and params;
  later stages show stale. Soft problems are issues (`Issue(kind, text,
  target, box)`), listed under the stage, zooming to the object.
- Own colors, never `route_color`.
- Python makes the SVG; the page (`static/`, vanilla JS) only pans,
  zooms, hovers, selects and edits params.
- Code: ruff clean; loggers are `log`; comments say what the code does.
- Never stage or commit `/CURRENT_PLAN.md`. Commit sandbox work on its
  branch; merge into the accepted line only when the human accepts.

## Terms

Data
- **pattern**: one route's trips with the same stop sequence, with their
  most used shape and direction_id.
- **direction A / B**: the busiest pattern of each of a route's two
  direction_ids. **stop pair**: an A stop and a B stop on opposite sides
  of the street (`pairs.py`). **anchor**: a stop id both directions use.

Graph
- **skeleton**: 1 px centerlines from thinning a raster of all pattern
  shapes; **skeleton graph**: its junctions, ends and edges after pruning
  spurs and neck bridges.
- **match**: a pattern's path through the skeleton graph; **piece**: a
  stretch of one edge; **walk**: a matched run as a node sequence.
- **graph** (graph.py): nodes (junctions `j<n>`, stop nodes named by their
  first stop id) and straight edges carrying routes. **contract**: merge
  nodes too close to draw apart; **cluster**: a big stop's nodes as one.
- **kept node**: a node where routes meet, part or end; the others are
  **folded** into corridors. **deviation**: a folded node's distance from
  its corridor's straight line.
- **layout**: kept nodes moved; **hold**: weight of a move against the
  rules; **room**: a corridor too short for the cuts at its ends.
- **order**: left-to-right routes on an edge facing a to b. **crossing**
  (order): two routes whose order flips at a node.

Drawing
- **line**: one drawn route, a colored stroke with a white **casing**.
  **pitch** = width + casing. **bundle**: n lines side by side.
- **corridor**: an edge between kept nodes, its routes in slots 0 (left
  facing a to b) to n - 1.
- **junction kinds**: **bend** (2 ends), **fork**, **T** (3), **crossing**
  (4). **free** node: 3+ ends, per-line connectors at real angles.
  **cut**: where a line's lane stops before a node for its turn.
- **open** end: a line ending flat where no stop is.
- **slot swap**: two lines changing sides, drawn as an X before a turn.
- **stop marker**: white circle with a darkened border. **end cap**: a
  line's rounded end past its last stop.
- **transfer**: at a stop node, white **bars** across the fewest ends that
  cross every route (a **cover**), joined by **curves** (arcs of at least
  `transfer_r`).
- **secondary service**: a line past its primary stop, marked by a white
  cap and colored dots in the markers past it.

## Doc map

| Doc | Read when |
|---|---|
| `pipeline.md` | touching more than one stage: stage table, module sizes, cost |
| `stages/graph.md` | any graph work: graph_skel to graph_layout, decisions |
| `stages/style.md` | the look: style scenes and the drawing rules graph_style reuses |
| `stages/raw.md`, `skeleton.md`, `match.md` | that stage |
| `clean.md` | clean as geometry: rules, guarantee methods, uniform width (current), LOOM findings, past stages (`cuts`, `bands`, `merge`) |
| `history.md` | rarely: past phases and their archive tags |

Docs say what is and why. Numbers live in baselines; quote a number only
with its date. Stage docs stay under ~80 lines; rewrite a section instead
of appending to it.
