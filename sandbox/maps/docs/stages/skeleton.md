# Stage skeleton

Raster of all pattern shapes, thinned to a graph. Params margin, res,
brush, spur, bridge (+ drawing line, node). Input raw.

## Steps

1. `grid`: raster = raw.box (raw.bbox in m; graph_levels' region: its
   lines' bounds) + `margin` (1000 m) at `res` m/px; shapes cut
   at its edge (whole routes reach ~29 x 27 km, too big at 2 m/px).
2. `rasterize`: brush = EDT of the 1 px drawn shapes <= brush / 2.
3. skimage `skeletonize`, `trace`: node = 8-connected group of non-2-
   neighbor px at its centroid; a ring with none gets a node (`loop`).
4. `prune` spurs under `spur`, in rounds.
5. `bridges`: neck rungs between two shapes passing within brush, removed,
   then spurs pruned again. A bridge: an edge between junctions under 5%
   covered by a shape within brush / 2 at heading within 30 deg, and no
   pattern passing both ends within bridge x its length.
6. Components other than the longest are `component` issues.

## Why

- Brush 35 then 24 (params.json): 75 left 19.5 km unmatched; lower brushes
  make neck rungs at every value, hence the bridge test.
- Hubs (disks, zip forks, refit) were removed on 2026-10-31 with the
  main line: the graph stages contract junctions themselves
  (graph_contract).
- Thinning pulls a T's node about blob width / 8 into its stem (refit
  straightened it; gone with hubs).
- Panels: mask, skeleton, graph (rasters as PNG data URIs placed in m,
  pixelated).
