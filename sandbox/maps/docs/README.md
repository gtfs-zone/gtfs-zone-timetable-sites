# Maps sandbox

Goal: one small, robust set of rules that turns a GTFS feed into a
CPH-style line map (corridors of parallel lines, stops, transfers),
readable on a phone, at several zoom levels. The way there: the network
as a graph of stops and junctions, simplified, laid out so the style
rules hold, then drawn (`stages/graph.md`); zoomed out, long-distance
services lead and local ones thin out (`stages/levels.md`). Today: MBTA
in a 5.8 x 7.8 km bbox around Downtown and Nubian Sq, bus only by
default, `MAPS_RAIL=1` adds tram, subway and commuter rail. Branch `exp/maps-sandbox` (local only), code in
`sandbox/maps/`, `src/` untouched.

## Read first, every agent

1. This file.
2. `/CURRENT_PLAN.md`: the task in progress and its checklist.
3. `rules.md` and `terms.md` (short).
4. Only the docs the task touches (map below).

Context budget: stay under 20% of the window.
- Modules over ~5k tokens (sizes in `pipeline.md`): grep for the function
  (`grep -n "def name" sandbox/maps/x.py`) and read only that range.
- Never print SVG, HTML, GTFS or baseline JSON. `check` prints summaries.
- Issues: `check --issues stage:kind --limit 10`, not the page.
- The archive tag (`history.md`) is not read unless the task names it.

## Run

```bash
uv run --group sandbox python -m sandbox.maps.server [port]   # page on :8000
uv run --group sandbox python -m sandbox.maps.check --diff main
MAPS_RAIL=1 uv run --group sandbox python -m sandbox.maps.check   # rail + bus
uv run --group sandbox python -m sandbox.maps.check --set graph_contract.snap=40 --diff main
uv run --group sandbox python -m sandbox.maps.check --until graph_corr --issues graph_corr:crossing
```

- The human usually has the server running (check `pgrep -af
  sandbox.maps.server`); never start a second one.
- `check` runs every stage on `params.json` (plus `--set`, never written),
  prints per stage ms, issue counts by kind, stats and a 10-char hash per
  panel. `--diff NAME` prints only what differs from `baselines/NAME.json`
  (same hash = byte-identical panel), `--save NAME` writes one. `main` is
  the accepted state. ~20 s for all stages (2026-11-02), most of it
  skeleton and match; `--until` stops earlier (feed pickled in
  `sandbox/cache/`, one pickle per `MAPS_RAIL` setting). A baseline is
  only comparable to a run with the same `MAPS_RAIL`.
- `MAPS_RAIL` is read when the server or check starts; the human starts
  the server with it when working on rail.
- The server hot reloads: a `.py` change reloads the changed modules and
  their importers and reruns only stages whose code or inputs changed; a
  `params.json` written by someone else is reread; a `static/` change
  reloads the page (view kept). A reload error shows in the page's message
  bar. A change to `server.py` needs a restart.

## Experiment loop

Most work is trying a modification of the pipeline, toward fewer, more
general rules.

1. Write the hypothesis and the measure in `/CURRENT_PLAN.md`.
2. `check --diff main` is empty before you start (else say what differs).
3. Param first (`--set`), code second. One change at a time.
4. `check --diff main`: the numbers that should move, and nothing else.
5. If it changes the look: stop. The human checks on desktop (server
   running, hot reload); tell them the stage, panel and ids to select.
   No browser automation, and no checkbox for it in the plan: the human
   answers in chat.
6. Log it in `experiments.md` (newest on top, 3-6 lines: change, diff,
   verdict). Kept: update the stage doc and module docstring, then
   `check --save main`. Dropped: revert, add one line to its "Rejected".

Principles (from the human): a fix is a general rule measured bbox-wide,
never a one-off case; fewer rules, params and stages beat stop accuracy;
find root causes; ask before changing the agreed style; only cases the
MBTA feed shows are handled, anything else raises.

## Doc map

| Doc | Read when |
|---|---|
| `rules.md` | always: harness rules, units, params, keys, issues |
| `terms.md` | always: vocabulary |
| `pipeline.md` | touching more than one stage; stage table, module sizes, cost |
| `stages/graph.md` | any graph work: graph_skel to graph_layout, decisions, open items |
| `stages/levels.md` | zoom levels: the agreed look, levels and graph_levels, open items |
| `stages/style.md` | the look: style scenes and the drawing rules graph_style reuses |
| `stages/raw.md`, `skeleton.md`, `match.md` | that stage (`raw.md` also pairs, `match.md` also the slot order rule) |
| `backlog.md` | picking the next task: themes (bbox, labels, transfers, zoom) |
| `experiments.md` | before trying an idea: was it tried? |
| `history.md` | rarely: past phases, and where the archive is |

## Keeping docs small

- Docs say what is and why. Numbers live in baselines; quote a number only
  with its date and baseline.
- Rewrite a section instead of appending to it. Stage docs stay under
  ~80 lines, `experiments.md` under ~150 (move old entries to
  `history.md` as one-liners).
- A stage module's docstring (`# Meaning`, `# Calculation`, `# Example`)
  is the page's help and must match the code; so must each param's `doc`.
  The server refuses to start when one is missing.
- A new theme of work gets a stage doc or a backlog section, not a new
  top-level folder.
- `/CURRENT_PLAN.md` holds only the active task. When it is done, its
  outcome goes into the stage doc and `experiments.md`, and the plan is
  cleared for the next task agreed with the human.
