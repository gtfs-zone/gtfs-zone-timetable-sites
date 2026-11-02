# Rules

- Scope: MBTA (`f-1f748c5476`, cached in `sandbox/cache/`), inside
  `raw.bbox`; bus only, or with `MAPS_RAIL=1` also tram, subway and
  commuter rail (`pipeline.ROUTE_TYPES`). Routes touching the bbox are
  processed whole, shapes cut at the skeleton raster's edge. One service
  date (`raw.date`, a weekday); patterns under `raw.share` of their
  direction's trips dropped. Zoom levels are separate panels (`levels`,
  `graph_levels`), not one zoomable map. Own colors, never `route_color`.
- Units: every distance and width is in m (ground m at the bbox center,
  Web Mercator scaled so 1 unit = 1 m there, y down). `view.m_per_px` is
  the target phone zoom; the page shows each m param as CSS px at it.
- Map-accurate: panels zoom by viewBox only. Strokes, radii and text are
  in m and scale with the map (no `vector-effect`, no `calc(--k)`). All
  panels share one view, so they pan and zoom together.
- Stages are pure (no I/O); only `server.py`, `check.py` and
  `pipeline.py` read feeds and files. A stage is a `Stage` in
  `pipeline.STAGES`; its inputs are root `feed` or earlier stages' data.
  It returns `Result(panels, stats, issues, data, frame, side, key)`.
- Params: the schema is in code (each stage's `PARAMS`), `params.json`
  (tracked) holds values only: `view` plus one key per stage. An edit in
  the page writes the file and reruns that stage and later ones. Read the
  file for the human's current values. An invalid stage value is stored
  and shows as that stage's error; an invalid `view` value is refused.
- Every param has `help` (one line) and `doc` with `# Meaning`,
  `# Calculation` (exactly what the code does) and `# Example` (real
  numbers). A stage's module docstring is its overview, same format.
  A change is not done until these match the code.
- Every panel has a map key (`Result.key[panel]`, `Key(swatch, label,
  text)` rows built from the drawing's own color constants with
  `line_swatch` / `dot_swatch`). A panel without one fails its stage.
- Failure: a raising stage shows its exception, traceback and params; later
  stages show stale. Soft problems are issues (`Issue(kind, text, target,
  box)`), listed under the stage, selecting and zooming to the object.
- Only cases the MBTA feed shows are handled; anything else raises.
- Style is the human's: the 2a-2c look (concentric bundles, casings, caps,
  markers, transfers with slot bars and corner arcs, secondary service)
  and the graph decisions (`stages/graph.md`). Ask before any change that
  alters them, even in a new scene or variant.
- Never print SVG, HTML or GTFS into context. Judging the look is the
  human's job, on desktop, no browser automation.
- Python makes the SVG; the page (`static/`, vanilla JS) only pans, zooms,
  hovers, selects and edits params.
- Code: ruff clean (`uv run ruff check sandbox/maps`, `ruff format`);
  loggers are `log`; comments say what the code does.
- Never stage or commit `/CURRENT_PLAN.md`. Commit sandbox work only when
  the human asks. Branch `exp/maps-sandbox` and its tags stay local:
  never push them.
- Human checks: never a checkbox in a plan. When a step needs the
  human's eyes, stop and say what to look at (stage, panel, ids); the
  human answers in chat.
