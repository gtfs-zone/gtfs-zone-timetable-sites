# Backlog

Open items by theme, not in a fixed order. Pick one with the human; it
becomes the task in `/CURRENT_PLAN.md`. Each theme says what is known and
what to measure first.

## Bigger bbox: robustness, time, memory

- Known (2026-10-31, `main`, 5.8 x 7.8 km, 59 routes): `check` 2:08 wall,
  peak RSS 1.78 GB (`/usr/bin/time -v`), graph_layout ~105 s of it.
- Measure first: peak memory per stage (tracemalloc or RSS around
  `Runner.run_one`), and how time and memory grow with bbox area (two or
  three sizes). Likely suspects: the feed pickle, skeleton's raster
  (bbox + 1000 m margin at `res`), match's all-pairs node distances,
  graph_layout's solve (dense parts of the Jacobian, rounds).
- Then: new cases a wider bbox shows (raise first, then a general rule).
- Server caches 4 outcomes per stage (`stages.KEEP`); at a large bbox
  that multiplies memory.

## Station labels

- Nothing is labeled on the graph map yet. Stops have names
  (`graph_style.name`), transfers a label.
- Needs: which stops get a label (stations, transfers, termini first),
  placement off the lines, collisions; text in m so it scales (rules.md).

## Transfers

- Transfers at kept stop nodes work (covers, bars, curves); open: radius
  spread (median ~63 m, max ~226 m), `transfer` issues where no bar spot
  fits (Nubian, Haymarket), stops dropped for transfers.
- Look with the human at graph_layout/style at the transfer ids in
  `check --issues graph_layout:transfer`.

## Zoom levels

- Idea (TODO, 2026-10): a "main" mode per level from network
  characteristics (stop spacing, route length, service-km); other routes
  thin, showing only transfers at the main level. The same relative
  attributes give the same relative result whatever the network size.
- A wider bbox is the natural test bed. The old zoom branch design
  (forked stages, primary / secondary tiers) is in the archive tag; it
  forked nocut, so only its tier measures carry over.
- Every corridor may need a max N lanes, which forces simplifications.

## Graph: open from the old plan

See `stages/graph.md` "Open": brush by lines on a path (j235, j166), big
junctions (Nubian, Haymarket, South Station), lines ending past their
last stop.

## Upstream

- order: decide each route pair once per shared stretch (summing votes
  per edge is inconsistent across edges).
- Secondary service on real data: a rule for primary stops.
