# Stages nocut_paths, nocut_map

The ring hubs with no disk cut: the map (agreed 2026-10-28; it bends
`hubs/intentions.md` "the disk is a cut"; the disk-cut stages were
removed 2026-10-29). Module `nocut.py`, after hub_rings. Params: nocut_paths `reach`, `bend_r`, `mark`;
nocut_map `edge`.

- Inside the skeleton disk a non-zip corridor runs on the skeleton's
  traced line (`Skeleton.inner`), not its spoke (phase 2 item 7, pending
  the human's look); 6 arms whose corridor starts at another node keep it.
- Q11 (2026-10-29): corridor ends bend onto their entries. Pass 1 lays
  the hubs out; each plain arm's corridor end is then a clothoid from its
  lanes' center on the entry's radial at R + ring_run out to the street
  (smallest radius >= `bend_r`, within `reach`), and pass 2 lays them out
  again on those corridors with Q1's far points pinned, so Q9 mostly runs
  straight in. Two close hubs' bends join as one clothoid (the street
  between dropped) unless its lanes would not leave both zones (818 /
  829). Zip arms keep their street.
- Same hubs, arms, frames, entries and bars as hub_rings (Q1-Q8, Q10
  unchanged), except R: Q6 first shrinks the inner fillets (param
  `inner`, the innermost line's inside edge down to 20 m from corner 45)
  before R grows. R was set by the fillets at 40 of 83 hubs. The disk is still the extraction radius (E1-E4) and Q6's
  cap; it is neither drawn nor a cut.
- Hand-off: an arm starts where the last of its lanes (at their offsets)
  leaves R + ring_run from the core center for good (its last exit).
  Zip branches and a dissolved zip's last branch too: their forks sit at
  the skeleton disk's r, often inside R + ring_run (928's 56 m inside R).
  Q9's search (5 m steps) then finds the innermost start that fits, up
  to `reach` m out (half the arm at most).
  Q1 takes each entry from the arm's point 60 m out along its track
  (2026-10-29, 194); an arm alone on it may take the free neighbor its
  angle leans toward when that removes 45 deg pairs or one-entry links
  (Q8a, 2026-10-29). Q3's order keeps the angle from its old disk-edge
  start (`NoCut.ring_arm_start`).
- Invariant: no line leaves its arm within R + ring_run (issue `cut`).
  An arm with no corridor past it fails its hub: 917 / 952 (917's zip
  fork 52 m from 952's core, inside its 60 m zone). 37 / 784 (cores
  132 m apart) failed at hub_rings' R (zones 75 + 70 m); with `inner`
  they are 60 + 60.
- Hub pairs (B1 / A5, 2026-10-28): a corridor between plain arms of two
  laid out hubs, up to `pair_max` m between their arm starts, is one S per
  line from bar to bar (`pair_run` radial, then arc-line-arc at the
  largest radius, as one parallel bundle), each hub drawing its half; the
  lanes between are dropped. Where no arc-line-arc fits (847 between 839
  and 828, 948 at 943), one clothoid bar to bar instead. Skipped: zips, a
  line not through both, two entries, lines in another order at each end,
  the clothoid loops.
- Lanes a hub drops end at R + ring_run with a cap, not at the disk edge.
- Panel `final` (nocut_map, 2026-10-29): the map as it would ship, no
  circles, disks or skeleton. Bars only at hubs with a transfer (two or
  more bars); a hub with one bar gets a stop dot per line on it instead;
  other stops are white dots (`stop_dot`) per serving line, on its lane
  or, between a hub pair, along the S. Tips: stop names and lines.
- Issue `circle` (nocut_map): a corridor lane inside a hub's stop circle.
  hub_paths' "bends from N m outside the disk" is dropped here; the start
  distances are stats instead.

## Found

- Inside the old disk the corridor was the skeleton's spoke (a straight
  run from the hub center, `skeleton.py`), not the street. Neither aiming
  it at the core nor the traced street changes the cubic count (53 to 55,
  53 to 54): at R + ring_run the arm's heading barely moves.

- Inside the skeleton's disk the spokes aim at the skeleton's hub
  center, not the core, and can cross the stop circle (1079: nw passes
  52 m from the core, R 83). Hence the last exit, not the first.

Measured 2026-10-28 against hub_paths / ring_map on the same tree
(baseline `pre_nocut`), last exit:

| | hub_paths / ring_map | nocut |
|---|---|---|
| bends outside the disk | 114 | - (starts: median 30 m, 132 of 507 over 50 m) |
| cubic joins | 41 | 53 (first exit: 63) |
| express (lines through a bar) | 1 | 1 (first exit: 5) |
| ribbon does not fit | 16 | 18 |
| room / lane | 0 / 2 | 1 / 1 |
| circle | - | 15 (800: 6, 282: 3; first exit: 32) |
