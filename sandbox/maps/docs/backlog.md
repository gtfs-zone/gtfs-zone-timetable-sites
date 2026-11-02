# Backlog

Open items by theme, not in a fixed order. Pick one with the human; it
becomes the task in `/CURRENT_PLAN.md`. Each theme says what is known and
what to measure first.

## Bigger bbox: robustness, time, memory

- Known (2026-11-02, `MAPS_RAIL=1`, base bbox 2.7 x 5.6 km scaled to 1x
  / 4x / 16x area): wall 21 / 39 / 89 s, peak RSS 1.6 / 2.1 / 3.9 GB;
  skeleton 3.0 / 10.5 / 32.1 s, match 3.3 / 7.1 / 17.8 s, graph_layout
  3.7 / 9.3 / 21.7 s (was 25.7 / 427 s / not run before the analytic
  Jacobian). 64x was killed by earlyoom in skeleton (about 4 GB free).
- graph_layout throws a few nodes far at larger bboxes: move max 480 m /
  5.1 km / 33 km (the old solve: 4.5 km at 4x too). Look at which nodes
  and why before a wider bbox is used.
- Measure next: peak memory per stage (tracemalloc or RSS around
  `Runner.run_one`). Likely suspects: the feed pickle, skeleton's raster
  (bbox + 1000 m margin at `res`), match's all-pairs node distances.
- Then: new cases a wider bbox shows (raise first, then a general rule).
- Server caches 4 outcomes per stage (`stages.KEEP`); at a large bbox
  that multiplies memory.

## Stop labels

- Nothing is labeled on the graph map yet. Stops have names
  (`graph_style.name`), transfers a label.
- Needs: which stops get a label (clusters, transfers, termini first),
  placement off the lines, collisions; text in m so it scales (rules.md).

## Transfers

- Transfers at kept stop nodes work (covers, bars, curves); open: radius
  spread (median ~63 m, max ~226 m), `transfer` issues where no bar spot
  fits (Nubian, Haymarket), stops dropped for transfers.
- Look with the human at graph_layout/style at the transfer ids in
  `check --issues graph_layout:transfer`.

## Zoom levels

- In progress: `/CURRENT_PLAN.md`, the agreed look and open items in
  `stages/levels.md`.
- Every corridor may need a max N lanes, which forces simplifications;
  a wider bbox is the natural test bed. The old zoom branch design
  (forked stages, primary / secondary tiers) is in the archive tag; only
  its tier measures carry over.

## Graph: open from the old plan

See `stages/graph.md` "Open": brush by lines on a path (j235, j166), big
junctions (Nubian, Haymarket, South Station), lines ending past their
last stop.

## Feed data

- South Station (MBTA, `MAPS_RAIL=1`, 2026-11-02): the Fall River/New
  Bedford and Kingston shapes start 80 and 120 m outside the terminal on
  a parallel track; the stop snaps to the nearest used edge (the Franklin
  track), so both lines end open short of it (`open` j307-j328,
  j328-j408). Likely a feed fix (ask MBTA to extend the shapes); a map
  side rule would extend a run along the skeleton to its end stop's snap.

## Upstream

- order: decide each route pair once per shared stretch (summing votes
  per edge is inconsistent across edges).
- Secondary service on real data: a rule for primary stops.
