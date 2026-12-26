# gtfs-zone-timetable-sites

[![CI](https://img.shields.io/github/actions/workflow/status/gtfs-zone/gtfs-zone-timetable-sites/check.yml?branch=main&label=CI)](https://github.com/gtfs-zone/gtfs-zone-timetable-sites/actions/workflows/check.yml?query=branch%3Amain) [![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)](LICENSE.txt) [![globe.gtfs.zone](https://img.shields.io/website?url=https%3A%2F%2Fglobe.gtfs.zone&label=globe.gtfs.zone)](https://globe.gtfs.zone) [![Container image](https://img.shields.io/badge/image-ghcr.io-blue?logo=docker&logoColor=white)](https://github.com/gtfs-zone/gtfs-zone-timetable-sites/pkgs/container/gtfs-zone-timetable-sites)

Timetable websites generated from GTFS, served at
[globe.gtfs.zone](https://globe.gtfs.zone). One site per agency, listed in
`sites.yaml` or taken from the gtfs.zone feed catalog: a feed page with every
route's printed-style timetables per direction and service day, and a system
map. A Dagster pipeline turns each feed into site data in a bucket; a second
Dagster code location built from `web/` (Astro) renders every page from that
data into the website bucket whenever the data or the frontend changes.
Maps use MapLibre GL JS and OpenFreeMap tiles, loaded from their CDNs when a
map scrolls into view, and show live vehicles when the catalog feed has a
working vehicle positions URL. With a working trip updates URL, timetables
show predicted times for running trips, from each route's `live.json`
(fetched once the timetable is on screen). Realtime feeds are fetched through
the cors.gtfs.zone proxy, as rt-viewer does, except rt.gtfs.zone.

The home page has an agency search (uFuzzy) and a globe of every site's
routes; each country page has a map of its regions colored by agency count
and groups its agencies by the region holding each feed's stops.

## Running Locally

```bash
uv sync
uv run timetable-sites data --zip feed.zip                   # a zip's site data into dist/_data/v<DATA_SCHEMA>/<slug>/
uv run timetable-sites data --site columbia-county --cache .cache/feeds   # a site's data and lines with its catalog entry
uv run timetable-sites routes                                # tile dist/_lines/ for the globe under dist/_data/v<DATA_SCHEMA>/globe/, named in globe.json (needs tippecanoe)
```

`data --site` resolves a site's `feed:` id to its download URL through
`data.gtfs.zone/feeds.json`, or uses the site's `url:` directly. With
`--cache`, feeds.json and the slugs and aliases assigned to catalog feeds are
kept there too.

### The pages (`web/`)

Astro pages rendered from site data (`docs/frontend-rewrite.md`) by the UI
step, a Dagster code location of its own (`web/pipeline/`,
[ADR 0001](docs/adr/0001-pages-rendered-by-a-ui-step.md)), into the website
bucket served at globe.gtfs.zone ([docs/deploy.md](docs/deploy.md)). It needs
Node 24. Pages read `_data/v<DATA_SCHEMA>/` through `web/src/data.ts`: over
HTTP from `DATA_ORIGIN` when set, else from `web/.data/` (or `DATA_DIR`), which
holds what is under that prefix: `root.json` for the root and country pages,
`sources.json` for the sources page, `redirects.json` for old slugs,
`pages.json` for the list of pages and the sitemap, and `<slug>/` per site (its
fares pages from `fares.json`). In the browser pages ask for data at
`/_data/v<DATA_SCHEMA>/` on their own origin.

`pnpm build` makes the render build (`render/integration.mjs`): Astro's server
output with an entry (`src/render/entry.ts`) that renders one page per call in
the calling process, and `dist/build.json`, the build's hash. `render/run.ts`
plans a run against the last manifest (`src/render/plan.ts`: every page of
pages.json, the sources and error pages and old slugs' redirect pages, each
rendered again only when the build or something it read changed), renders on
processes with a heap and a time cap each (`render/pool.ts`; a page
over either is skipped and reported) and leaves the changed pages, sitemaps,
robots.txt, the IndexNow key file, the new manifest and a report under
`--out`. The Dagster asset `site_pages` (`web/pipeline/`) runs it and uploads
the result: hashed assets first, then pages, then the rest, removals and the
manifest.

| Variable | Default | |
|---|---|---|
| `DATA_ORIGIN` | unset | where the renderer reads data: an origin serving `_data/v<N>/`; unset reads `DATA_DIR` |
| `DATA_HOST` | unset | Host header for a plain-HTTP `DATA_ORIGIN`: Garage's website endpoint reached by its service name |
| `DATA_DIR` | `web/.data` | site data on disk, without `DATA_ORIGIN` |
| `DATA_PUBLIC_BASE` | `/` | where pages send the browser for data (an origin or path ending in `/`) |
| `DATA_CACHE_MB` | `64` | bound on the data documents each render process keeps (their response bytes) |
| `INDEXNOW_KEY` | the pipeline's default | the IndexNow key written at `/<key>.txt`; set it the same as the pipeline's |
| `PAGES_WORKERS` | `4` | render processes |
| `PAGES_WORKER_HEAP_MB` | `1024` | heap cap per render process |
| `PAGES_PAGE_TIMEOUT` | `300` | seconds a page may take |
| `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` | `S3_BUCKET` `globe.gtfs.zone`, `S3_REGION` `garage` | the website bucket `site_pages` writes |
| `PAGES_PREFIX` | unset | key prefix for everything `site_pages` writes |
| `PAGES_WEB_DIR` | `web/` | where `site_pages` finds `dist/` and `render/` |
| `PAGES_OUTPUT` | `render` | at build time: `server` builds the page server below, `static` every page into `web/dist/` |

```bash
pnpm install
pnpm --filter gtfs-zone-timetable-sites-web build                        # the render build into web/dist/, assets in _app/
pnpm --filter gtfs-zone-timetable-sites-web preview:pages mbta greyhound # those feeds and the site-wide pages from live data, served on :4322
pnpm --filter gtfs-zone-timetable-sites-web pull-data mbta               # root.json and a site's data from globe.gtfs.zone/_data/v<N>/ into web/.data
pnpm --filter gtfs-zone-timetable-sites-web render --out /tmp/pages --only mbta   # a run's objects, manifest and report
pnpm --filter gtfs-zone-timetable-sites-web dev                          # dev server with hot reload
pnpm --filter gtfs-zone-timetable-sites-web check                        # types and tests
(cd web/pipeline && uv run pytest)                                       # the code location's tests
pnpm run check:js                                                        # typecheck schema/site-data.ts
```

The build warns that `getStaticPaths()` is ignored in each dynamic page: those
are for `PAGES_OUTPUT=static`.

The page server (`PAGES_OUTPUT=server`, `@astrojs/node`, `src/server/`'s proxy,
page caches and prewarm, wired in `src/middleware.ts`) stays until
globe.gtfs.zone is served from the bucket; the render build turns its
middleware off. Its settings were `DATA_MAX_AGE`, `PAGE_CACHE_MB`,
`PAGE_CACHE_DIR`, `PAGE_CACHE_DISK_MB`, `PAGE_PREWARM`, `INDEXNOW_KEY`,
`HOST` and `PORT`.

### Page text

UI strings are gettext catalogs, one per language, in
`src/gtfs_zone_timetable_sites/locales/<lang>/LC_MESSAGES/messages.po`, the
source of `web/src/i18n/catalog.<lang>.ts` (`uv run python
scripts/po_to_ts.py`; rerun it after a `.po` change). Msgids are keys;
msgstrs use `{var}` placeholders, and a string that depends on a count is a
plural message. The pipeline's own text (site titles in `root.json`) comes
from them through `t()`. The `.mo` files are not committed: the CLI and the
tests compile stale ones, the Docker image compiles them at build.

```bash
pnpm run build:mo                                            # compile every messages.po to messages.mo
uv run pytest tests/test_i18n.py                             # fails on a key missing from a catalog, or untranslated
```

## Configuration

`sites.yaml` holds `defaults`, an optional `catalog` filter and a list of
`sites`.

`catalog` makes a site of every feed in `data.gtfs.zone/feeds.json` whose
schedule is up and that passes `countries` (ISO codes, empty for all),
`exclude_countries`, `require_country` (skip feeds without a country code),
`max_bytes` (zip size) and `exclude` (feed ids). Its slug comes from the feed
name, romanized (Hepburn for Japanese, `anyascii` for other scripts), with the
feed's subtitle, municipality or subdivision added when several feeds share the
name. It is pinned in the bucket's `slugs.json`, so it never changes or goes to
another feed unless renamed: a `sites:` entry with the feed and a new `slug`
renames it, and the old slug is kept in `aliases.json`, never reused, and its
pages redirect to the new ones. A feed that feeds.json lists under `moved`
(its members joined another feed) keeps its slug the same way, redirecting to
the feed it joined; a page that feed lacks goes to its index. Its `time_format` comes from its country (12h
in the US, Canada outside Quebec, Australia and a few others, 24h elsewhere).

A site has a set of pages per language its feed is in: `feed_lang`, every
`agency_lang` and every `translations.txt` language (kana readings such as
`ja-Hrkt` excluded). The default is `feed_lang`, else the first `agency_lang`,
else `en`, at `/<slug>/`; each other language is at `/<slug>/<lang>/`. Site
data carries the feed's `translations.txt` text per language; slugs and the
shared system map `map.json` keep the default language's.

The root is in every UI language: English at `/`, the others at `/lang/<lang>/`
(`lang` is reserved as a slug). A country page is in each UI language its sites
offer, the one most of them offer at `/countries/<cc>/` and the others at
`/countries/<cc>/<lang>/`, English when none has a catalog. Their country names
come from CLDR; site titles and links use the site's page set in the page's
language when it has one, else its default. The sources page (`/sources/`,
`/lang/<lang>/sources/`, noindex) shows data.gtfs.zone's `source-stats.json`:
feeds per catalog, download and contents outcomes, overlap and joined entries.

Each listed site needs exactly one of `feed` or `url`, a `slug` when it has a
`url` (optional for a `feed`), and may override any default. A listed `feed` is
built whatever the catalog filter says:

| Option | Values | Default |
|---|---|---|
| `map` | `maplibre`, `none` | `maplibre` |
| `horizon_days` | days used to derive day types | `28` |
| `time_format` | `12h`, `24h` | `12h` |
| `locale` | a language code (`fr`, `nl`): the site's default language, in place of the feed's (the root and country pages stay English) | the feed's |
| `index` | `true`, `false`: whether search engines may index the site's pages; `false` leaves them out of `pages.json`, so out of the sitemap | `true` |

`title` names the site, and `routes` filters routes by `route_types`,
`route_ids`, `exclude_route_types` and `exclude_route_ids`. Unknown keys are an
error.

The license comes from `feeds.json`'s `licenses`; `license_url` on a site sets
or overrides it, and is the only source for a `url:` site.

Routes without a valid `route_color` get a color hashed from their `route_id`,
the same one gtfs-zone-web-common and gtfs-zone-editor use.

## Library

`gtfs_zone_timetable_sites.data.writer.site_data(zip_bytes, site)` returns
`{path: bytes}`, one site's data, and does no I/O, so it can run anywhere
Python does.

## Pipeline

`gtfs_zone_timetable_sites.pipeline.definitions` is a Dagster code location with 16
partitions, each a shard of the sites by slug. `site_data` depends on
feed-catalog's `published_artifacts` (another code location in the same
Dagster instance) and every shard runs once after each of its
materializations (sensor `after_catalog_data`). A run resolves the sites from
`sites.yaml` and feeds.json and writes each of its shard's sites' data
(`docs/frontend-rewrite.md`, `schema/`) to `_data/v<DATA_SCHEMA>/<slug>/`, in
worker processes. A site is parsed again only when its skip key changes: the
zip's sha256 (from the schedule index, else a conditional download),
`DATA_SCHEMA` and the route filter. Otherwise only `catalog.json` is made
again. Files go up only when their sha256 differs from the stored
`index.json`'s, which goes last. A site that fails keeps its previous data; a
catalog feed with no timetables (filtered out, or never built) gets stub data.
The site's route lines go to `_lines/<slug>.geojsonl.gz` with its data,
uploaded when their sha256 changed; each line carries its route's last service
date (`z`, YYYYMMDD), and the globe hides it once that is before the browser's
date, and its route's paint order (`o`, the GTFS editor's: mode, then number of
distinct lines; `route_sort.py`). `_data/v<DATA_SCHEMA>/_shards/<nn>.json`
keeps each site's skip key, source headers, lines sha256, the lines' bounding
box (search.json's `b`, which narrows the globe's list to the view below the tiles' max zoom),
content facts and last error. The data of sites
no longer resolved is deleted unless the site count fell by more than 20%.

The content report `_data/v<DATA_SCHEMA>/_content/<nn>.json`, listed in
`_data/v<DATA_SCHEMA>/_content/index.json`, holds per site the outcome of its
last try (`ok`, `not_zip`, `missing_files`, `parse_error`, `empty`,
`http_error`, `timeout`, `memory` or `error`) and the day that outcome began.
For an `ok` feed it also holds the zip's size and hash, feed_info, service
range, agencies, counts and route types, and where its stations with stop
times are: `location` (bbox, stop-time weighted center, station count),
`place` (the region or country gtfs-zone-feed-fetch's `places` names the feed
by) and `placeTags` (every country and region, most stop times first).
`_data/v<DATA_SCHEMA>/_content/failed.json` lists every live site whose last
try failed, with its outcome, detail, the day it began failing (`since`) and
the day it was last tried (`checked`); each shard's asset metadata has the
same list as `failing`. A failed site is tried again after 7 days, or sooner
when its stored zip's skip key (else its URL or catalog HEAD facts) or the
timetable-sites version changes. A site whose last zip hash and route filter
match a site with a shorter slug gets `index: false`, so search engines see
one copy of a feed.

Once every `site_data` shard has been materialized since the last
`site_index`, the `after_shards` sensor runs `site_index` and `routes_tiles`.
`site_index` writes the site-wide data under `_data/v<DATA_SCHEMA>/`:
`root.json`, `redirects.json`, `sources.json`, `search.json`,
`countries/<cc>/regions.json`, `_content/index.json` and `pages.json` (every
indexable page with the date its data last changed), uploading only files
whose bytes changed. It pings IndexNow with the pages whose date moved and
pushes a Gatus heartbeat once 95% of sites' data was made in the last day,
not counting feeds known to be unusable. `routes_tiles` draws every site's
lines once per piece, each piece tagged with every feed on it (`k`, a number
in the tag table) and drawn in the color and order (`o`) of its topmost
route, pipes them through tippecanoe (z0-z14) and uploads the tiles and tag table under `_data/v<DATA_SCHEMA>/globe/`, named by their
content and immutable, then points `_data/v<DATA_SCHEMA>/globe.json` at them;
the pair before is kept, older ones deleted. The
image builds tippecanoe from source.

Once both are done, `dataset_descriptor` writes a
[Data Package](https://datapackage.org/standard/data-package/) descriptor per
dataset, which <https://gtfs.zone/data/> lists:

- [`_data/timetables/datapackage.json`](https://globe.gtfs.zone/_data/timetables/datapackage.json):
  `index` is `slugs.json` (feed id to slug), and a feed's data is at
  `_data/v<DATA_SCHEMA>/<slug>/index.json`. There is no `feed_url`, since no
  path takes a feed id. The resource listed is `root.json`.
- [`_data/route-lines/datapackage.json`](https://globe.gtfs.zone/_data/route-lines/datapackage.json):
  `index` is `globe.json`; the resources are it and the tiles and tag table it
  names. Not written until tiles have been published.

`created` is when a run last changed the data (UTC); rendering the pages does
not move it. A resource has a `hash` when it is known without a download.
`gtfs_zone` holds what the standard has no field for: `index`,
`documentation` and `generators`, the repo and the tools whose version changes
the data, with the versions installed when the descriptor was written.

If `site_index` or `routes_tiles` fails, the previous descriptors stay. They
are outside `_data/v<DATA_SCHEMA>/`, where the data code location deletes stale
files, and the UI step deletes only pages, files and assets it wrote itself.

```bash
uv sync --extra pipeline
S3_ENDPOINT=... S3_ACCESS_KEY=... S3_SECRET_KEY=... uv run dagster dev -m gtfs_zone_timetable_sites.pipeline.definitions
```

Environment: `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`
(default `globe.gtfs.zone`, the bucket's name), `S3_REGION` (default `garage`),
`SITES_BUCKET_URL` (the bucket's public origin for links in run metadata, default
`https://globe.gtfs.zone`), `GATUS_URL`,
`GATUS_TOKEN`, `INDEXNOW_KEY` (as the UI step's), `TIMETABLE_SITES_CONFIG` (default `sites.yaml`), `TIMETABLE_SITES_WORKERS`
(default 4), `TIMETABLE_SITES_WORKER_MEMORY` (address space per worker in bytes,
default 2500000000), `TIMETABLE_SITES_WORKER_TIMEOUT` (seconds per site, in the
shared workers or alone, before its worker is killed and the site fails as `timeout`,
default 900), `TIMETABLE_SITES_LOCALITIES` (`<bucket>/<key>` of the
locality file for municipality place tags, unset for none) read with
`ZIPS_S3_ENDPOINT`, `ZIPS_S3_ACCESS_KEY`, `ZIPS_S3_SECRET_KEY` and
`ZIPS_S3_REGION` (default `garage`).

## Route lines data

The `route-lines` dataset is every site's route lines, as a file per feed and
as one set of tiles. Coordinates are WGS 84 `[lon, lat]`.

### `_lines/<slug>.geojsonl.gz`

Gzipped GeoJSON, one `LineString` feature per row (`data/lines.py`): each
route's distinct shapes, and the distinct stop sequences of its trips that have
no shape. `slugs.json` gives the slug for a feed id. Properties:

| Property | Meaning |
|---|---|
| `f` | feed id |
| `c` | route color, `#RRGGBB`; hashed from the `route_id` when the feed has none |
| `z` | the route's last service date, an integer YYYYMMDD; absent when it has none |
| `o` | the route's paint order, higher on top: by mode, then number of distinct lines (`route_sort.py`); absent in a file last built before lines had one |
| `s` | `1` for a line from `shapes.txt`; `0` for one drawn from stop to stop, or a shape that only joins its stops |

### `_data/v<DATA_SCHEMA>/globe.json`

Names the current `tiles` and `tags` files, as paths from
`_data/v<DATA_SCHEMA>/`. Both names carry a hash of the content, so a file never
changes; read `globe.json` again for the current pair.

### Tiles

A [PMTiles](https://docs.protomaps.com/pmtiles/) archive of vector tiles, made
by tippecanoe from z0, with one layer, `routes`. Where the lines of several
routes or feeds run together, they are drawn once (`data/globe.py`), with the
color of the topmost. The lines are simplified, and the shortest are left out of a tile
that would be too large. Properties:

| Property | Meaning |
|---|---|
| `k` | the line's number in the tag table's `tags` |
| `c` | color of the topmost route, `#RRGGBB` |
| `o` | paint order of the topmost route; absent when 0 |
| `z` | the latest last service date of any route on the line, an integer YYYYMMDD; `99999999` when one has none |
| `zs` | the same over the routes with a line from `shapes.txt` there; absent when there are none |

### Tag table

JSON that gives the feeds on each line of the tiles:

| Property | Meaning |
|---|---|
| `feeds` | feed slugs |
| `parts` | `[feed, s, z]`: an index into `feeds`, `s` as in the line files, and the latest last service date of that feed's routes there (YYYYMMDD, `null` when one has none) |
| `tags` | by `k`, the line's indexes into `parts`, topmost first |

`globe.json` and the tag table are also in
[`schema/site-data.schema.json`](schema/site-data.schema.json) (`globe` and
`globe-tags`).

## Boundary data

Region borders are bundled in `src/gtfs_zone_timetable_sites/boundaries/`,
simplified from [geoBoundaries](https://www.geoboundaries.org) (CC BY 4.0),
for the countries [Natural Earth](https://www.naturalearthdata.com) lists. Each country's
regions keep the license of their original source, many of them ODbL or
CC BY-SA; [SOURCES.md](src/gtfs_zone_timetable_sites/boundaries/SOURCES.md)
lists the source and license of every file, each published `regions.json`
carries its own, and each country page credits them. To regenerate them:

```bash
uv run --with shapely python scripts/boundaries.py --cache .cache/boundaries
uv run --with shapely python scripts/boundaries.py --cache .cache/boundaries --countries US FR   # some countries only
```

## License

AGPL-3.0-or-later. See `LICENSE.txt`. The bundled boundary data is under the
licenses listed in [SOURCES.md](src/gtfs_zone_timetable_sites/boundaries/SOURCES.md).
