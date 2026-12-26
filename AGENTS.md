# AGENTS.md

Timetable websites per agency from GTFS, for the feeds in `sites.yaml` plus
the feed-catalog feeds its `catalog:` filter takes, at
`globe.gtfs.zone/<slug>/`. A Dagster pipeline writes site data to a Garage
bucket; the UI step, a Dagster code location built from `web/`
(`web/pipeline/`, ADR `docs/adr/0001`), renders every page from it into the
website bucket. Every step is data or UI: a data step never writes HTML, a UI
step never reads GTFS. A `v*` tag
builds the pipeline image and commits its digest into `gtfs-zone-infra/gtfs`,
as a `web-v*` tag does for the UI code location's image; pushes to `main`
do not deploy.

## Commands

The `timetable-sites` CLI (`data`, `routes`), the pages' commands and
the pipeline's env vars are in [README.md](README.md).

```bash
uv sync --all-extras          # include the Dagster pipeline
pnpm run check:js             # typecheck schema/site-data.ts
pnpm run build:mo             # compile locales/*/LC_MESSAGES/messages.po (the CLI and tests also do)
```

## Architecture

| Module | What it does |
|---|---|
| `config.py` | Pydantic models for `sites.yaml` and a feeds.json entry (`CatalogFeed`); defaults merged into each site |
| `catalog.py` | feeds.json plus `sites.yaml` to resolved sites: catalog filter, romanized slugs pinned with aliases for renames and moved feeds, shard per slug |
| `gtfs/reader.py` | GTFS zip to typed rows, streaming, only needed columns |
| `gtfs/service.py` | Each service's first and last date, and its dates for a route file (`service_rule`) |
| `colors.py` | Hashed color for a route without `route_color` in the lines and route files, a hex-exact port of gtfs-zone-web-common's `route-colors.ts` |
| `route_sort.py` | A route's paint order in the lines file, a port of gtfs-zone-web-common's `route-sort.ts` (mode, then number of distinct lines); both are tested against `schema/route-sort-keys.json` |
| `languages.py` | A parsed feed's languages (gtfs-zone-feed-fetch's `feed_languages` over its `feed_lang`, `agency_lang` and translations.txt codes) and the translations.txt fields site data carries (`APPLIED`) |
| `data/` | Site data for the pages (`docs/frontend-rewrite.md`), the contract in `schema/site-data.schema.json` and `schema/site-data.ts`: `writer.py` (`site_data(zip, site) -> {path: bytes}` under `_data/v<DATA_SCHEMA>/<slug>/`, route files; `stub_files`, a catalog feed with no timetables as catalog.json with `noSite` and index.json, no summary.json), `summary.py` (summary, map and catalog view), `fares.py`, `routes.py` (route groups, order, labels, slugs), `lines.py` (Douglas-Peucker, polylines, the globe's lines and their bounding box; `ShapeReader` drops spike vertices from shapes and marks the shapes that only join their stops and those of flights, drawn as stop-to-stop lines), `globe.py` (every feed's lines on Web Mercator, each piece drawn once, tagged with the feeds on it, in the color and paint order of its topmost route, and the tag table), `schema.py` (`DATA_SCHEMA`, `data_path` for every bucket key under `_data/v<DATA_SCHEMA>/`, sorted-key JSON, translations), `root.py` (`root.json`: countries, regions and site rows for the root and country pages, from each built site's `root_facts` kept in `site_data`'s shard state; `redirects.json`: old slugs and the pages to redirect; each country's `regions.json`), `search.py` (`search.json` for the root's search and globe), `sources.py` (`sources.json` from source-stats.json), `pages.py` (`pages.json`: every indexable page in each language with the date its data last changed, for sitemap.xml and IndexNow). Whole service, no date but pages.json's lastmod: the same input gives the same bytes |
| `places.py` | A parsed feed's located stations (stop times per station), for gtfs-zone-feed-fetch's `places`: the feed's place, location and place tags |
| `boundaries.py` | Bundled ADM1 region (geoBoundaries) GeoJSON per country in `boundaries/`, written by `scripts/boundaries.py`, and the region a point is in, for `root.json`'s sections and each country's `regions.json` |
| `facts.py` | What a parsed zip contains (feed_info, service range, agencies, counts, location, place tags) for the content report, as gtfs-zone-feed-fetch's `feed_facts` of a `Summary` of the feed |
| `web/` | The pages (Astro, pnpm workspace member), rendered by the UI step: `pnpm build` makes the render build (`render/integration.mjs`, entry `src/render/entry.ts`: one page per call in process, what it read recorded by `src/render/inputs.ts`; `dist/build.json` the build hash), `render/run.ts` plans a run against the bucket's manifest (`src/render/plan.ts`), renders in processes with heap and time caps (`render/pool.ts`, `render/worker.ts`) and leaves objects, manifest and report for `pipeline/` (the Dagster code location: `site_pages`, eager on `site_index` and `routes_tiles` and on a new build, uploads assets, pages, files, removals; `render/preview.ts` serves a local run). Data is read only through `src/data.ts` over `src/server/` (`reader.ts`: `DATA_ORIGIN` over HTTP, `DATA_HOST` through `src/render/host-fetch.ts`, or `DATA_DIR`, default `web/.data/`, filled by `pnpm pull-data`). The page server (`PAGES_OUTPUT=server`, `@astrojs/node`; `PAGES_OUTPUT=static` builds static pages) stays until cutover and nothing new depends on it: `page-cache.ts`: pages kept while the ETags of the data they read hold, on disk with `PAGE_CACHE_DIR` (`page-disk.ts`), a stale one served while `prewarm.ts`'s queue renders it again, which also renders every page in pages.json after start; `proxy.ts`: `/_data/`; `health.ts`: `/_health`; sitemap.xml from pages.json, robots.txt, the IndexNow key file (`INDEXNOW_KEY`) and old slugs' 301s from redirects.json; wired in `src/middleware.ts`), Tailwind and daisyUI, catalogs in `src/i18n/catalog.<lang>.ts` (from the `.po` files by `scripts/po_to_ts.py`) over gtfs-zone-web-common's `defineCatalog`; root, country and feed pages, fares pages (`src/fares/`, from `fares.json`), the sources page (`src/views/sources.ts`, from `sources.json`), `error.html` and old slugs' redirect pages (from `redirects.json`). A feed page (`src/views/feed.ts`, `src/components/FeedPage.astro`) has a section per route group with day types over its whole service from web-common's `serviceDayTypes` and `typicalDay` (`src/views/route.ts`), fare lines (`src/fares/route.ts`) and the catalog's feed card (`src/views/catalog.ts`); every site page shares `src/views/site.ts` and `SiteFooter.astro`. A date-dependent status is set in the browser (`src/scripts/status.ts`, `route-status.ts`). `src/islands/` holds the browser TypeScript: the root page's globe and search (`root.ts`), a country page's choropleth and list filter (`country.ts`), and the system map (`SystemMap.astro`, `system-map.ts`, fed from map.json); their strings come from `IslandText.astro` (keys in `islands/keys.ts`) |
| `i18n.py` | `t()` over the gettext catalogs in `locales/` (`ngettext` plurals, English fallback) and Babel lists, for the text in `root.json`; `messages.py` compiles the `.po` files |
| `tests/fixtures/<name>/` | Synthetic GTFS feeds as text files, zipped by `fixture_zip` |
| `cli.py` | `timetable-sites data` (one site's data and lines under `dist/` as in the bucket) and `routes` (tile them for the globe, as `routes_tiles` does) |
| `pool.py` | gtfs-zone-feed-fetch's worker pool with a time cap per item as well as its memory cap (`TIMETABLE_SITES_WORKER_TIMEOUT`) |
| `pipeline/` | Dagster code location (a partition per shard of sites) in feed-catalog's instance: `site_data` (`data.py`) writes each site's data in workers, with a skip key per site, stubs for the shard's catalog feeds with no site and sites never built, each site's `_lines/`, and its content report and failed list under `_data/v<DATA_SCHEMA>/_content/`; a failed feed is skipped for a week unless it changes. `publish.py` holds the download, schedule store and content report helpers. Once every shard has run, `site_index` (`index.py`) writes the site-wide data under `_data/v<DATA_SCHEMA>/` (root.json, redirects.json, sources.json, search.json, regions, `_content/index.json`, pages.json), pings IndexNow with the pages whose lastmod moved and pushes the Gatus heartbeat, and `routes.py` tiles every site's lines, each piece drawn once (`data/globe.py`), with tippecanoe into `_data/v<DATA_SCHEMA>/globe/routes-<hash>.pmtiles` beside its tag table `tags-<hash>.json` (immutable), named in `globe.json`; `dataset_descriptor` (`datapackage.py`) then writes a Data Package descriptor per dataset, `_data/timetables/datapackage.json` and `_data/route-lines/datapackage.json`, the last writes of a publish |

- The core is pure: nothing outside `cli.py` and `pipeline/` does network or
  disk I/O, so `site_data` can run anywhere Python does.
- Site data is deterministic: sorted keys, stable order, nothing from the
  build date (pages.json's lastmod is the date a page's data changed). A change a reader of the old shape would misread bumps
  `DATA_SCHEMA` in `data/schema.py` and `schema/site-data.ts` together.
- Page text comes from the gettext catalogs under `locales/`, the source of
  `web/`'s catalogs. A new string goes in every
  `locales/<lang>/LC_MESSAGES/messages.po`; `tests/test_i18n.py` fails on one
  missing or untranslated. Then rerun `scripts/po_to_ts.py`. No plain key
  ends in a plural suffix (`_one`, `_other`, ...): web-common reads those as
  plural forms. GTFS field names and values stay literal.
- A file shared by a site's page sets (`map.json`, `_lines/`) holds no feed
  text; the text goes in a file the page set reads by language.
- `colors.py` ports gtfs-zone-web-common's `route-colors.ts`; keep it
  hex-exact.

## Conventions

- **Commits**: Conventional Commits, enforced by the `commit-msg` hook. Never add
  Co-Authored-By trailers. Setup and release are in [CONTRIBUTING.md](CONTRIBUTING.md).
- **Verification**: no Playwright or other browser automation; pages are checked
  by hand on a phone and a desktop.
- **Logging**: module loggers are named `log`, never `logger`.
- **Cross-repo work**: sibling gtfs.zone repos live under the same parent
  directory and may be read and edited when a change spans repos.
- **Plans**: write plans to `CURRENT_PLAN.md` at the repo root as a
  checklist (`- [ ]`), ticked off as work lands. It is neither tracked nor
  gitignored: never stage or commit it.
