# Stages levels and graph_levels

Zoom levels as separate panels side by side, one per level, same data:
region, metro and city. Services are long-distance or local by what they
do (stop spacing), never by route_type. Full calculations: the
`levels.py` and `graph_levels.py` docstrings. The task in progress is in
`/CURRENT_PLAN.md`.

## Look (agreed with the human, 2026-10-31)

| Level | Long-distance | Local |
|---|---|---|
| region | full, its stops | thin, no stops; hidden only if useless |
| metro | full, its stops | thin, transfer marks only |
| city | full, its stops | full, its stops (graph_layout's map) |

- Classes differ by width and stops shown only, same colors and casing.
- One feed at a time; nothing hidden except where a class would only be
  a blur of lines.
- Zoomed out, every m param is x the level's k, so widths keep their
  size on screen: the hand scene's `levels.scale` per step out (x scale
  at metro, x scale^2 at region), graph_levels' k from stop spacing.

## levels (hand scene)

- `scene.LEVELS`, long-distance lines hand-set (`levels.LONG`).
- Local lines `thin` wide in their own slot, `thin_gap` further from each
  neighbor than the pitch (Built's `gaps`); markers ring `border` x
  `thin_border`.
- metro: a local marker where a long-distance line also stops, with a
  transfer link (gradient, center to center, under the markers) to the
  nearest long-distance marker or slot end. Transfers skip local lines.
- Termini: one shared cap per run of neighbors at pitch and one width.

## graph_levels (the feed)

- Full per level by trip-weighted mean stop spacing against the median
  over the routes: region from `long` (5) x, metro from `metro` (2.4) x
  (the region lines too). MBTA rail + bus, default bbox: region the 12
  commuter rail lines; metro those plus rapid transit and the express
  buses (Red to Blue, 9 lines); Green B, C, E thin at both.
- Scale per level: k = the median spacing of the level's own band (metro:
  `metro` to `long` x, region: `long` x and up) / the median, replacing
  `levels.scale` (kept as the fallback for an empty band, and by the
  hand scene). Default bbox: metro 2.9, region 15.7 (was 2 and 4).
- Full lines at region: the whole of each line, not just the bbox. A Raw
  with only those routes, box their bounds (`Raw.box`); pairs to
  graph_corr run again on it at their params x k (`Stage.reads` gives
  graph_levels those stages' params), then graph_layout's rounds. Rail +
  bus, k 15.7: 101 x 135 km, raster 4201 x 5305 px, skeleton 3.7 s, match
  0.9 s, 30 corridors, 2 rounds, move max 1.2 km, room 2 (2026-11-02).
  The north and south side lines are apart (skeleton `component`).
- Full lines at metro: graph_contract's graph with only the level's full
  routes (`graph.only`), folded into corridors, then graph_layout's rounds
  at the level's scaled params.
- Thin line: graph_layout's city corridors with only the local routes,
  merged by graph_style into one grey line (`graph_style.LOCAL`), `thin`
  wide, no markers, no transfers; drawn under the full lines.
- The two drawings are independent: where a full line was moved the thin
  one does not follow.

## Open

- A thin line alongside a full one is hidden under it (outside the
  bundle, not in a slot, is the idea).
- Thin markers and transfer links on the feed (metro), dropped when the
  drawings were split.
- Every corridor may need a max N lanes; a wider bbox is the test bed.
- Region past the bbox has no basemap (extracted around raw.bbox) and
  shares the other panels' view; zoom out to see it.
