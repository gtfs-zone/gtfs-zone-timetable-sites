# Stage skeleton

Raster of all pattern shapes, thinned to a graph, then junctions become
hubs. Params margin, res, brush, spur, bridge, split, straight (+ drawing line,
node). Inputs raw and style (hub radius uses style.corner and pitch).

## Steps

1. `grid`: raster = raw.bbox + `margin` (1000 m) at `res` m/px; shapes cut
   at its edge (whole routes reach ~29 x 27 km, too big at 2 m/px).
2. `rasterize`: brush = EDT of the 1 px drawn shapes <= brush / 2.
3. skimage `skeletonize`, `trace`: node = 8-connected group of non-2-
   neighbor px at its centroid; a ring with none gets a node (`loop`).
4. `prune` spurs under `spur`, in rounds.
5. `bridges`: neck rungs between two shapes passing within brush, removed,
   then spurs pruned again. A bridge: an edge between junctions under 5%
   covered by a shape within brush / 2 at heading within 30 deg, and no
   pattern passing both ends within bridge x its length.
6. `hubs` (5f, replaced junction merging): per junction a disk of radius
   style.corner + routes near it x pitch; overlapping disks merge into one
   hub (members, routes). Param `arm_r`: routes on the junction's widest
   arm (style.corner m out) instead, so two crossings 208 m apart (1102's
   207 / 211) stay two hubs. Edges inside a disk are removed; the rest become
   spokes from the hub center. `zip_arms`: hubs over 4 arms get zip forks
   at r (groups of at most 3 arms, nearest heading); a branch restarts at
   its first point past r within style.fork / 2 of the trunk, else at 2 r.
   Before zips, `merge_parallel`: two hubs joined by 2+ edges with under
   `split` between their disks keep only the shortest; a hub left under 3
   edges is dissolved (856 / 880's one-way pair, JFK's 256).
7. `refit` (param `straight`): thinning pulls a T's node about blob width
   / 8 into its stem; a node with two ends within straight of opposite
   moves onto their fitted line. Since hubs, it moves only ~2 zip forks:
   a candidate for removal (backlog).
8. Components other than the longest are `component` issues.

## Why

- Brush 35 then 24 (params.json): 75 left 19.5 km unmatched; lower brushes
  make neck rungs at every value, hence the bridge test.
- Inside a disk the skeleton is ignored: thinning merges up to 13
  junctions into one hub (South Station), so geometry there is noise.
- Panels: mask, skeleton, graph (rasters as PNG data URIs placed in m,
  pixelated). Disks and zip forks drawn in the graph panel.
