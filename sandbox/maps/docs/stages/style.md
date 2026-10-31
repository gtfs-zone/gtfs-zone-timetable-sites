# Stage style

Hand-written scenes (`scene.py`, `hub_scenes.py`) drawn in the final look,
all in one panel in the bbox frame. No feed. Its resolved params are shared
by skeleton, corridors and the hub stages (width, casing, corner, fork,
straight, swap, swap_r, ring_min, ring_run...). Full calculation: the
`style.py` docstring.

## Decisions (agreed with the human)

- Pitch = width + casing; lines in a corridor keep their own casing, so
  neighbors share one casing of white.
- `corner` is the innermost line's inner edge radius; centerline radius
  corner + bundle / 2, lines concentric. A short segment caps an arc at
  half of it (`corner` issue).
- Bend / fork (unforced): trunk = end with most lines; each line keeps its
  slot to the node minus its turn's tangent, then one arc-line-arc
  connector, concentric: radius = trunk's minus the line's mean offset to
  the inside, at least corner + width / 2 (5e; one radius for all pinched
  the split to 8.7 m).
- Slot swap at a bend or fork: an X on the trunk before the turn (S at
  `swap` deg with arcs of `swap_r`, the group's S's on one center), then
  the concentric turn; falls back to one connector when any part is cubic.
  Busier line on top.
- T / crossing: only classified here (through pair, forced directions) for
  corridors; a scene node of these kinds raises. They are drawn as hubs.
- Drawing order: casings of all lines before colors (branches do not cut
  their trunk), caps, markers, slots.
- Transfer (2b): crossings found geometrically, interior to both
  corridors, on straights at 90 deg (else raise). Dominant corridor = more
  trips through the node (then lines, then length), drawn on top. Quadrant
  = emptiest within `density_r` (fewest stops, then least line length,
  outside both bundles, ignoring points beside the crossing's own lanes);
  ties left-front, right-front, right-back, left-back. Arc of radius
  `shift` around where the near lines cross; its casing under the lines,
  its color over them. Slot = round-ended bar, border per line. `express`
  issue for a line skipping inside a slot, `slot` for a slot reaching the
  other bundle.
- Termini: one cap per line; at a stop marked transfer, neighboring lines
  ending there share one cap (round outer corners, square between).
- Secondary service: the primary stop gets the line's own terminus drawn
  over its continuing stroke (white seam); stops past it a dot of its
  color in the marker. Primary stop is hand-set; a rule waits for data.
- A stop inside a trim slides out to where its lines are back on their
  lanes, keeping order (`slide` issue over `slide` m).

## Scenes

- split, turns, termini, crossings, secondary: the 2a-2c reference.
- melnea (hub 1056), south_c (hub 761): hand hubs on core rails, see
  `hubs/hand.md`. `south` (the R1-R12 proposal) is kept only as data that
  south_c and south_ring build on.
- south_ring, south_ring_w, melnea_ring, prudential: ring hubs by the ring
  rules, see `hubs/rules.md`. prudential is `server.py hub 861` output.
- Removed 2026-10-25: tee, fork, swap, node (forced-T situations) and the
  hub proposer's diff issues.
