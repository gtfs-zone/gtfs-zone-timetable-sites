# Next: 839's west corridor (handoff, 2026-10-30)

Human: the west side of hub 839 "was and still is a mess". First ask the
human what looks wrong there (which panel, which lines), then measure
before code. Tree = baseline `q6_facing` (PYTHONHASHSEED=1, `check --diff
q6_facing` is empty). Hub ids: 839 (old 829), neighbor 828 (old 818).

Done this session (looked at, "looks good"):
- Pair S falls back to one clothoid bar to bar (847 to 828, 948 at 943).
- Q6 gap test skips facing lanes of lines running to the neighbor entry:
  839 R 110 -> 43, 828 51 -> 40, 233 / 1025 45 -> 40.
- Ring transfer arc tooltip no longer says "placed by hand".

Facts on 839's west side (nocut_paths, frame axis ~3 deg, entries 45 k):
- Arms w, w2, w3 are one zip (trunk 1266, inside the disk) at angles 175,
  177, 174, all on entry 4. Corridors: w = 1263 (505, 751, 504, 501),
  w2 = 1265 (751), w3 = 1293 (504, 501, 505), nw = 865 (501, 504, 505,
  11, 7).
- Links: 501 / 504 / 505 nw -> w and w3 -> nw (one direction per branch,
  none stop at 839); 751 w2 -> w (stops at 839, bar on entry 4); 7, 11
  nw -> se.
- Entry 4 lanes 504, 501, 505, 751 (w3's block first, w's lines left to
  connectors); entry 3: 7, 11, 505, 504, 501. Order differs between nw
  and w3 (501 vs 504 nearest the 3 / 4 wedge): one crossing, parked by
  the human ("order later").
- Issues (`check --issues nocut_paths:ring`): 501 / 504 / 505 45 deg
  joined inside, inner arcs capped 4-12 m; "751: w2 and w on one entry".
- Corridor orders of the zip branches differ (1263 vs 1293), so the
  branches' lanes may cross where the zip splits.

Scratch script idea (not in the repo): run STAGES up to nocut_paths with
Runner, then `data.built[839]` (`.ring`, `.ring_h`) and
`data.arms.hubs[839]` (`.arms`, `.zips`).

Human's direction: simple and general rules over special cases; ask
before changing the look.

# Next: keep hubs from growing large (818 / 829 area, 2026-10-29)

Human: a hub like 829 growing so large is a problem, and hub placement in
that area looks generally not great. Consider ways to keep hubs small
before fixing 818 / 829's sharp turn (next thing to fix, after Q11).

Found (tree = Q11 bends, not yet a baseline):
- 829's R is 110 m, set by Q6's neighbor-bundle gap alone: nw (7, 11,
  505, 504, 501) on entry 3 and w / w2 / w3 (504, 501, 505, 751) on
  entry 4, 45 deg apart. Without that gap rule R would be ~43 (line 4's
  fillet 7 -> 1); other gaps need <= 33.
- The bundles' facing sides are the same lines: 505 / 504 / 501 turn
  nw -> w (a 45 deg pair, "joined inside"), so the gap R is spent on an
  out-and-back.
- Streets really are close: nw leaves at 142 deg, w ~178. Q8a cannot help
  (w / w2 / w3 share entry 4; nw leans toward 4, which is taken).
- Entries by hand: nw -> 2 or w's -> 5 gives R 70 (zone 90 m); today
  829's zone is 130 m and 818's 71 m with cores 203 m apart, leaving 2 m
  of corridor 836. Each hub's frame axis is its own, so 818 sw and 829
  ne radials are 22 deg apart: joined in 10 m only at r 2 m, so Q11
  keeps the street and Q9 makes 10 cubics.

Measured 2026-10-30 (ids shifted: 829 is now 839, 818 is 828):
- Q6 with a 45 deg pair's lines left out of the neighbor gap test: R
  changes only at 839 (110 -> 43) bbox-wide (233, 1025 45 -> 40, 1140
  82 -> 80, rest same). 839's 5 cubic joins to 828 (the squiggle) go away.
  Its 501 / 504 / 505 hairpins (Q8, 135 deg) then cap to 4-12 m, so they
  need another drawing. None of them stop at 839.
- Pair line order: entry 3 outside-in 501, 504, 505; entry 4 504, 501, 505.
- Tooltip "placed by hand" on ring transfer arcs: ring_draw reused the hand
  quadrant label; now "ring" with its own tip.

- Squiggle cause: corridor 847 (839 ne to 828 sw, same 5 lines, same
  order) qualifies for the pair S but is skipped as "cubic": from 5 m
  past 839's bar, 828's is 35 m ahead, 20 m sideways, headings 22 deg
  apart; arc-line-arc at one radius >= 32 m (half 22 + swap_r) loops. The
  fallback is each hub's Q9 path onto 3 m of street: per-line cubics.
  Clothoid bar to bar: center min r 26 m (pair_run out: 18 m). Also 948
  (hub 943) skipped as cubic. With 839 at R 43 the pair S draws.
- Human: 45 deg pass-through lines may leave the hub (not restricted to
  it); fix the underlying squiggle first.

- [x] Pair S falls back to one clothoid bar to bar where only a cubic
      fits (847, 948 drawn); stale Q9 cubic issues dropped. Baseline
      before: `pre_pair_clothoid`.
- [ ] Human looks at 839 / 828 (847) and 943 (948).
- [x] Q6 gap test skips facing lanes of lines running to the neighbor
      entry (839 R 43). Baseline before: `pair_clothoid`.
- [ ] Human looks at 839 / 828, 233, 1025. Order of 501 / 504 later.

Ways to consider (pick with the human, none agreed yet):
- [ ] Measure first, bbox-wide: per hub the constraint that sets R and R
      without it; hubs whose zone reaches a neighbor's; group by cause.
- A. Q1 may move an arm off its lean when a 45 deg pair inflates R past
     some amount (829: R 110 -> 70; maybe 767 / 928 too).
- B. A 45 deg pair's lines as an out-and-back (plan's option B), so Q6's
     gap check skips them and the bundles need not sit side by side.
- C. Cap R by the neighbors: a zone never reaches another hub's zone
     (needs a fallback when nothing fits).
- D. Hub placement / membership in the area (G1, merged hubs 739, 767,
     790, 829): where 818 / 829's cores and frames sit, which streets
     belong to which hub. Human: "looks generally not great".

# Current plan: corridors bend onto their entries (Q11, 2026-10-29)

Agreed with the human: the cubic joins (and steps like 267 nw's 15 / 41 S)
come from arms reaching R + ring_run beside their entry's radial. Moving
the step inward only moved it ("not the goal"). Instead each corridor end
bends onto its entry's radial so its lanes arrive on their entry lanes.

- Entries stay Q1's 45 deg ones (option a). The bend is on the corridor
  (tracks and spans), so stops, the other hub and nocut_map see it.
- Gentlest bend: a clothoid (pyclothoids G1Hermite) from the radial at
  R + ring_run to the street, starting as far out as needed for its
  smallest radius to stay >= param `bend_r` (guess 100 m, human to tune),
  up to `reach`. Plain arcs if the clothoid does not work well.
- Two bends that overlap (close hubs, e.g. 818 / 829, 267 / 268): one
  clothoid entry to entry, the street between dropped. Stops move onto
  the curve (nearest point). Two arms on one entry may merge.
- [x] Pass 1 nocut_paths as today for entries / R / offsets; bend the
      corridors; pass 2 on them with entries pinned (Q1's far points).
- [x] Measure against q1_pairs: ring 104 -> 80, cubic 43 -> 17 (818 / 829
      10: corridor 836 kept, zones overlap), ribbon 5 -> 7, no new failed
      hubs or cut issues. Street resumes median 80 m past the arm start.
- [x] Docs: nocut.md, nocut.py docstring, param docs; experiments.md.
- [ ] Human looks: 267, 880, 37 / 784, 818 / 829; tunes bend_r (100 m
      drops a median 80 m of street per arm). Then baseline `bends`.
- [ ] Left cubics 37, 767, 784, 790, 928 (2), 952; 818 / 829 overlap.

# Handoff (2026-10-29, for a fresh agent): next nocut ring issues

Tree = baseline `q1_pairs`: diff against it, with `PYTHONHASHSEED=1`.
Q8a (Q1 entries avoid 45 deg pairs) is done and looked at ("pretty much all
looks good"); experiments.md top entry. nocut_paths ring 104 (was 154).
Pick the next item with the human; measure bbox-wide before code
(`check --issues nocut_paths:ring --limit 200`, grouped by kind and hub).

Remaining nocut issues (q1_pairs):

| Kind | n | Hubs (count) |
|---|---|---|
| joins entry N by a cubic (Q9b connector) | 43 | 818 5, 829 5, 880 4, 267 3, 268 3, 790 3, 850 3, 37, 254, 767, 784, 928, 1110 2 each, 89, 252, 800, 811, 952 |
| inner arc capped | 20 | mostly with a 45 deg pair, same line |
| 45 deg apart, joined inside | 17 | 767 4, 829 3, 739 2, 790 2, 1012 2, 233, 889, 898, 928 |
| on one entry (two arms of a link) | 16 | 1102 4, 863, 1129, 1135 2 each, 731, 739, 829, 928, 983, 1018 |
| ribbon does not fit | 5 | 767 s, 850 ne, 863 s2, 889 w, 1129 se |
| nothing fits inside R | 2 | 216 (25 m), 928 (102 m) |
| hub failed | 1 | 1214 (sw: no corridor past R + ring_run) |
| nocut_map lane | 1 | SL3 on edge 972 ends inside a collapsed corner (from Q8a; cause not found) |

Candidates, roughly by size:
- [ ] Cubic joins (43, now the largest kind): find why Q9b falls back to a
      cubic; 818 / 829 / 880 lead. Likely one cause across hubs.
- [ ] 45 deg pairs left (17), options agreed as next steps:
      B. out-and-back (arms under ~40 deg apart: 1012 SL 741 / 743, 233,
         928) as two hub ends, extending E1's U-turn rule to every link.
      C. a drawn hairpin (style change, ask first).
      D. merged hubs 739, 767, 790, 829: real sharp turns from the merge;
         belongs with G1 / hub membership.
      1012 and 928 stay because Q8a never moves an arm that shares its
      entry (zip bundles); 889 / 898 traded an on-one-entry for a pair.
- [ ] On one entry (16), 1102 worst.
- [ ] SL3 lane issue on edge 972 (small, a regression from Q8a).
- Older open items below still stand (1102 fork tick, 1214, 800 "a mess",
  E1b 1160, E1c 252, A1b 917 / 952, 1072 / 1096).

Measure scripts from this session (rebuild if gone): scratchpad `q8/`
ran `Runner(STAGES[:nocut_paths])`, then per `rg.built[node]`: `b.ring`
(entry, r, d), `b.scene.hub.paths` (line, a, b), `b.tracks[cid]`,
`b.uv(point)` for core-frame angles, `rg.arms.hubs[node]` (zips, trips,
`hub.members`). Monkeypatching `ring.entries` in such a script compares
rules without touching the tree (the server hot reloads on edits).

# Current plan: rings with no disk cut (stages nocut_paths, nocut_map)

Doc `sandbox/maps/docs/stages/nocut.md`. Agreed 2026-10-28: latest point
that fits, outer junctions as corridor kinds (phase 2), new stages in this
tree. `main` is stale (bbox south, match.jump): diff against the latest
nocut baseline, now `q1_pairs` (see the handoff above).

## Handoff (2026-10-28 late, for a fresh agent)

- 2026-10-29 trim: hub_paths, ring_map and hub_arms' recenter are gone
  (experiments.md); sketch reads hub_arms. Diff against baseline `trim`;
  notes below about those stages are history.
- State: A4b and A5 / B1 done and looked at (experiments.md top entry).
  match.jump 250 and nocut `pair_s` (pair_run 5, pair_max 1000 = every
  pair) are in params.json and the tree. `main` stays stale.
- Not yet looked at by the human: the three new disk overlaps from jump
  250 (89 / 880, 767 / 800, 856 / 880), long pairs whose S drops the
  street shape and stops (pick pair_max with the human).
- The human runs the server (last seen on :8000, no port argument;
  before that :8813). Check with `pgrep -fa sandbox.maps.server` and
  `ss -ltnp`; never start a second one. Before
  asking for a look, make sure it runs.
- Looking without the page: a scratch script that runs `Runner(STAGES)`
  and wraps `result.panels[name]` in an `<svg viewBox>` around a hub,
  rendered with `uvx --from cairosvg cairosvg`; route shapes over the
  skeleton edges (ids labeled) found 818's cause in one picture.
- E1 done (terminal loops, off-skeleton tails), baseline `e1_tails`:
  diff against it. Human looked: 46 / 790 great, 829 mostly good
  (follow-ups listed under E1). Open from that look: 880 / 856 (question
  pending), 800 "a mess" (route 4), F1 (final map stage with stops).
- Stopping point 2026-10-28: nothing half done; tree = `e1_tails`.
  Scratch measures (walks per hub, why R) were one-off scripts; rebuild
  from `extract.hub_input` and `ring.layout` if needed.
  Next: answer on 880 / 856, then E1b (1160), E1c (252), F1, A1b
  (917 / 952), C1 (928).

### Q1h. 194: entry by the arm's heading, not its angle from the core

Human (2026-10-29): fix 194 (one route, 11, split onto a one-way pair),
keeping splits within a route. Cause: e's heading (60 m out, past a 90
deg jog) reads east, so F2's core lands 65 m out (disk r 56), beyond
nw's entry; by angle from the core nw and se both take entry 7, nw -> se
is a U-turn and se gets no lane.
- [x] Q1 by the arm's point 60 m out (heading itself tried, worse). Was: Q1 takes each arm's heading at its start (track tangent, core
  frame) instead of its start's angle from the core; Q3's order within
  an entry keeps the angle. Measure against `pre_q1h`: 194's 4 ring
  issues -> 0, entries changed per hub, ring / circle / cubic counts.
- [ ] Human looks at 194, and 790 / 767 / 89 (1-2 issues worse).

### E1. Terminal loops: one through path, not two hub ends

Human (2026-10-28): "hub 46: 43 should pass straight through instead of
bouncing out. Why? Is this overbuilding we can eliminate? Same in 1160
and 252."
- Found at 46: 43 and SL5 have no through link, only hub ends (43 on ne
  and s, SL5 on s and se). It is a terminal loop: 43 dir 1 starts at the
  hub leaving on ne (1292), dir 0 arrives on s (1321); E3 links visits
  within one pattern, so each end is its own path. Each hub end goes to
  its stop's bar (`rg.stops`, `entry_of` in nocut), so ne swings round
  to the s entry: the bounce.
- Bbox-wide (b1_pairs): 13 lines end on 2+ arms of one hub with 0-1
  through links: 46 (43, SL5), 790 (354), 800 (4), 811 (4, 3 arms), 829
  (SL4), 856 (43, 504, 501), 880 (55, 504, 501), 1046 (11). 34 end on
  one arm.
- Not the same cause at 1160 (16 and 17 end on sw, 16 also through
  se2-w; 18 on se; CT3 on w) or 252 (no hub ends: 10 nw-se, CT3 n-nw,
  8 nw-n and nw-se). Ask the human which line bounces there.
- Rule to bring (ask first): a route whose patterns end at a hub on two
  arms (one ends arriving, another starts leaving) is linked between
  them, its stop drawn on that path's bar. Measure: lines ending on 2+
  arms 13 -> 0, hub paths, ring / circle issues.
- Walks checked (2026-10-28, b1_pairs tree; 14 lines on 2+ arms, 34 on
  one). Correction at 46: 43 dir 0 leaves on s (its ne visit stays in
  the disk), dir 1 arrives on ne; SL5 leaves s, arrives se.
  - Terminal loops (first / last stop in the hub, leaves on one arm,
    arrives on another): 46 (43 ne / s, SL5 s / se), 790 (354 w / e),
    829 (SL4 sw / w), 880 (55 w / w3), 952 (39 ne / n). 6 lines: the
    rule fits.
  - Not terminals, other causes: 856 / 880 (504, 501, 43: walks cross
    corridors inside both disks, 1320 / 1293 / 862, so no two arm visits
    are adjacent; the overlapping pair), 800 / 811 (route 4, the 818
    matching mess), 1046 (11 dir 1 detours s -> w -> n and back). 8
    lines, left out of E1.
  - 1160: 16 / 17 / 18 / 708 start and end at a stop 48 m in, reached
    over w and n stubs that stay in the disk. 17 ends on sw only; its
    end goes to its stop's bar (`entry_of`), likely on w: the "west bit"
    (C2). A one-arm hub end drawn to a bar on another entry, not E1.
- [x] Terminals only, agreed with the human. Coded in E3 (`extract.py`):
  linked 46 (43, SL5), 790 (354), 952 (39). Arms under 45 deg apart are
  a U-turn and keep two hub ends: 880's 55 (7 deg, one entry, the line
  was not drawn), 829's SL4 (26 deg, a hairpin). Ending lanes 63 -> 55,
  nocut ring 173 unchanged. Pictures: 46 and 790 straight through.
- [x] Human looked: 46 "great", 790 "great" (800 below it "a mess").
- [x] 829: 501, 504, 505 come through the stop, then "do a weird loop
  inside the hub". Human: cut it; that should allow a smaller R.
  Cause: dir 1 ends at stop 6551, 280 m out past nw over a street not in
  the skeleton; the walk stops at nw 88 m (r 184), so sw2 was a hub end.
  Fix in E3: a walk ending in the disk with its last stop past r + corner
  (and the shape reaching it) leaves on that arm. Only 829 changes;
  baseline `e1_tails`. R stays 75: set by 11 and 7 (nw to entry 0,
  outermost of 7 lines, fillets fit only at 75 with the full shrink).
  Human: "R looks fine there"; no ordering rule needed.
- [ ] 829 follow-ups (human, 2026-10-28, "looks mostly good"):
  - 4 should do an in and out (today: se / ne zip, "4: se and ne on one
    entry", "ne: ribbon does not fit").
  - SL1, SL2, SL3, SLW have a small disconnected segment that should not
    be there.
  - A small overcrowded loop between 829 and 898 should not be there.
  - 501 (and likely others) should not leave 829 to the northwest: their
    terminal (stop 6551, 280 m out) is reached over a street not in the
    skeleton, so the walk snaps onto nw. Not critical, but inaccurate.
- [ ] 880: out of 856, 501 / 504 fork north and south, and neither branch
  reaches the rest of the network. Human: go straight to 880 and fork
  there into the two real branches (where the real split is).
  Found: 856 / 880 cores 174 m apart, r 143 / 250, so 880's disk
  swallows 856's west corridors. Between them 501 / 504 use one-way
  streets (west on 1316 / 1317, east on 888); both hubs give them hub
  ends on w and w2 and no link. Options asked (no answer yet): the
  one-way pair between the hubs as one corridor, one S into 880
  (`pair_s`), fork past 880; or merge 856 and 880 into one hub.
  Human (2026-10-28): "more of a real bug; if there isn't space to split
  and they're going between two hubs, they should be merged, regardless of
  direction".
  Measured (scratch `parallel.py`, jump 250 tree): 25 hub pairs (hub +
  its zip forks) joined by 2+ edges. Edge length outside both R + ring_run
  is not it (856 / 880: 320 / 190 m). Gap between zones (core distance -
  both R + ring_run): 790 / 800 -39, 1072 / 1096 27, 256 / 1177 33,
  856 / 880 48, 811 / 818 67, 1029 / 1046 86, 917 / 952 (hubs fail);
  next 20 / 739 116, 818 / 829 122 (1287 an empty duplicate of 1286),
  then 151+. One 45 deg S at corner 45 takes ~64 m, a split and rejoin
  ~128 m. Rule draft: `split` 100 m, under it the edges become one
  corridor.
  Agreed (human, 2026-10-28): merge in the skeleton, zone = skeleton disk
  r as proxy. Drawing between two hubs, also for `pair_s`: S onto the
  street shape and off again when both fit, else one direct S (B1's
  rule; replaces pair_max). Merged pairs never have room (< 128 m), so
  the kept edge (shortest) only serves matching and stops.
  Skeleton gaps (scratch `skgap.py`): 917 / 952 12, 1072 / 1096 17,
  811 / 818 32, 1029 / 1046 36, 256 / 1177 41, 270 / 273 44, 818 / 829
  56, 790 / 800 57, 856 / 880 83; next 20 / 739 100. `split` 90 merges
  9: the 7 above, 818 / 829 (empty duplicate 1287, fine) and 270 / 273
  (route 18 loop; nocut gap 151 m, a proxy miss from the core, not r).
  Human: either way fine for those two, whatever is simpler.
  - [x] `skeleton.merge_parallel`, param `split` 90 (experiments.md top
        entry), baseline `split`: diff against it. 256, 270, 273 dissolve.
        856 / 880 one bundle into 880, fork there; nocut failed 2 -> 0.
  - [x] Human looked: 856 / 880, 917 / 952, 790 / 800 "look good"; the
        rest assumed fine. Next: hub 1102 (below).
  - [ ] 1072 / 1096 regressed: 1096's disk (hub_arms growth) swallows
        1072, corridor 1098 ends inside it, 3 lines stop at (-377, 168).
        New overlap 1029 / 1046 too. Find the cause, bring a rule.
  - [ ] Then: between two hubs (pair_s), S onto the street shape and off
        when both fit, else one direct S; drop pair_max (B1's rule).
- [ ] 800: "a mess" (route 4, as 818 / 811).

### G1. 1102: two crossings merged into one hub (next, human 2026-10-28)

Human: "lets do 1102 next, it's a bit of an odd issue". Setup (tree =
`split`; scratch `h1102.py NODE` dumps edges / arms and renders nocut_map,
skeleton graph, raw, corridors around a hub):
- Real streets: a NW-SE avenue (route 1) crossed by two parallel NE-SW
  streets about 208 m apart along it. Skeleton junctions 207 and 211
  (one per crossing) merged by disk overlap: hub 1102 at (-640, 304),
  r 111, nocut R 81; the avenue between them removed inside the disk.
- 6 arms zipped to 4: ne (1106, to 1096), sw (1374), fork 1368 (se 1366,
  sw2 1375), fork 1372 (nw 1370, ne2 1371). Routes 8, 10, 47, 171, 708
  on every arm; 1 on the avenue (1372 / 1368 sides).
- Issues (nocut_paths): every line "45 deg apart, joined inside" on
  entries 0 / 7 and 3 / 4 (9), "inner arc capped" (8). Picture: the
  bundle hairpins on the ring's east side and S's on its west.
- Also visible: the 1072 / 1096 stubs at the top right (see 880 above).
- Looked (2026-10-28, `split` tree): the real crossings are the zip
  forks 1369 (upper) and 1365 (lower); the hub center sits on the avenue
  between them, where nothing happens. Each cross street is split across
  the merge: upper street NE half on fork 1369 (ne2), its SW half a spoke
  from the center (sw); lower street NE half a spoke (ne), its SW half on
  fork 1365 (sw2). 8 / 47 / 171 / 708 run straight along the upper street
  in reality; in the hub they enter on ne2 (zipped with nw, entry near N)
  and leave on sw (W): a turn, drawn as the west S. 8 / 10 / 708 turn
  from the lower street NE onto the avenue SE: drawn as the east hairpin.
  Members 207 / 211 merged by disk overlap only (r about 100 each, 208 m
  apart); at least 40 of the 80 hubs are merges of 2+ junctions.
- [x] Human: what is odd here? "the root cause is that it's a merge of two
      intersections". Also 1096 "gets shifted way out of where the
      intersection should actually be". Simple solutions first, removing
      rules if anything.
- 1096 found: hub_arms' recenter runs away. Round 0 core 66 m off, r
  100 -> 167, arm w (1098) loses room and drops, then ne / sw (one
  street) slide the core 225 m NE, r 325. 1096 is also two T's merged
  (members 195 / 206, 150 m apart).
- Scratch trials (scratchpad `patches.py`, `chk.py`, env NORC / NOMERGE /
  JOIN / HALF), all vs `split`:
  - No recenter (disks stay the skeleton's): cycle 9 -> 0, overlap 11 -> 0,
    swallow 3 -> 0, hub 68 -> 46, ending lanes 42 -> 31, hub_arms 28 s ->
    2 s; nocut ring 142 -> 157, nocut circle 5 -> 0; hub_paths ring 267 ->
    392 (disk-cut model, needs recentered disks). 1096 drawn on its upper
    T. 1102 unchanged.
  - No disk-overlap merge: hubs 80 -> 221, crossings 56 -> 237, nocut
    errors. The merge is needed (two-way streets, doubled lines).
  - Merge by fixed center distance 90 / 120 / 150 m: overlap 79 / 39 / 22,
    nocut errors (KeyError corridor 1193) or failed 4. Worse.
  - Merge radius corner + routes x pitch / 2: hubs 103, nocut ring 228,
    failed 12, errors. Worse.
  - Merge distances (scratch `merges.py`) run 20 to 215 m with no gap;
    1102 is 208 m (overlap 3 m), 1096 150 m.
- [x] Human: "try a branch for both", simplify where it costs nothing;
      asked why 1102 merges while 1072 / 1096 (same distance) do not: r
      100 + 111 vs 208 m (3 m overlap), r 100 + 100 vs 217 m.
- [x] Params `hub_arms.recenter`, `skeleton.zip_street`, `skeleton.zip_near`
      (experiments.md top entry); params.json false / true / true.
- [x] Human on 1102 with all three: "the x in the middle looks very bad,
      I liked it much better before". zip_street / zip_near removed;
      recenter false stays in params.json.
- [x] Human looks at recenter off alone: "1096 looks great". Kept,
      baseline `no_recenter`: diff against it.
- [x] 1102 again: human agreed to try the stop at the busiest member.
      Param `skeleton.busiest` (experiments.md top entry), true in
      params.json.
- [x] Human: "1102 looks good now, but 1355 is in the wrong place".
- [x] 1355 (1102's zip fork) placed at the arms' last shared point, on
      207 (experiments.md top entry, follow-up). Baseline `busiest_fork`.

#### G1 handoff (2026-10-29, stopping point for a fresh agent)

- Tree and params.json: hub_arms recenter false, skeleton busiest true,
  zip fork at the shared run's end (always on, no param). Diff against
  `busiest_fork`. Scratch scripts (look.py, look4.py, patches.py) were in
  this session's scratchpad; rebuild from `h1102.py` notes above if needed.
- [ ] 1102 nocut_map at fork 1355 (upper crossing): a cut tick across the
      bundle at the fork and a green lane stopping short of it. Find the
      cause (likely the far fork past R + ring_run: nocut `arms_inward`
      starts zip branches at the fork; or the corridor fork drawing),
      then show the human.
- [x] Hub r from the widest arm (param `skeleton.arm_r`, true in params.json): r = corner +
      (most routes on one arm, 45 m out) x pitch, not all routes near the
      junction. 207 r 100 -> 89, 211 111 -> 100: 189 < 208 m, no merge, two
      plain crossings, no fork 1355. Diff vs `pre_arm_r`: hubs 80 -> 87,
      unmatched km 40.5 -> 38.6, crossings 64 -> 52, corner 43 -> 37, nocut
      ring 80 -> 62, zips 36 -> 31; overlap 3 -> 5, circle 1 -> 3, passer
      27 -> 31, swallow 0 -> 1, ending lanes 30 -> 34. Awaiting the human.
- [ ] Not looked at yet with busiest on: 1214 fails (sw: no corridor past
      R + ring_run), overlaps 37 / 784 (0 m), 818 / 829 (68 m), 850 / 889
      (18 m).
- [x] `sketch` stage errors with busiest on: `sketch_jfk.ENDS` names node
      1391, renumbered in this tree. Re-picked: n is 1378 (same track and
      hub end, entry point unchanged).
- hub_arms panel hash varies with PYTHONHASHSEED (two draw orders); run
  check with PYTHONHASHSEED=1, as the baselines were saved.
- Hypothesis to check: the two crossings should stay two hubs (or one
  passing corridor each, item 9), so lines run straight through each;
  merging puts both streets' halves on adjacent entries and the zip
  pairs them, making 45 deg joins. Related: hub membership plan (B / C)
  and item 9 (passing corridors).

### F1. A stage with the final map, stops labeled (soon)

- [x] 2026-10-29: panel nocut_map/final (no circles, bars only at hubs,
  dots elsewhere, hover tips); awaiting the human's look.

Human (2026-10-28): "maybe we need to add another phase soon that shows
the final map with all of the stops labeled, hoverable so I can compare
with the actual map". A stage after nocut_map: every stop drawn with its
name, a hover tip (name, stop id, routes), so the drawing can be checked
against the real MBTA map. Plan it with the human (which stops, label
placement or hover only) before code.

### E1b. 1160: terminal stubs and self loops (C2)

Human (2026-10-28): "16 comes to the stop marker from the west (fine),
but instead of going through and splitting east and south, it bounces
back out the way it came. 17 and 18 should not have those little bits
going west, they should just end at the hub on the south side (probably
need some minimum for this). There was a self loop for the latter two,
but I think this loop got handled in an earlier step. Maybe we need to
not handle loops in this way, or clean them up more comprehensively?"
- Walks: 16 / 17 / 18 / 708 start and end at a stop 48 m in, over w and
  n stubs (w to 98 m, n to 39 m, inside r 126). 17 / 18 end on sw / se;
  their hub end goes to the stop's bar on w (`entry_of`).
- To find: where the self loop was handled (match / corridors / E3),
  and why 16's se2 -> w link plus its sw end draw as a bounce, not a
  pass through the stop splitting to sw and se2. Bring a rule.

### E1c. 252: 8 and 10 through the stop, one S to 254

Human (2026-10-28): "the 8 and 10 should go through the stop marker and
continue with an s curve sort of thing to the 254 hub". 252 se / 254 nw
share corridor 665 (both "no room past its disk edge"), so `pair_s`
likely skips or cannot place it. Check why first.

## Phase 1: no disk, zips as today

- [x] 1. pre_nocut baseline saved; existing panels unchanged.
- [x] 2. `nocut.arms_inward`: non-zip arms start where the corridor
      leaves R + ring_run for good (last exit; first exit tangled 1079).
- [x] 3. nocut_paths: `NoCut(Built)` (reach, Q1 angles pinned).
- [x] 4. nocut_map: build_map, stop circles only, `circle` issue.
- [x] 5. Registered, docstrings, docs.
- [x] 6. Human looked: last exit "much better"; phase 2 agreed as below.

## Phase 2: one item at a time, in this order

Each: `check --diff a1_cut` (nocut after A1), then the human looks at the
hubs listed, by id.

- [x] 7. Spokes. Re-aim at the core: dropped. Traced street inside the
      disk (`Skeleton.inner`, nocut `streets`): kept; the human found 256
      better. Cubic 53 -> 54: the spoke was not the cause.

### A. Bugs and invariants first (no style change)

- [x] A1. No lane leaves its arm inside R + ring_run: issue `cut` (26 ->
      0). Causes: last exit on the centerline, not each lane's offset; an
      arm starting at a zip fork (818 sw, a dissolved zip) got s 0; zip
      forks sit at the skeleton disk's r, inside R + ring_run (818 nw,
      863, 928). Fix: last exit per lane, for every arm, zips included.
      An arm with no corridor past R + ring_run fails its hub: 37 / 784
      (zones overlap) and 917 / 952 (917's fork inside 952's zone).
- [ ] A1b. 917 / 952 still fail (37 / 784 fixed by A3). The human: "ideally
      two small hubs; we need a good way to deal with those little tails;
      the stop should simply be at the hub, it comes in from the right and
      goes out the top". 952's e / ne are 917's zip branches ending at
      fork 1336, 52 m from 952's core, inside its zone. Look at the hub
      pair first (routes 39, 505), then bring a general rule for a short
      "tail" between two hubs, measured, before code.
- [ ] A2. 818: A1 explains its cut ticks (sw at s 0 on its fork, nw's
      fork 17 m inside). Left: SL1-SL3, SLW on sw join entry 5 by a
      cubic; sw is 64 m long (it ends at 829's zip fork), so Q9 searches
      32 m. Human to look; then decide on a sketch scene, a smaller R,
      or dissolving 1273 (the "wave").
- [x] A3. Smaller R: nocut param `inner` (20 m), Q6 shrinks the inner
      fillets (corner 45) before R grows. R was set by them at 40 of 83
      hubs. Diff vs `a1_cut`: ring 177 -> 156, failed 4 -> 2 (37, 784
      back), room 1 -> 0; 818 R 72 -> 48. inner 30: same counts, 818 57.
      Not guaranteed for every pair: if two hubs' zones still overlap at
      the smallest R, they fail (rule to agree, e.g. merge).
- [x] A3b. Human looked with `inner` 20: 818 no better, 37 / 784 still
      broken. R is not the cause at either.
- [x] A4b. (jump 250 written to params.json for the human's look) 818 root cause (2026-10-28): route 4's shapes cut diagonally
      20-30 m off the skeleton, so p:4:0:1 and p:4:1:1 have 100-200 m
      unmatched gaps (> match.jump 150); extraction sees single visits on
      ne and n and ends them in the hub (the loops). `--set match.jump=250`:
      links sw-e, nw-e, ne-n, ne-sw, no hub ends, loops gone. Bbox: crossing
      78 -> 63, hub 81 -> 74, nocut ring 156 -> 173, circle 13 -> 16,
      overlap 13 -> 16 (new 89/880, 767/800, 856/880). Human to decide.
      Human: `inner` 20 kept (smaller hubs better if nothing breaks).
- [ ] A4. 818: still bad after A1 and A3. Left issue: SL1-SL3, SLW on
      sw join entry 5 by a cubic; sw's arm is 64 m (ends at 829's zip
      fork 1285), so Q9 searches 32 m. Ask the human what looks wrong,
      then decide: a sketch scene (`sketch`, like `sketch_jfk.py`) to
      learn the wanted hub, dissolving 1273 (a zip of one arm, degree-2
      like) into one smooth path (the "wave"), or Q9 reaching past the
      arm (C).
- [ ] A5. 37 / 784: neighbors 132 m apart on one corridor; with `inner`
      20 both draw (zones 60 + 60) but look broken. Ask the human what is
      wrong; likely the same as B1 (two hub hand-offs on a short
      corridor) or a rule for hubs whose zones nearly touch (merge into
      one hub?).
      Human (2026-10-28): between 37 and 784 one perfect S-curve, from one
      stop circle to the other, tangent to both hubs' entry angles. Today
      each hub cuts at R + ring_run (60 + 60 of 132 m), leaving a ~12 m
      capped stub between two Q9 S's. Same rule as B1.
      Done in code: `pair_s` (params pair_run 5, pair_max 1000 = every
      pair, per the human). With jump 250: 73 drawn, 8 skipped (cubic 2,
      not through 2, order 3, two entries 1); pair_max 50 / 100 / 200 /
      400 draws 5 / 10 / 20 / 48. Long pairs lose their street shape and
      their stops. Human to look: 37 / 784, 267 / 268, 889 / 850,
      1110 / 215, then a long pair; pick pair_max.

### B. One soft S between neighbor hubs

- [ ] B1. 267 to 268, 889 to 850, 1110 to 215: the junctions look right, but the corridor between them
      squiggles. Most likely each hub's Q9 hand-off makes its own S onto
      its entry, and the lanes between follow the track's fillets (the
      old disk-edge bends). Confirm first. Measure: a `squiggle` issue (a
      lane stretch between two hub cuts whose heading turns both ways by
      more than N deg).
      Rule: between two hub cuts, draw one soft S (arc-line-arc, largest
      radius that fits, as Q9's block) from one hub path's end to the
      other's, unless there is room to land on the track and leave it
      again (both S's fit with a straight between). Ask the human for the
      look before coding.

### C. Softer approaches (design with the human before code)

Idea from the human: an "analog" push, so lines approach softly. Maybe lay
the lines with clear paths first (through pairs, straight runs), then let
the sharper-turning lines adapt and land onto them. Keep it simple: fewer
rules beat stop accuracy. Bring 1-2 options (e.g. order lines by turn and
let later lines join earlier bundles; or the taut-string idea from the JFK
sketch, step 6) with a measure each, and pick with the human.

- [ ] C1. 928: it needs a bit more reach so lines approach the
      right way. Wanted: 39 and 9 enter 45 deg north from the west arm
      (501 / 504 / 505), then split toward their exit arms inside.
      After A1 (human): "slightly fixed, but still a fairly sharp and
      unnatural bend; prefer a continuous curve from 85 (skeleton node,
      216 m out, where 39 / 9 come in on edge 1341), or close to it; a
      different entry is ok, maybe better". Found: nw (39, 9) is zipped
      with w, so it must take w's entry; after A1 its arm has 27 m left,
      so Q9 searches 13 m (half the arm) and bends 50 deg off radial
      sharply. R 112 is set by bundle gaps, not fillets (A3 leaves it).
      Options to bring: let a zip branch take its own entry when its
      heading is 45 deg off the trunk's; let Q9 start back at the last
      corridor node (85) with one arc of the largest radius that fits.
- [ ] C2. (see E1b) 1160: the junction may be too small, or small self
      loops need removing. 17 should not have its west bit. 16 should go
      through the west stop and branch south and east, not loop round to
      the top and exit west. The rest is fine. This may be extraction
      (E1-E4, routes' paths through the hub), not layout: check first.

### D. Later / open

- [ ] D1. 256 (JFK): better but still broken. `sketch` shows
      roughly how it should look; the loop does not matter. Question for
      the human: should 256 be a hub at all?
- [ ] D2. 20: looks ok. Should it be a junction? Left for later.
- [ ] 8. Zip as one arm (E1 variant in nocut only). The trunk is the arm,
      its fork drawn as a corridor fork (`geom.classify`, `set_cuts`,
      `link_segs` via `Built`); a link between two branches turns at the
      fork. 37 of 47 forks lie outside R + ring_run. Expect: a normal fork
      on the street, one bundle into the ring, no braiding. Targets (14
      ribbon, 8 cubic, ~19 "on one entry"): 863 worst,
      928, 1135, 1046, 790,
      767, 256, 1129, 739,
      829, 889, 898, 961,
      1018.
- [ ] 9. Passing corridors: decide with the human first, either the hub takes the
      bundle through its entries or the ring makes room beside it.
      Targets (13 circle): 800 (4, 92, 93 up to 36 m in),
      282 (15, 17, 19), 856, 811,
      971.
- [ ] 10. Lift Q6's disk cap (`hub.r - ring_run` in `ring_layout`) in
      nocut. Expect: the ring grows until inner turns fit. Targets (6
      "nothing fits"): 37, 179, 216,
      971, 1177, 1208.

Not in phase 2: Q9 cubics on real street (37, 215, 219, 252, 254, 268,
784, 850, 952, 971, 1072, 1129, 1177), and the inner ring's 43 "45 deg
joined inside" / 49 "inner arc capped" (same with or without the cut).

# Current plan: hand-draw the JFK area (hubs 242, 1100)

Read `sandbox/maps/docs/README.md` first, then `hubs/intentions.md`,
`hubs/hand.md`, `stages/rings.md`.

Goal: draw hubs 242 and 1100 and the loop between them by hand, as strings
around pegs, with no disk and no stop circle (intentions suspended for this
drawing only, agreed 2026-10-26). Log each decision and why. Then see which
decisions a "pull the strings tight" model makes by itself, as input to a
junction model leaning on the skeleton instead of disks.

Area: routes 8, 16. Skeleton hubs 242 (1166, 2524) and 1100 (1225, 2702),
187 m apart, joined by edge 1101 (201 m) and edge 1324 via 1100's zip fork
1322; zip forks 1322 (w, n2) and 1326 (se, sw). Cut ~150 m past each outer
arm. Ring model on `main` 2026-10-26: h242 5 ring issues (45 deg pair
joined inside, bends 5-25 m outside the disk, inner arc capped to 13 m),
h1100 5 (three 45 deg pairs, s bends 20 m outside, n2 ribbon does not fit)
and frozen (`cycle`).

## Model (to agree before code)

- Peg: a point in m, a side per string (the string wraps it left or right).
- String: one drawn line, from a boundary end to a boundary end, through
  its pegs in order: straights tangent to the pegs, each wrap an arc of
  radius corner + width / 2 + k x pitch, k = rank from the inside among
  strings wrapping that peg (concentric, as R7 / R8). `draw.track` with
  per-vertex radii already does this for one string.
- Strings on the same stretch lie at pitch, in slot order.
- Boundary ends: where the corridors' lanes (ring_map) cross the area
  boundary, so nothing outside changes.
- Stops: beads, the real stop projected onto its string; a stop shared by
  8 and 16 is one bar across both.

## Steps

- [x] 1. Look: the area in ring_map, raw shapes and skeleton panels; write
      down what each route does (streets, loops, trips) in
      `docs/hubs/jfk.md`. No drawing yet.
- [x] 2. (agent's best guesses, `jfk.md` Model; human to confirm) Agree the peg / string model above with the human (or change it).
- [x] 3. `sketch.py`: `Peg`, `String`, `Sketch` data and a drawer on
      `draw.track` / `draw.lane`; the scene `JFK` as data in its own
      module. Drawn as a new stage `sketch` after ring_map (inputs raw,
      style, ring_map) at real coordinates, real shapes faint, so it
      overlays ring_map in the shared view. Docstring, params, map key per
      `rules.md`.
- [x] 4. (agent's guesses D1-D9, human to review) Hand-draw, one decision at a time with the human: per peg, which
      strings wrap it on which side and why; log each in `hubs/jfk.md`
      (decision, alternative, reason).
- [x] 5. Classify the decisions: which "pull tight" explains (shortest
      path in the corridor tube, keeping the route's side of every
      obstacle), which it does not (stop placement, nesting order, 45 deg
      snapping, ...). One line each in `hubs/jfk.md`.
- [ ] 6. Pick with the human: try an automatic taut string on this area
      (homotopic shortest path inside the skeleton mask, e.g. skimage
      `graph.MCP` on the mask then simplify, or a funnel over a shapely
      buffer), or take the findings back to the ring model.

## Verification

- `uv run --group sandbox python -m sandbox.maps.check --diff main`: only
  the new `sketch` stage differs.
- The human checks `sketch` against ring_map at the JFK area on desktop.
- `uv run pytest`, `uv run ruff check sandbox/maps`

# Side fix: match bridges unmatched gaps (node 1423)

- [x] `match.jump` (150 m): unmatched samples skipped, run goes on from
      the last matched sample; docs, params.json, backlog entry removed.
- [x] 1423: 10 and 16 now cover 1426 / 1424 / 1425 in full, 10 linked
      through.
- [ ] Human: check match / corridors at hub 1160 and ring_map overall;
      decide on order's conflicts (31 -> 67) and cycles (6 -> 13).

# Hub membership: passing lines (plan: alternatives to disk-overlap merging)

Hypothesis: hub membership is Euclidean (disk overlap), so routes that
touch no member junction are cut and relaid by the ring rules. Measure:
hub_arms `passer` issue, a route whose matched walk goes through a hub
(or its zip forks) but is not in the skeleton hub's `routes`.

- [x] 1. `passer` issue and stat in hub_arms; baseline count.
- [x] 2. (dropped, passer 28 -> 29) A: merge junctions only along a skeleton edge shorter than
      r_i + r_j; passer, overlap, swallow, cycle, hubs.
- [ ] 3. B: cap recenter growth at non-member nodes.
- [ ] 4. C: face-based membership, if A leaves clusters wrong.
- [ ] 5. D: passing lines cross the disk as corridors (ask first).
