# Stages hub_arms, hub_rings

Every skeleton hub laid out by the ring rules (`hubs/rules.md`) on the
skeleton's disks; nocut (`stages/nocut.md`) draws the paths and the map
on them. Module `rings.py`; rules in `extract.py` (E), `hub.py` (F),
`ring.py` (Q1-Q6), `ring_draw.py` (Q5-Q10 drawing).
Params: hub_arms `stub`, hub_rings `stub`, `mark`.

- hub_arms: per hub `extract.hub_input` (E1-E4) and `hub.ring_hub`
  (F1-F3). A zip branch's F3 shift moves only its corridor's fork stub;
  the corridor past its next point is unchanged. Each arm's track is its
  corridor from the disk edge (from the fork for a zip branch) to the
  far end, or to the other hub's disk edge when both ends are hubs.
- hub_rings: per hub a scene `h<node>` (origin the hub center, line ids =
  route ids) on those tracks, lane offsets from corridors, laid out by
  Q1-Q6 (`built.Built` with paths off): entries, lanes, bars, R.
- Helpers nocut builds on: `build_rings` (scenes with a `Built`
  subclass), `build_map` (lanes cut at each hub's `Built.cut`, dropped
  lanes capped at the trim, zip trunks not drawn), `hubs_parts`,
  `cuts_svg`, `EDGE`.
- `Built` with given tracks skips corridor crossings and arm lanes (the
  map draws them).
- Issue kinds: hub_arms `hub` (notes), `extract`, `overlap` (two disks
  overlap), `swallow` (another skeleton node inside a disk), `passer` (a
  route near no member junction, or a bundle crossing with no route
  joining, leaving or ending); hub_rings `ring` (45 deg pairs, nothing
  fits).

## Removed 2026-10-29

The disk-cut stages hub_paths and ring_map (lines leave their arm at
the disk edge) and hub_arms' recenter rounds (disk moved onto its core
and grown, only needed for the disk cut; off since `no_recenter`, it ran
away at merged hubs: 1096 moved 225 m). nocut replaced both. Last
measured with them: baselines `busiest_fork` and earlier; the
recentered-disk table is in `history.md`.
