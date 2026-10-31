# Backlog

Open items, roughly in pipeline order. Pick with the human; move the
picked one into `/CURRENT_PLAN.md`.

## Toward a complete map

- Stops outside hubs on `nocut_map`: markers per serving line, termini caps
  at each route's last stop (shape past it dropped), stops sliding out of
  bend / fork trims (`geom.slide_out`), lines leaving the raster flat. The
  removed stops stage did this on the junctions drawing (`served_runs`
  cut match runs at each pattern's first / last stop snap).
- Transfers outside hubs (2b) on real data: a rule for candidates.
- Hub stops: stops inside a disk (`Matched.hub_stops`), and a rule for
  turning routes and T transfers in the ring.
- Secondary service: a rule for primary stops.

## Hubs (nocut issues)

- Bee-lining: arms arriving to the side of their entry's lanes at the
  disk edge, crossed by an S outside the ring (`hubs/rules.md`).
- Ring center (F2): no agreed rule; disk center and room rules failed.
- Q8: 45 deg entry pairs raise `ring`; Q8a (Q1 joint choice) halved them
  (34 -> 17). Left: out-and-back (hub ends?), merged hubs, bundled arms.
- Q9b cubic joins: 43, the largest nocut ring kind after Q8a.
- nocut_paths `ring` issues: capped inner arcs, ribbons that do not
  fit, cubic joins (`check --issues nocut_paths:ring`).
- Same-zip links (since the zip-loop rule was dropped, 27 "on one entry"
  issues). Ideas: a pattern whose first or last stop is in the disk ends
  there (terminus loops); a walk that touches a sibling branch and returns
  within the disk counts as its trunk (1017, 838); or draw a same-zip link
  as a U-turn loop on the zip's entry instead of raising.
- Arm slot order rule ("R0": sort an arm's lines by where they leave the
  core), so turns nest without crossings.
- 838 match tangle: the SL walk wanders cycles 1229-953-1230 and the
  hub / fork triangle (912, 1229, 1231); skeleton or match.

## Upstream

- match: drop samples inside disks (far / unmatched inflated by them).
- order: decide each route pair once per shared stretch (summing votes
  per edge is inconsistent across edges); the 39 / 9 tie on 1241.
- skeleton: `refit` moves ~2 zip forks since hubs; drop it and
  `straight` if that stays about 0.
- skeleton: split crossings (an oblique crossing thinned into two
  junctions joined by a bridge) may be gone inside disks; check.

## Human checks pending (desktop)

pairs, the 2a-2c style scenes, skeleton (hubs, refit), match, order,
corridors, melnea, south_c, the 4 ring scenes, hub_arms, hub_rings,
nocut_paths, nocut_map.

## Ideas (from TODO.md)

- Zoom levels with a "main" mode per level, found from network
  characteristics (stop spacing, route length); other routes as thin
  lines showing only transfers at the main level; sometimes just one main
  mode. Agnostic to network size: the same relative attributes give the
  same relative result.
- Every corridor should handle some max N lanes, which forces
  simplifications.
