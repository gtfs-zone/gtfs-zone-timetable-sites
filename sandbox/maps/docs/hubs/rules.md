# Ring hub rules

From skeleton hub to drawn ring hub, all automated. Code: E in
`extract.py`, F in `hub.py` (`ring_hub`), Q1-Q6 in `ring.py`, Q5-Q10
drawing in `ring_draw.py`. Evidence columns name the hub that showed it
(logs: `761.md`, `1056.md`, `861.md`).

## Extraction and frame

| # | Rule | Evidence |
|---|---|---|
| E1 | Arms: corridors at the hub, and the branches of its zip forks, cut at r | 861: 7 arms, 2 zips |
| E2 | A route is on a spoke arm only if a matched piece of it gets past r there. A match gap from within `corner` past r on one edge to within it on another went through the hub: its ends are no visit | 501, 504 off sw at 861 (36 m Viterbi detour in the disk); 9 off sw |
| E3 | Links: arms a pattern visits one after another, counting only visits past r (two branches of one zip in a row are a link too); a lane no link leaves whose walk on the arm stays over `corner` past the disk edge reaches the arm only from beyond and is dropped; a walk that starts or ends inside the disk while its first or last stop lies past r + `corner` and the shape reaches that stop goes on off the skeleton, so that visit counts as leaving; a terminal loop (first stop within r + `corner`, leaving on one arm, last stop there, arriving on another 45 deg or more apart, no link on either) is linked through; any other lane no link leaves ends in the hub | 501, 504 w -> ne2 at 861; 39 off e (reaches Back Bay from e's far end); 43 s -> ne at 46; 504 sw2 -> nw at 829 (its terminal 280 m out, off the skeleton) |
| E4 | An arm left with no lines is dropped, a zip of one arm with it. A link onto an arm where the route has no lane left goes with the lane, so the line ends in the hub | 861 se; 984: 9 se -> n; 722: 4 n -> sw |
| F1 | Axis: min-max arm bend on a 45 deg grid (entries are 45 deg apart) | 861: 9.8 deg |
| F2 | Center: least squares of each bundle's center rail through its entry (R2 with R4, R5, R9 at the first zip keep choice that fits). Arms may share a core direction; R5 matches every other bundle of an orientation to the main one; all arms on one orientation: the point nearest the disk center along it | 861: 43 m from the skeleton disk center; hub_arms moves the disk onto it |
| F3 | Zip branches: R9's shift, so a zip's branches leave its fork as one trunk. A branch keeping no line is shifted to where its lines run on the trunk | 861 ne2 +1, e -1.5; 663 nw2, 750 n, 906 se, 939 e |

## Ring layout

| # | Rule | Evidence (761 South Station unless named) |
|---|---|---|
| Q1 | Entry: each arm takes the nearest of axis + 45 k by the angle from the core center of its point 60 m out along its track (its start can lie past a core near the disk edge); arms on one entry form its bundle. An arm alone on its entry may take the free neighbor its angle leans toward: fewest links on neighboring (45 deg) or one entry, then fewest moves, then least angle error | ne, se 0; nw 3; w 4; sw, sw2 5; 194: core 65 m out, nw on 3 not se's 7 |
| Q2 | Topology from the links: b None ends in the hub (several arms ending: a Y) | busway and SL4 end |
| Q3 | Order looking in: arms by angle from the entry (most clockwise on the left), each in its own slot order; a line already placed by another arm, or ending at another entry, joins by a connector. A line is left out of an arm's block only when its lane on that arm ends in the hub | 0: 11, 7, sl2, sl3, sl1, 4, slw; 699: 450 |
| Q4 | Stops: each stopping line picks one entry; fewest lines through bars, then shortest transfer span (360 less the widest gap), then fewest bars, then ending lines on their straightest arm; `stop_at` overrides | 0: busway + 7; 5: 501, 504, 505, SL4 |
| Q5 | Lanes a pitch apart, the bar's middle on the entry's radial: a chord with its outer lines' centers on the circle | |
| Q6 | Radius: from `ring_min` up 1 m at a time until neighboring bundles fit their 45 deg x gap at R and every inner fillet fits; a bundle's facing lanes whose lines run to the neighbor's entry need no gap | 84 m; 839: 501 / 504 / 505 nw -> w, R 110 -> 43 |
| Q7 | Transfers: consecutive bars joined by arcs of the circle from their facing outer lines, skipping the widest gap | 5 to 0 via 270 |
| Q8 | Inner: radial in, one fillet ranked from the inside of the turn (`joint_radius`), radial out; opposite entries straight or an S at the largest radius that fits (`joint_radius(0)` down to `swap_r`); 45 deg pairs raise `ring` (open) | 861: 39 ne -> sw S at 50 m |
| Q9a | Outer, block: an arm's own lines on one center track. If no other arm's line lies where it moves sideways: arc-line-arc onto the entry's radial `ring_run` outside the bar, not swinging past another block's lanes on the entry. Otherwise a ribbon (Q9c). Starts where it first fits from the disk edge out in 5 m steps, at the largest radius that fits; outside the disk is a `ring` issue unless the arm is in a zip. A block whose arm lanes are not a pitch apart closes up as a ribbon of repeats | ne, se arc-line-arc 5 / 25 m out; sw ribbon |
| Q9b | Outer, repeats: a line a zipped partner already brings onto the entry crosses in by a ribbon, or one `joint_radius(0)` turn if already on its lane at the edge; a line from an arm on another entry joins by its own connector | sw2 504, 501 ribbon; 505 turn; w SL4 connector |
| Q9c | Ribbon: at the disk edge (or as near as fits) one concentric turn onto a diagonal `swap` deg off the radial, inner lane at `swap_r`; back onto the radial at `swap_r`, at least `ring_run` outside the bar. Lines cross each other's straights as X's | |
| Q10 | z-order: stopping lines over non-stopping, then more trips; one order per hub (no cycles) | 501, 504, 505 over 11 |

## Found while building

- Q3 cannot sort by turn: the arm's slot order is fixed outside the disk;
  reordering would need crossings in the outer zone.
- Arms leave the disk off their radial, so the outer zone needs an S, not
  one bend. One bend per arm failed (a parallel spare lane meets its
  radial far out: sw2 needed a 256 m disk).
- Zip arms start at one fork heading apart; a branch going the other way
  has to start bending outside the disk.
- z-order chosen per crossing made cycles; one order per hub does not.
- Overlap measure: two centers within a width over a stretch. A clean X is
  20-30 m; 45 m and up reads as one line covering another.
- Ring S's and connectors take the largest radius that fits, not
  `draw.connector`'s pick (it ranks extra turn in 15 deg steps first: a
  17 m S beat a 50 m one).
- Bee-lining (open): every far bend in the ring scenes comes from an arm's
  lanes arriving to the side of its entry's lanes at the disk edge,
  crossed by an S outside the ring (prudential w zip 10.5 m, sw 56 m;
  melnea s 43-54 m).
- No param fixes a 7-line bundle S-curving onto a disk-centered core in
  48 m (it needs ~120): moving the center does (F2).
