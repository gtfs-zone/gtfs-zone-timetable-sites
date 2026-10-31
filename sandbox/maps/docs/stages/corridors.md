# Stage corridors

Each skeleton edge with routes is a corridor: its track, slots, links and
junction kinds, untrimmed. Params tol (+ mark). Inputs raw, order, style.

- Track: the edge simplified by `tol`, filleted at style.corner + bundle /
  2. Slots from `Ordered.order`, pitch apart around the centerline plus
  its base. One-way legs are normal lines.
- Links (`route_links`): each walk stepping from one edge to another at a
  node links the route across it; both directions merge; trips summed
  over distinct patterns. A route's line is the union of its patterns'
  paths and ends only at a dead end of it: a route whose merged coverage
  reaches exactly two corridor ends of a node within skeleton.brush / 2 is
  linked across it even with no walk stepping between them (the 43's Park
  St loop at node 46).
- Junction kinds by `geom.classify` (style's rules): more than 4 ends,
  a through pair under 90 deg or a crossing's other ends on one side are a
  `junction` issue and the node is `other`. Since hubs every real junction
  is inside a disk, so kinds mostly matter at zip forks and for tips.
- Bases (`geom.bases`): corridors chained by through pairs; the one with
  most routes is centered, the next ones get the base keeping through
  routes' offset. Disagreements keep the busiest route's (`offset`).
- Route spans: matched s scaled by track / edge length; drawn as lanes in
  route colors. Capped corners: one `corner` issue per corridor.
- This stage is the "outside" of every hub: the hub stages never move it
  (`hubs/intentions.md`), except a zip branch's stub from its fork.
