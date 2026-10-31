# Maps sandbox

Goal: one small, robust set of rules that turns a GTFS bus feed into a
CPH-style line map (corridors of parallel lines, junctions drawn as
synthetic hubs, stops, transfers), readable on a phone. Today: MBTA bus in
one ~4 x 4 km bbox (Nubian Sq to Downtown). Branch `exp/maps-sandbox`,
code in `sandbox/maps/`, `src/` untouched.

## Read first, every agent

1. This file.
2. `/CURRENT_PLAN.md`: the task in progress and its checklist.
   On a branch task: `branches/<name>.md` and its plan instead (zoom:
   `/ZOOM_PLAN.md`, graph: `/GRAPH_PLAN.md`).
3. `rules.md` and `terms.md` (short).
4. Only the docs the task touches (map below). Not `history.md` or a hub
   log unless the task names it.

Context budget: stay under 20% of the window.
- Modules over ~5k tokens (sizes in `pipeline.md`): grep for the function
  (`grep -n "def name" sandbox/maps/x.py`) and read only that range.
- Never print SVG, HTML, GTFS or baseline JSON. `check` prints summaries.
- Issues: `check --issues stage:kind --limit 10`, not the page.

## Run

```bash
uv run --group sandbox python -m sandbox.maps.server [port]   # page on :8000
uv run --group sandbox python -m sandbox.maps.check --diff main
uv run --group sandbox python -m sandbox.maps.check --set skeleton.brush=30 --diff main
uv run --group sandbox python -m sandbox.maps.check --until match --issues match:far
uv run --group sandbox python -m sandbox.maps.server hub <node> <id> <title> <x> <y>
```

- `check` runs every stage on `params.json` (plus `--set`, never written),
  prints per stage ms, issue counts by kind, stats and a 10-char hash per
  panel. `--diff NAME` prints only what differs from `baselines/NAME.json`
  (same hash = byte-identical panel), `--save NAME` writes one. `main` is
  the accepted state. ~20 s for all stages (feed pickled in
  `sandbox/cache/`).
- The server hot reloads: a `.py` change reloads the changed modules and
  their importers and reruns only stages whose code or inputs changed; a
  `params.json` written by someone else is reread; a `static/` change
  reloads the page (view kept). A reload error shows in the page's message
  bar. A change to `server.py` needs a restart. While the server does not
  answer, a red banner covers the top of the page; it reloads (view kept)
  when the server is back.
- `hub` prints a `hub_scenes.py` scene literal for a skeleton hub (the
  ring hub by E1-E4, F1-F3).

## Experiment loop

Most work is trying a modification of the pipeline, toward fewer, more
general rules.

1. Write the hypothesis and the measure in `/CURRENT_PLAN.md`.
2. `check --diff main` is empty before you start (else say what differs).
3. Param first (`--set`), code second. One change at a time.
4. `check --diff main`: the numbers that should move, and nothing else.
5. If it changes the look: the human checks on desktop (server running,
   hot reload). Tell them the stage, panel and ids to select. No browser
   automation.
6. Log it in `experiments.md` (newest on top, 3-6 lines: change, diff,
   verdict). Kept: update the stage doc and module docstring, then
   `check --save main`. Dropped: revert, add one line to its "Rejected".

Principles (from the human, see memory): a fix is a general rule measured
bbox-wide, never a one-off case; fewer rules, params and stages beat stop
accuracy; find root causes; ask before changing the agreed style; only
cases MBTA bus shows are handled, anything else raises.

## Doc map

| Doc | Read when |
|---|---|
| `rules.md` | always: harness rules, units, params, keys, issues |
| `terms.md` | always: vocabulary |
| `pipeline.md` | touching more than one stage; module map and sizes |
| `stages/*.md` | working on that stage: decisions and why. `style`, `raw` (raw, pairs), `skeleton`, `match` (match, order), `corridors`, `rings` (hub_arms, hub_rings), `nocut` (nocut_paths, nocut_map: the map) |
| `hubs/intentions.md` | before any hub work (not up for redesign) |
| `hubs/rules.md` | hub rules E1-E4, F1-F3, Q1-Q10 |
| `hubs/hand.md` | the hand scenes melnea, south_c (core rails) |
| `hubs/761.md`, `1056.md`, `861.md`, `jfk.md` | that hub, by name (`jfk.md`: hubs 242, 1100, hand-drawn as strings) |
| `branches/graph.md` | the graph-first branch (stage `graph`) |
| `experiments.md` | before trying an idea: was it tried? |
| `backlog.md` | picking the next task |
| `history.md` | rarely: phases 0 to 6f, the old sandbox |

## Keeping docs small

- Docs say what is and why. Numbers live in baselines; quote a number only
  with its date and baseline.
- Rewrite a section instead of appending to it. Stage docs stay under
  ~80 lines, `experiments.md` under ~150 (move old entries to
  `history.md`).
- A stage module's docstring (`# Meaning`, `# Calculation`, `# Example`)
  is the page's help and must match the code; so must each param's `doc`.
  The server refuses to start when one is missing.
- `/CURRENT_PLAN.md` holds only the active task. When it is done, its
  outcome goes into the stage doc and `experiments.md`, and the plan is
  cleared for the next task agreed with the human.
