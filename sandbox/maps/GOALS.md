# Maps sandbox: goals

Changed only when the human says so, at a new phase.

## Goal
Any transit network (a filtered GTFS feed) to a CPH-style map that is
clean by construction.

- The worst case is the one that counts: the messiest bus network of the
  busiest system. A rule that only works on a tidy feed does not count.
- Clean: two lines' strokes meet only at a known crossing (a node where
  the map records them crossing) or side by side in a shared corridor.
  Never an accidental overlap.
- Clean at every zoom. Zoomed out there is less room; the map gives up
  accuracy (positions, bends, merged nodes, stop markers) before it gives
  up clean.
- Clean first, guaranteed, ideally proven. Accuracy is improved only
  after, and only by changes that stay clean.
- Simple: few rules and params; a fix is a general rule, never one place.
- The graph method (skeleton, graph, corridors, layout) is the approach.

## Full and thin lines
- A corridor carries at most K full lines; every other route runs in one
  thin line beside them. Which routes are full is chosen once per zoom
  (mode, then trips): a route is full along its whole length or thin along it.
- Every corridor is then at most one fixed width, so one clearance test
  guarantees clean, and merges never widen a corridor.
- No gaps: every line is continuous through every node it passes.

## Where we are
Phase 2 (from 2026-11-08): capped width with a thin line. Bands and pin
cuts dropped (tag maps-archive-2026-11-08). Now: one clearance test at the
capped width, then the thin stage, then lines inside nodes.
