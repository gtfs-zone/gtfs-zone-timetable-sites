# gtfs-zone-timetable-sites

[![CI](https://img.shields.io/github/actions/workflow/status/gtfs-zone/gtfs-zone-timetable-sites/check.yml?branch=main&label=CI)](https://github.com/gtfs-zone/gtfs-zone-timetable-sites/actions/workflows/check.yml?query=branch%3Amain) [![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)](LICENSE.txt) [![sites.gtfs.zone](https://img.shields.io/website?url=https%3A%2F%2Fsites.gtfs.zone&label=sites.gtfs.zone)](https://sites.gtfs.zone) [![Container image](https://img.shields.io/badge/image-ghcr.io-blue?logo=docker&logoColor=white)](https://github.com/gtfs-zone/gtfs-zone-timetable-sites/pkgs/container/gtfs-zone-timetable-sites)

Static timetable websites generated from GTFS, served at
[sites.gtfs.zone](https://sites.gtfs.zone). One site per agency, listed in
`sites.yaml` or taken from the gtfs.zone feed catalog: an index of routes, printed-style timetables per route, direction
and service day, with numbered stops matching an interactive route map. The
index has a map of every route and opens each route's timetables in place.
Maps use MapLibre GL JS and OpenFreeMap tiles, loaded from their CDNs when a
map scrolls into view, and show live vehicles when the catalog feed has a
working vehicle positions URL. With a working trip updates URL, timetables
show predicted times for running trips, from each route's `live.json`
(fetched once the timetable is on screen). Realtime feeds are fetched through
the cors.gtfs.zone proxy, as rt-viewer does, except rt.gtfs.zone. No
JavaScript is needed to read a timetable.

The home page and each country page have an agency search (uFuzzy) and a
map of countries or regions colored by agency count. A country page groups
its agencies by the region holding each feed's stops.

## Running Locally

```bash
uv sync
uv run timetable-sites dev                                   # build the dev: feeds in sites.yaml and the home page, serve, rebuild on changes
uv run timetable-sites dev --site columbia-county            # the same, one site only (faster rebuilds)
uv run timetable-sites dev --refresh                         # download the feeds again instead of using .cache/feeds/
uv run timetable-sites build                                 # clear dist/, build every site and the home page
uv run timetable-sites build --listed                        # only the sites listed in sites.yaml, not the catalog's
uv run timetable-sites build --dev                           # only the dev: feeds in sites.yaml
uv run timetable-sites build --country US --limit 50 --workers 4 --cache .cache/feeds   # a sample of catalog sites
uv run timetable-sites build --site columbia-county         # rebuild dist/columbia-county/ and the home page
uv run timetable-sites build --site columbia-county --zip feed.zip   # use a local zip
uv run timetable-sites serve                                 # serve dist/ on the LAN, port 8000
uv run timetable-sites sizes                                 # largest built pages, gzip and raw
uv run timetable-sites routes                                # tile dist/'s site lines into dist/routes.pmtiles (needs tippecanoe)
uv run timetable-sites data --zip feed.zip                   # a zip's site data into dist/_data/<slug>/
uv run timetable-sites data --site columbia-county --cache .cache/feeds   # a site's data with its catalog entry
```

### The new frontend (`web/`)

An Astro page server (`@astrojs/node`, standalone) that renders every page on
request from site data (`docs/frontend-rewrite.md`), deployed to
globe.gtfs.zone as in [docs/deploy.md](docs/deploy.md). It
needs Node 22.23.4 or later. Pages read `_data/v<DATA_SCHEMA>/` through
`web/src/data.ts`: from the bucket over HTTP when `DATA_ORIGIN` is set, else
from `web/.data/` (or `DATA_DIR`), which holds what is under that prefix:
`root.json` for the root and country pages, `sources.json` for the sources
page, `redirects.json` for old slugs, and `<slug>/` per site (its fares pages
from `fares.json`). The server also answers `/_data/` (the bucket's files with
their ETag, Cache-Control and Content-Type, 304s passed on; the bucket's origin
never appears in a page) and `/_health` (200 when `root.json` can be read,
else 503).

| Variable | Default | |
|---|---|---|
| `DATA_ORIGIN` | unset | the bucket's origin, e.g. `https://bucket.example`; unset reads `DATA_DIR` |
| `DATA_DIR` | `web/.data` | site data on disk, without `DATA_ORIGIN` |
| `DATA_MAX_AGE` | `60` | seconds a data file is used before a conditional GET asks the bucket again |
| `DATA_CACHE_MB` | `256` | bound on cached data files (their response bytes) |
| `PAGE_CACHE_MB` | `128` | bound on cached rendered pages, each kept while the ETags of the data it read are unchanged |
| `HOST`, `PORT` | `localhost`, `4321` | where the built server listens |
| `PAGES_OUTPUT` | unset | `static` at build time writes every page into `web/dist/` instead (pages from `DATA_DIR` or `DATA_ORIGIN`) |

```bash
pnpm install
pnpm --filter gtfs-zone-timetable-sites-web pull-data mbta   # root.json and a site's data from sites.gtfs.zone/_data/v<N>/
pnpm --filter gtfs-zone-timetable-sites-web dev              # dev server with hot reload (no page cache)
pnpm --filter gtfs-zone-timetable-sites-web build            # the server into web/dist/, assets in _app/
DATA_ORIGIN=https://bucket.example HOST=0.0.0.0 PORT=4321 node web/dist/server/entry.mjs
PAGES_OUTPUT=static pnpm --filter gtfs-zone-timetable-sites-web build   # static pages into web/dist/
pnpm --filter gtfs-zone-timetable-sites-web check            # types and tests
```

Built in server mode (the default), the page server also answers
`robots.txt`, `sitemap.xml` (from `pages.json`; an index over
`sitemaps/<n>.xml` past 50,000 URLs), the IndexNow key file `/<key>.txt` and
old slugs' pages with a 301 from `redirects.json`. `INDEXNOW_KEY` is the
pipeline's IndexNow key (default the one in `pipeline/indexnow.py`); set it
the same on both.

The server build warns that `getStaticPaths()` is ignored in each dynamic
page: those are for `PAGES_OUTPUT=static`.

`web/src/i18n/catalog.<lang>.ts` are made from the `.po` catalogs by
`uv run python scripts/po_to_ts.py`; rerun it after a `.po` change.

### Page text

UI strings are gettext catalogs, one per language, in
`src/gtfs_zone_timetable_sites/locales/<lang>/LC_MESSAGES/messages.po`. Msgids
are the keys passed to `t()`; msgstrs use `{var}` placeholders, and a string
that depends on a count is a plural message picked by `n`. The `.mo` files are
not committed: the CLI and the tests compile stale ones, the Docker image
compiles them at build.

```bash
pnpm run build:mo                                            # compile every messages.po to messages.mo
uv run pybabel extract -F babel.cfg -k t:2 --no-default-keywords -o messages.pot .   # every key t() is called with
uv run pytest tests/test_i18n.py                             # fails on a key missing from a catalog, or untranslated
```

Keys built at runtime (`mode.{mode}`, `legend.{key}`, ...) are not extracted;
add them to every `.po` by hand.

`build` resolves a site's `feed:` id to its download URL through
`data.gtfs.zone/feeds.json` at build time, or uses the site's `url:` directly.
With `--cache`, feeds.json and the slugs and aliases assigned to catalog feeds
are kept there too.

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
else `en`, at `/<slug>/`; each other language is at `/<slug>/<lang>/`, with a
language picker and `hreflang` links on every page and alternates in the
sitemaps. Page text comes from the language's catalog under `locales/`, else
English. Feed text (stop, route, trip headsign, agency and feed_info names) is
replaced by its `translations.txt` row in that language, by `record_id` or by
`field_value`, else kept; slugs and the shared system map `map.json` keep the
default language's. Kana readings show beside stop names they read.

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
| `horizon_days` | days used to derive day types, from the Monday of the build's week | `28` |
| `time_format` | `12h`, `24h` | `12h` |
| `locale` | a language code (`fr`, `nl`): the site's default language, in place of the feed's (the root and country pages stay English) | the feed's |
| `index` | `true`, `false`: whether search engines may index the site's pages; `false` adds a robots `noindex` to every page and leaves them out of the sitemap, as for expired routes | `true` |

`title` names the site, and `routes` filters routes by `route_types`,
`route_ids`, `exclude_route_types` and `exclude_route_ids`. Unknown keys are an
error.

Every site's footer credits the publisher (from `feed_info.txt`, else the first
agency), links the GTFS download and the license, and links the feed's
Transitland and Mobility Database pages. The license comes from `feeds.json`'s
`licenses`; `license_url` on a site sets or overrides it, and is the only
source for a `url:` site.

Routes without a valid `route_color` get a color hashed from their `route_id`,
the same one gtfs-zone-web-common and gtfs-zone-editor use.

## Library

`gtfs_zone_timetable_sites.build.build_site(zip_bytes, site)` returns `{path: bytes}` for one
site and does no I/O, so it can run anywhere Python does.

## Pipeline

`gtfs_zone_timetable_sites.pipeline.definitions` is a Dagster code location with 16
partitions, each a shard of the sites by slug. `site_pages` depends on
feed-catalog's `published_artifacts` (another code location in the same
Dagster instance) and every shard runs once after each of its
materializations. A run resolves the sites from `sites.yaml` and feeds.json,
then for each of its shard's sites, in worker processes: download the feed,
build it, upload the files whose hash changed to the `sites.gtfs.zone` bucket,
delete ones no longer built and write `<slug>/manifest.json`. A site that fails
keeps its previous pages. The run then writes `_shards/<nn>.json` and
`_content/<nn>.json`, and rewrites the bucket root from every shard file (country
index, a page per country, a sitemap index over one sitemap per shard,
`robots.txt`, `error.html`), deleting sites no longer resolved unless the site
count fell by more than 20%. A Gatus heartbeat is pushed once 95% of sites have
been built that day, not counting feeds known to be unusable.

Each built site's route lines are kept at `_lines/<slug>.geojsonl.gz`. Once
every shard has been materialized since the last tiles, the `after_shards`
sensor runs `routes_tiles`: it pipes every site's lines, with `f` set to the
site's slug, through tippecanoe (z0-z10) and uploads `routes.pmtiles` to the
bucket root for the root page's globe. The image builds tippecanoe from source.

The content report `_content/<nn>.json`, listed in `_content/index.json`, holds
per site the outcome of its last download (`ok`, `not_zip`, `missing_files`,
`parse_error`, `http_error`, `timeout`, `memory` or `error`) and the day that
outcome began. For an `ok` feed it also holds the zip's size and hash,
feed_info, service range, agencies, counts and route types, and where its
stations with stop times are: `location` (bbox, stop-time weighted center,
station count), `place` (the region or country gtfs-zone-feed-fetch's
`places` names the feed by) and `placeTags` (every country and region, most
stop times first).
`_content/failed.json` lists every live site whose last attempt failed, with
its outcome, detail, the day it began failing (`since`) and the day it was
last tried (`checked`); each shard's asset metadata has the same list as
`failing`. A site that failed for any reason is tried again after 7 days,
or sooner when its catalog HEAD facts, URL or the timetable-sites version
change.
feed-catalog merges
it into feeds.json. A feed that was `not_zip`, `missing_files` or
`parse_error` is not downloaded again until its catalog size or Last-Modified,
its URL or the timetable-sites version changes, or a week passes. A site
whose last zip hash and route filter match a site with a shorter slug is built
with `index: false`, so search engines see one copy of a feed.

`site_data` writes each shard's site data for the new frontend
(`docs/frontend-rewrite.md`, `schema/`) to `_data/<slug>/`, beside the page
build. A site is parsed again only when its skip key changes: the zip's
sha256 (from the schedule index, else a conditional download), `DATA_SCHEMA`
and the route filter. Otherwise only `catalog.json` is made again. Files go
up only when their sha256 differs from the stored `index.json`'s, which goes
last. `_data/_shards/<nn>.json` keeps each site's skip key, source headers
and last error; a site that failed on a stored zip is skipped until the zip
changes. Its sensor `after_catalog_data` runs by default. The root step also
writes `_data/root.json`, what the root and country pages list,
`_data/sources.json` for the sources page and `_data/redirects.json` for
the old slugs' redirect pages. Pages from this data are rendered on request
by a separate page server, not by the pipeline.

```bash
uv sync --extra pipeline
S3_ENDPOINT=... S3_ACCESS_KEY=... S3_SECRET_KEY=... uv run dagster dev -m gtfs_zone_timetable_sites.pipeline.definitions
```

Environment: `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`
(default `sites.gtfs.zone`), `S3_REGION` (default `garage`), `GATUS_URL`,
`GATUS_TOKEN`, `INDEXNOW_KEY` (as the page server's), `TIMETABLE_SITES_CONFIG` (default `sites.yaml`), `TIMETABLE_SITES_WORKERS`
(default 4), `TIMETABLE_SITES_WORKER_MEMORY` (address space per worker in bytes,
default 2500000000), `TIMETABLE_SITES_WORKER_TIMEOUT` (seconds per site, in the
shared workers or alone, before its worker is killed and the site fails as `timeout`,
default 900), `TIMETABLE_SITES_LOCALITIES` (`<bucket>/<key>` of the
locality file for municipality place tags, unset for none) read with
`ZIPS_S3_ENDPOINT`, `ZIPS_S3_ACCESS_KEY`, `ZIPS_S3_SECRET_KEY` and
`ZIPS_S3_REGION` (default `garage`).

## Boundary data

Country and region borders are bundled in
`src/gtfs_zone_timetable_sites/boundaries/`, simplified from
[Natural Earth](https://www.naturalearthdata.com) (public domain) and
[geoBoundaries](https://www.geoboundaries.org) (CC BY 4.0). Each country's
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
