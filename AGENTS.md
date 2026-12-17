# AGENTS.md

Generates a static timetable website per agency from GTFS, for the feeds in
`sites.yaml` plus the feed-catalog feeds its `catalog:` filter takes, served
from a Garage bucket at `sites.gtfs.zone/<slug>/`. A `v*` tag builds the image
and commits its digest into `gtfs-zone-infra/gtfs`, as a `web-v*` tag does for
the page server (`web/`, globe.gtfs.zone); pushes to `main` do not deploy.

## Commands

The `timetable-sites` CLI (`dev`, `build`, `dump`, `serve`, `sizes`, `routes`) and the
pipeline's env vars are in [README.md](README.md).

```bash
uv sync --all-extras          # include the Dagster pipeline
pnpm run build:css            # rebuild templates/style.css (committed) after template changes
pnpm run build:js             # bundle src/js/ into templates/root.js and map.js (committed); check:js typechecks
pnpm run build:mo             # compile locales/*/LC_MESSAGES/messages.po (the CLI and tests also do)
```

## Architecture

| Module | What it does |
|---|---|
| `config.py` | Pydantic models for `sites.yaml` and a feeds.json entry (`CatalogFeed`); defaults merged into each site |
| `catalog.py` | feeds.json plus `sites.yaml` to resolved sites: catalog filter, romanized slugs pinned with aliases for renames and moved feeds, shard per slug |
| `gtfs/reader.py` | GTFS zip to typed rows, streaming, only needed columns |
| `gtfs/service.py` | Calendars to day types (Weekday / Saturday / Sunday / exceptions) |
| `timetable.py` | Route + direction + day type to a `Timetable`, plus a text dump; stop order is gtfs-zone-web-common's topological sort, falling back to an LCS fold on cycles |
| `strip.py` | Stop-column rail lanes, endpoints and minority stops, ported from gtfs-zone-web-common's `route-graph.ts` / `route-strip.ts` |
| `colors.py` | Hashed color for a route without `route_color`, a hex-exact port of gtfs-zone-web-common's `route-colors.ts` |
| `languages.py` | A parsed feed's languages (gtfs-zone-feed-fetch's `feed_languages` over its `feed_lang`, `agency_lang` and translations.txt codes); `translate` gives the feed with its text in one language |
| `build.py` | `build_site(zip_bytes, site) -> {path: bytes}`, the only entry point; a page set per offered language, the default at the site root, others under `<lang>/`; `build_root` writes the root and country pages in each UI language |
| `data/` | Site data for the new frontend (`docs/frontend-rewrite.md`), the contract in `schema/site-data.schema.json` and `schema/site-data.ts`: `writer.py` (`site_data(zip, site) -> {path: bytes}` under `_data/v<DATA_SCHEMA>/<slug>/`, route files; `stub_files`, a catalog feed with no timetables as catalog.json with `noSite` and index.json, no summary.json), `summary.py` (summary, map and catalog view), `fares.py`, `routes.py` (route groups, order, labels, slugs), `lines.py` (Douglas-Peucker, polylines, the globe's lines), `schema.py` (`DATA_SCHEMA`, `data_path` for every bucket key under `_data/v<DATA_SCHEMA>/`, sorted-key JSON, translations), `root.py` (`root.json`: countries, regions and site rows for the root and country pages, from each built site's `root_facts` kept in `site_data`'s shard state; `redirects.json`: old slugs and the pages to redirect; each country's `regions.json`), `search.py` (`search.json` for the root's search and globe), `sources.py` (`sources.json` from source-stats.json), `pages.py` (`pages.json`: every indexable page in each language with the date its data last changed, for sitemap.xml and IndexNow). Whole service, no date but pages.json's lastmod: the same input gives the same bytes |
| `places.py` | A parsed feed's located stations (stop times per station), for gtfs-zone-feed-fetch's `places`: page titles, JSON-LD, location and place tags |
| `boundaries.py` | Bundled country (Natural Earth) and ADM1 region (geoBoundaries) GeoJSON in `boundaries/`, written by `scripts/boundaries.py`, and the region a point is in, for the root pages' maps and sections |
| `facts.py` | What a parsed zip contains (feed_info, service range, agencies, counts, location, place tags) for the content report, as gtfs-zone-feed-fetch's `feed_facts` of a `Summary` of the feed |
| `maps/geo.py` | Route and system map data for `map.js`: shapes (or stop sequences) simplified with `data/lines.py` at a share of the map's extent, numbered stops, lines shared by routes stored once; the site's route lines for the root globe are `data/lines.py`'s `feed_lines`, stored at `_lines/<slug>.geojsonl.gz` by `site_data` (`data/writer.py`'s `site_lines`) |
| `templates/map.js` | The site pages' script, bundled from `src/js/map.ts` (committed): MapLibre route maps (numbered stops, insets for crowded stops), the system map, the index's route accordion, live vehicles and live times in the timetables (from `<slug>/live.json`); MapLibre and the GTFS-RT decoder come from jsdelivr |
| `sources.py` | feed-catalog's `source-stats.json` to the sources page's content: what each catalog adds (reach bars), which catalogs list a feed by level, and every entry each catalog lists, kept or excluded by reason group |
| `src/js/` | TypeScript bundled by esbuild into `templates/root.js` (root and country pages, `root.ts`) and `templates/map.js` (site pages, `map.ts`), both committed (`pnpm run build:js`). `lines-map.ts` is the one lines map of the root globe (`globe.ts`, routes.pmtiles) and a feed page's system map (`system-map.ts`, map.json): casing, hover, caption, click to open one item or list several (spot), and the view filter once some listed item has no line in view (from the pmtiles' max zoom on the globe); both narrow the page's list (`search.ts`, `route-list.ts`). Also the choropleths, search over the bucket's `search.json` (`build.search_index`) with gtfs-zone-web-common's `FeedMatcher`, and the country pages' list filter |
| `web/` | The new frontend (Astro, pnpm workspace member): a page server (`@astrojs/node`; `PAGES_OUTPUT=static` builds static pages) rendering every page on request from `_data/v<DATA_SCHEMA>/`, read only through `src/data.ts` over `src/server/` (`reader.ts`: the bucket at `DATA_ORIGIN` with ETag revalidation, or `DATA_DIR`, default `web/.data/`, filled by `pnpm pull-data`; `page-cache.ts`: pages kept while the ETags of the data they read hold; `proxy.ts`: `/_data/`; `health.ts`: `/_health`; sitemap.xml from pages.json, robots.txt, the IndexNow key file (`INDEXNOW_KEY`) and old slugs' 301s from redirects.json; wired in `src/middleware.ts`), Tailwind and daisyUI, catalogs in `src/i18n/catalog.<lang>.ts` (from the `.po` files by `scripts/po_to_ts.py`) over gtfs-zone-web-common's `defineCatalog`; root, country and feed pages, fares pages (`src/fares/`, from `fares.json`), the sources page (`src/views/sources.ts`, from `sources.json`), `error.html` and old slugs' redirect pages (from `redirects.json`). A feed page (`src/views/feed.ts`, `src/components/FeedPage.astro`) has a section per route group with day types over its whole service from web-common's `serviceDayTypes` and `typicalDay` (`src/views/route.ts`), fare lines (`src/fares/route.ts`) and the catalog's feed card (`src/views/catalog.ts`); every site page shares `src/views/site.ts` and `SiteFooter.astro`. A date-dependent status is set in the browser (`src/scripts/status.ts`, `route-status.ts`). `src/islands/` holds the browser TypeScript copied from `src/js/` (which the Python pages use until cutover): the root page's globe and search (`root.ts`), a country page's choropleth and list filter (`country.ts`), and the system map (`SystemMap.astro`, `system-map.ts`, fed from map.json); their strings come from `IslandText.astro` (keys in `islands/keys.ts`) |
| `i18n.py` | `t()` over the gettext catalogs in `locales/` (`ngettext` plurals, English fallback), Babel dates, weekday names, lists and prices |
| `messages.py` | Catalog tooling: `.po` to `.mo`, and the Babel extractors for templates and JS (`babel.cfg`) |
| `render.py` | Jinja environment over `templates/`, with `t()` as a global in the page's `locale` |
| `templates/` | Page templates and CSS (Tailwind + daisyUI, `style.css` built by `pnpm run build:css` and committed) |
| `tests/fixtures/<name>/` | Synthetic GTFS feeds as text files, zipped by `fixture_zip` |
| `cli.py` | `timetable-sites build`, `data`, `dump`, `sizes`, `serve` and `dev`; downloads and writes files locally, with the root pages built as in the bucket |
| `pool.py` | gtfs-zone-feed-fetch's worker pool with a time cap per item as well as its memory cap (`TIMETABLE_SITES_WORKER_TIMEOUT`) |
| `pipeline/` | Dagster code location (a partition per shard of sites) in feed-catalog's instance: download, build and upload changed files per site in workers (`site_pages`), and the same for site data (`site_data`, `data.py`, skip key per site, stubs for the shard's catalog feeds with no site and sites never built, with each site's `_lines/` and its own content report and failed list under `_data/v<DATA_SCHEMA>/_content/`), shard file and content report, failed sites in `_content/failed.json`, skip a failed feed for a week unless it changes, rewrite the root; once every shard has run, `site_index` (`index.py`) writes the site-wide data under `_data/v<DATA_SCHEMA>/` (root.json, redirects.json, sources.json, search.json, regions, `_content/index.json`, pages.json), pings IndexNow with the pages whose lastmod moved and pushes the Gatus heartbeat, and `routes.py` tiles every site's lines into `_data/v<DATA_SCHEMA>/routes.pmtiles` with tippecanoe, `f` the site's slug |

- The core is pure: nothing outside `cli.py` and `pipeline/` does network or
  disk I/O, so `build_site` can later run in Pyodide or on the fly.
- Site data is deterministic: sorted keys, stable order, nothing from the
  build date (pages.json's lastmod is the date a page's data changed). A change a reader of the old shape would misread bumps
  `DATA_SCHEMA` in `data/schema.py` and `schema/site-data.ts` together.
- Page text comes from the gettext catalogs under `locales/`: templates call `t(key, ...)`,
  Python takes a `locale` argument. A new string goes in every
  `locales/<lang>/LC_MESSAGES/messages.po`; `tests/test_i18n.py` extracts the
  keys and fails on one missing or untranslated. Then rerun
  `scripts/po_to_ts.py` for `web/`. No plain key ends in a plural suffix
  (`_one`, `_other`, ...): web-common reads those as plural forms.
  GTFS field names and values stay literal.
- Feed text reaches a page set only from that set's translated feed
  (`texts[lang]`). A file shared by the page sets (`map.json`, `live.json`,
  `_lines/`) holds no feed text; the text goes in a file under the set's
  prefix (`map-text.json`). `test_no_page_set_shows_text_another_language_translates`
  checks every en page of the `languages` fixture and every file it loads.
- `timetable.py`, `strip.py` and `colors.py` port gtfs-zone-web-common logic.
  Keep them in step with the TypeScript (`colors.py` is hex-exact).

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
