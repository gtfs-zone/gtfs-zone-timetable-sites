# JFK area (hubs 242, 1100): hand drawing log

Hand drawing of the JFK/UMass area as strings around pegs, no disk and
no stop circle (agreed 2026-10-26, this drawing only). Coordinates in m,
y down, `main` 2026-10-26. Streets from the basemap (OSM).

## Streets

- **The lens**: Old Colony Ave (west, x ~1160-1190) and Columbia Rd
  (east, x ~1196-1224) run side by side north-south, ~30 m apart, for
  ~150 m. They meet at the north end (a link road at (1175..1189, 2520),
  hub 242) and at the south end near Columbia Rd / Mt Vernon St (zip fork
  1322, hub 1100).
- **Columbia Rd west**: from the lens's south end west at y ~2680, over
  the Red Line and the Pulaski Skyway.
- **Kosciuszko Circle / Day Blvd**: east of the lens's south end, a loop
  (1259, 2683) to (1338, 2640..2725) back west on Mt Vernon St.
- **Mt Vernon St**: from the busway mouth (1202, 2703) southeast to
  Bayside (1460, 2830).
- **JFK/UMass busway loop**: in from Mt Vernon down a Morrissey Blvd
  service road (x ~1260-1282), round the bottom (y up to 2853), north up
  the busway (x ~1200-1210) to its mouth at (1202, 2703).

The skeleton raster ends at y = 2837, so the busway loop's bottom
(2841-2853) and Mt Vernon past (1501, 2836) are cut: nodes 255 (1195,
2830), 259 (1239, 2834), 261 (1501, 2836) are raster-edge ends.

## Routes (trips on the date)

- **8 eastbound** (37): Columbia Rd from the west, Kosciuszko Circle, the
  Day Blvd loop, Mt Vernon west, the service road into the busway loop,
  out the busway mouth, Mt Vernon east to Bayside. Never in the lens.
- **8 westbound** (38): Mt Vernon west, the busway loop, out the mouth,
  north up Old Colony Ave (west side of the lens), right at 242, south
  down Columbia Rd (east side), west on Columbia Rd. The lens is a one-way
  turnaround loop for 8.
- **16 to Bayside** (24, p:16:1:1): Old Colony Ave from the north through
  242, down the lens's west side, the Mt Vernon link to the service road,
  the busway loop, out the mouth, Mt Vernon east.
- **16 from Bayside** (25, p:16:0:2): Mt Vernon west, the busway loop,
  out the mouth, north up Old Colony Ave.
- **16 short turn** (11, p:16:0:3): from the north down Old Colony Ave,
  the busway loop, back north. Same streets as the two above.
- 16's other patterns (Forest Hills - Andrew, 129 trips) do not enter
  the area.

So Old Colony Ave between 242 and the south end carries 16 both ways and
8 northbound; Columbia Rd in the lens only 8 southbound; north of 242
only 16; Columbia Rd west only 8; Mt Vernon east and the busway loop
both routes, every trip, all one way round the loop.

## Stops

- **121 JFK/UMass**, on the busway (1211, 2781), snapped to edge 1108
  at s 87 (1203, 2784): every 8 and 16 trip, one shared stop.
- Boundary stops: 5203 Old Colony Ave @ Msgr O'Callaghan Way (1151,
  2343, 16, ~180 m north of 242); 51111 / 138 Mt Vernon St @ Bayside
  (1460, 2819 / 2842, both routes, on the raster edge).
- No stop in the lens or at Kosciuszko Circle.

## Skeleton and corridors

| edge | from - to | len m | slots (left facing a to b) | street |
|---|---|---|---|---|
| 1320 | 1318 - 242 | 997 | 16 | Old Colony Ave north |
| 1324 | 1322 - 242 | 140 | 16, 8 | lens west (Old Colony) |
| 1101 | 242 - 1100 | 201 | 8 | lens east (Columbia Rd) |
| 1323 | 1322 - 1113 | 400 | 8 | Columbia Rd west |
| 1325 | 1100 - 1322 | 67 | 16, 8 | zip trunk |
| 1329 | 1100 - 1326 | 67 | 8, 16 | zip trunk |
| 1327 | 1326 - 261 | 262 | 16, 8 | Mt Vernon east |
| 1328 | 1326 - 259 | 97 | 8, 16 | service road, busway loop in |
| 1108 | 1100 - 255 | 138 | 8, 16 | busway, loop out |

- Hub 242 (skeleton (1166, 2524), one junction, a fork in corridors):
  recentered to (1183, 2524), r 84. Arms n (1320), s2 (1324), s (1101).
  Links 16 s2-n (71), 8 s2-s (38).
- Hub 1100 ((1225, 2702), r 67, six junctions 245-251 merged): frozen on
  its skeleton disk (`cycle`). Arms n (1101), s (1108), zip w / n2 (fork
  1322), zip se / sw (fork 1326). The Day Blvd loop is a merged edge
  inside it (8 eastbound w to sw).
- The busway loop is two dead-end arms (s, sw) because the raster cuts
  its bottom; route_links joins them inside hub 1100 as links sw to s (16
  60, 8 75). The real loop is outside the disk, mostly below the raster.
- Ring issues (hub_paths): h242 5 (8's 45 deg pair joined inside, bends
  5-25 m outside the disk, 8's inner arc capped to 13 m); h1100 13
  (three 45 deg pairs, s bends 20 m outside, n2 and w ribbons do not
  fit, three cubic joins, three capped inner arcs, se and sw on one entry
  for both routes).

## Model (step 2, agent's best guesses, 2026-10-26, not yet agreed)

- Peg: a point; each wrap has a side and a rank k, radius corner + width
  / 2 + k x pitch (50 m, 61 m). Straights are the circles' common
  tangents, so concentric wraps stay at pitch.
- String: area end to area end, or a closed loop. Strings of one route
  that share a stretch wrap the same pegs at the same k and coincide
  there (one drawn line), so a route is a through string plus loops.
- Area end: the route's corridor lane 200 m out on the arm (240 m on Mt
  Vernon St, to include Bayside), left on an end circle tangent to the
  lane; routes at one end turn concentrically, on the side with the
  smaller largest turn.
- Beads: the stop's pair group, one bar across its routes' strings.
- Geometry is computed as tangents and arcs, not via `draw.track` (it
  takes vertices; the vertex of two tangents is at infinity on a 180
  deg wrap).

## Decisions

Code: `sketch_jfk.py` (data), stage `sketch` (`sketch.py`).

| # | Decision | Alternative | Reason |
|---|---|---|---|
| D1 | Busway block drawn as one loop round two pegs (top, bottom), clockwise, every trip's path | strings cut at the raster edge as ring_map | the loop holds the only stop and every trip runs it; the sketch is not bound to the raster |
| D2 | Lens turnaround (8 westbound, Old Colony Ave up, Columbia Rd down) dropped: 8 runs Columbia Rd to the loop | a hairpin round a peg in the lens | no stop in it; a 50 m wrap needs a 100 m wide lens (real 30 m) and its east leg lands on Kosciuszko Circle |
| D3 | Day Blvd loop (8 eastbound) dropped | a hairpin round a Kosciuszko peg (fits, 80 m real) | no stop in it, and once D2 drops 8's other turnaround both directions of 8 share the top |
| D4 | Hub 242 drawn as nothing: 16 straight down Old Colony Ave | - | with D2 only 16 passes it |
| D5 | Each route = a through string along the loop's top plus a closed loop sharing its top arc | per-direction strings that would also overlap | one line per route per stretch, as corridors |
| D6 | 8 inside (k 0) on the loop and the top, 16 outside (k 1) | 16 inside | E arm lanes are 16 left (north), 8 right; turning right onto Mt Vernon puts the inner route on the right, so 8 inside needs no swap |
| D7 | 16 joins the top round peg old_colony (left turn, 81 deg) north of 8 | 16 joins south of 8 | joining from the north side keeps 16 outside 8 without crossing 8's through line |
| D8 | Accept two 8 / 16 crossings, where each split leaves the top: (1219, 2711), (1303, 2738) | - | a bundle where both routes both loop and go straight must cross once per split (topological minimum) |
| D9 | JFK/UMass one bar on the loop's west side (busway); Bayside and Old Colony @ O'Callaghan beads on the arms | - | as drawn, 13 / 5 / 16 m from the stops |

Result on `main` 2026-10-26 (stats): 4 strings, 3 pegs, 3 beads, max
bead shift 15.9 m, max turn 180 deg (the loop ends), end turns 1-16 deg,
strings 15-18 m from the real shapes on average, 36 m at most (the
loop's east side, 1298 / 1309 vs the service road 1258-1282).

## Pull tight or not (step 5)

"Pull tight": shortest path in the corridor tube, keeping the route's
side of every obstacle (stops, other lines).

| # | Explained by pull tight? |
|---|---|
| D1 | no: the loop holds a stop on one side only; pull tight shrinks it onto the stop, the loop shape is the 50 m radius |
| D2, D3, D4 | yes: loops round nothing collapse; the lens and Day Blvd loops enclose no stop and no line |
| D5 | yes, once strings of a route that share a stretch are merged |
| D6 | no: nesting order, read off the arm's lane order (R7 / R8 rank) |
| D7 | no: which side 16 joins is the nesting choice again |
| D8 | yes as a count (topological), no as a place or angle |
| D9 | no: stop placement (project and bar) |

So pull tight decides which loops survive (D2-D4); radius, nesting and
side (D1, D6, D7) come from the ranks, as in the ring model.

## Bbox extended south (2026-10-26)

raw.bbox south 42.329 to 42.312. The frame center moved, so every
coordinate above is about 946 m too far down: subtract 946 from y (x is
unchanged to 1 m). `sketch_jfk.py` is converted.

- **Raster**: now reaches y 3782, so nothing in the area is cut; the
  busway loop is whole (real: busway x ~1200-1205 from the mouth (1202,
  1757) down to 1902, bottom at y ~1907, service road x 1258-1282).
- **Route 41** (26 + 25 trips) enters, and ends at JFK/UMass. To JFK it
  runs 8 eastbound's streets (Columbia Rd, the Day Blvd loop, the service
  road, the loop to the stop); from JFK 8 westbound's (busway mouth, the
  lens turnaround, Columbia Rd west). It never reaches Mt Vernon east.
- **Skeleton**: hub 1177 ((1231, 1762), r 78, junctions 257-262 merged,
  was 1100) swallows the whole busway loop (merged edges); hub 256 ((1166,
  1576), was 242). Corridors: 1425 Old Colony Ave north (16), 1178 / 1187
  the lens sides, 1193 Columbia Rd west (16, 8, 41; 16 is a disk artifact,
  `hub` issue "16 stays inside the disk on 1193"), 1186 Mt Vernon east
  (16, 8, 1032 m). There is no service road or busway corridor.
- **Ends**: n 1425 b at 197 m, w 1193 a at 270 m, e 1186 a at 293 m: the
  old points on the ground, the new corridors start at hub 1177's center.
- **Beads**: 138 / 51111 (Bayside) are one pair group; the stage now
  draws one bar per group (it drew one per stop once both snapped).

## Narrow loop and 41 (2026-10-26, agreed: 41 as option a, loop narrower)

| # | Decision | Alternative | Reason |
|---|---|---|---|
| D10 | The loop follows the real loop's four corners (8's shape simplified at 12 m, the mouth's two vertices met at (1187, 1749)), each a peg on its bisector, rounded at `loop_r` 24 m for the middle line | two pegs top and bottom (the old oval, 100 / 122 m wide against 80 m real) | follow the shape, soften the turns; drawn x 1180-1293 against real 1190-1282 |
| D11 | Middle rank (41) on the street, 8 inside it, 16 outside | 8 on the street | centers the bundle on the real loop |
| D12 | `loop_r` capped where an edge cannot hold both arcs; corners whose arcs meet share one circle | fixed radius | the mouth to Mt Vernon edge (86 m) holds at most 36 m; past that the top is one arc and no straight is left for the through strings |
| D13 | 41: a string from Columbia Rd ending where it reaches the loop at nw (k 1) plus a closed loop (option a) | one string out and back (two 41 lines on Columbia Rd) | one line per route per stretch (D5) |
| D14 | Ranks on the loop 8 (0), 41 (1), 16 (2) | 41 inside 8 | on Columbia Rd west 41 is north of 8, the outside of the right turn onto the loop's top, so no crossing at w |
| D15 | At an end, a route the shared turn side would wrap past 180 deg turns the other way | one side per end | 16 sits two ranks out from 8 on the top but one lane apart at e: their strings converge, so 16 needs a 2 deg left turn where 8 turns right |

Crossings: 8's through string is innermost on the top, so it crosses the
41 and 16 loops where it joins the top and again where it leaves (4);
41's join crosses the 16 loop (1). Under `loop_r` ~20 the old_colony
peg (hand placed, r 50) overlaps nw's outer circle and the stage fails.

## Open (for the human)

- D2 / D3: drop the turnarounds, or keep D3 (it fits at 50 m)?
- D6: 8 inside on the loop. The corridors' own orders disagree (service
  road 8 east, busway 8 east), i.e. they put a crossing in the loop.
- Step 6: an automatic taut string, or take this to the ring model.
