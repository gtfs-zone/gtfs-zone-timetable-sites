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

## Later, not now
- Full and thin lines: full lines drawn separately on top of the thin
  ones, connected at chosen points later. Only to make zoomed-out maps
  more useful.

## Where we are
Phase 1 (from 2026-11-02): reset done; zoom levels parked in tag
maps-archive-2026-11-02. Now: measure clean with an independent check,
then design the guarantee.
