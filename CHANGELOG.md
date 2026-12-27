## v0.41.0 (2026-12-27)

### Feat

- **web**: link the pages to the data index

### Fix

- **data**: keep a stop from being its own parent station
- **pipeline**: build every site again now that values are trimmed

## v0.40.0 (2026-12-26)

### Feat

- **pipeline**: describe each dataset with a Data Package descriptor

## v0.39.0 (2026-12-26)

### Feat

- name the schema in dataset.json
- **pipeline**: describe the bucket in dataset.json
- draw the globe's lines in the GTFS editor's order
- **web**: draw a feed's routes, labels and stops in the GTFS editor's order
- default the data bucket to globe.gtfs.zone
- **web**: add the UI code location rendering site_pages into the website bucket
- **web**: render pages in process from published data

### Fix

- **pipeline**: tolerate keys already gone when deleting a site
- **globe**: draw expired lines under the ones still running
- **data**: trim the spaces around GTFS values
- **data**: keep only the leg rules a route's stops can match in its file
- **web**: render feeds with very large fare tables
- **web**: pull preview data from globe.gtfs.zone
- **web**: render pages in processes, so a page that fills its heap cannot abort the whole run
- count every flight's shape as no shape
- **deps**: hold the UI step's SQLAlchemy under 2.1, whose Postgres default needs a driver the image lacks
- **release**: lock the UI pipeline in the web bump, so its commit hook passes
- exempt air service from the stop-to-stop shape rule
- rebuild every site once for the new shape rules
- drop spike vertices from shapes and draw stop-to-stop shapes as stops
- **web**: fall back to globe.json when the page's globe tiles are gone
- **web**: write the pipeline's IndexNow key and list only rendered pages in the sitemap
- **web**: render old slugs' redirect pages on request

### Perf

- **web**: widen hovered map lines by feature state and read the lines in view only after the map changes
- **web**: keep render threads across sites

## v0.38.0 (2026-12-22)

### Feat

- **web**: filter and hover the globe by its tag table
- **globe**: draw each piece of line once, tagged with every feed on it

### Fix

- **globe**: drop the shortest pieces first when a tile is too big, so long lines stay whole
- **globe**: merge lines only within about 8 m so a nearby street is still drawn

### Perf

- **globe**: tile to z14 so zooming in past z10 no longer reclips a whole city tile per view tile

## v0.37.0 (2026-12-18)

### Feat

- narrow the globe's feed list to the view at every zoom

### Fix

- **web**: name globe.gtfs.zone in the header wordmark

## v0.36.2 (2026-12-18)

### Fix

- cut globe line vertices within 3 degrees of 0,0
- name globe.gtfs.zone as the site's host
- **web**: pass byte ranges through the /_data/ proxy
- **web**: draw route map shapes at their longitude and latitude

### Perf

- **web**: keep rendered pages on disk, serve stale pages while one render runs, and prewarm from pages.json
- **web**: render feed page route sections without building timetables

## v0.36.1 (2026-12-17)

### Fix

- **web**: stop copying src/js into the page server image
- **pipeline**: name the jobs apart from their assets

## v0.36.0 (2026-12-17)

### Feat

- **web**: serve pages under BASE_PATH and show the frontend's own version
- **web**: serve robots.txt, sitemaps, the IndexNow key and old-slug 301s from the page server
- **web**: render pages on request with an Astro page server
- **pipeline**: write pages.json and move IndexNow and the heartbeat to site_index
- **pipeline**: write the site-wide data from a site_index asset once every shard has run
- **data**: write stub site data for catalog feeds with no timetables
- **pipeline**: write route lines and the content report from site_data
- **data**: write site data under _data/v<DATA_SCHEMA>/
- **pipeline**: render a shard's pages with Astro under Node beside the Python build
- **pipeline**: list every failed site with its reason in _content/failed.json
- search alt names and source ids from the feeds' catalog rows
- **web**: timetable island with day tables, fare charts, booking, route map and live times
- **web**: booking rule lines for a route's timetables
- **web**: zone fare charts and stop zone badges from a route file
- **web**: timetable views from a route file, with a parity test against the Python build
- add the Astro feed page
- **web**: add the fares, sources, error and alias redirect pages
- **data**: name every route's agency and network in fares.json
- **data**: write _data/sources.json and _data/redirects.json
- **web**: system map island fed from map.json
- **web**: globe, search and list filter as islands on the root and country pages
- index the catalog sites of every country
- **web**: BreadcrumbList JSON-LD from a page trail on every page
- add the Astro frontend with root and country pages
- write _data/root.json for the root and country pages
- add the site_data asset
- write site data from a GTFS zip

### Fix

- **pipeline**: store each route line's last service date instead of an expired flag
- **web**: translate route section stops and list each stop name once
- split globe lines at vertices at 0,0 before tiling
- **pipeline**: retry any failed site after a week instead of every run
- **pipeline**: cap the time of sites run alone too
- **pipeline**: kill a site's worker after TIMETABLE_SITES_WORKER_TIMEOUT seconds
- **data**: read stop_areas.txt by stop, so v2 stopAreas list each stop's areas
- **data**: keep a route file's trips in trips.txt order, which equal timetable columns keep
- **web**: join a page's sentences with no space in Japanese and Chinese
- keep index columns of site data whose every value is 0
- tile routes when retired shard partition keys have materializations

### Refactor

- delete the Python page build
- **pipeline**: drop the Astro page render from Dagster
- **web**: escapeHtml and route-open events in their own modules, and island text drops doubled periods
- **web**: catalog-free text helpers, so days.ts stays out of the catalogs
- **web**: route badge text color from web-common's routeTextColor
- rename check.error_other to check.error_request
- move route grouping and line helpers to a data package

### Perf

- **web**: revalidate a cached site page against its index.json alone
- search only a route's own trips for its timetables and preload the worker module
- parse map tiles on up to 4 workers, hit layer shares the lines' bucket

## v0.35.0 (2026-12-10)

### Feat

- **route**: fold timetable days that do not run today
- **map**: one hover and click for lines, vehicles and stops, no popups
- **ui**: draw page titles through web-common's portal tooltip
- **map**: web-common v10.1.0 route label pills, a click on a label opens its route
- **map**: route names along the system and route map lines
- **root**: list every feed with no search, search.json after the globe's first view
- **root**: globe's first view fits the whole sphere in the map box
- **maps**: one lines map for the globe and the feed page system map
- **root**: globe's feed counts move into the results header
- **root**: tighter landing page with the globe's toggles and counts over the map
- **root**: country pages linked from the footer instead of a list under the globe
- **root**: globe names feeds on hover and narrows the feed list on click and zoom
- **root**: site.json and search.json say which globe lines a site has
- **root**: daily routes.pmtiles from every site's lines, keyed by slug
- **root**: globe hides expired routes, a toggle shows them
- **maps**: each built site writes its route lines for the globe
- **root**: globe shows shape lines only, a toggle adds stop-to-stop lines
- **root**: globe of route lines from routes.pmtiles, filtered by the search
- **sources**: every entry accounted for, per catalog

### Fix

- **route**: scroll to the leftmost running trip, reserve the map's height while a route loads
- **map**: labels take the pointer first, route opens scroll their timetables
- **map**: system map names in each page set's language
- **sources**: drop noCurrentUrl and word the noUrl and kept groups for rows without a link

### Refactor

- **root**: globe hit layer uses web-common's ROUTE_HIT_WIDTH

## v0.34.0 (2026-12-02)

### Feat

- **sources**: show only the two charts, without the catalog, outcome, overlap and join tables

## v0.33.0 (2026-12-02)

### Feat

- **sources**: what each catalog adds and which catalogs list a feed, by level

## v0.32.1 (2026-12-01)

### Fix

- **catalog**: a moved feed hands its slug to a new feed it moved into

## v0.32.0 (2026-12-01)

### Feat

- **pipeline**: build sites that needed the whole memory cap alone from the start

### Fix

- **pipeline**: skip feeds that ran out of memory alone until they change
- **timetable**: show an exact_times window over 60 departures as one headway column

## v0.31.0 (2026-11-30)

### Feat

- **catalogs**: Transitous rows link their region file and are credited, gtfszone dropped, footer credits every catalog and the feed-list mirror

## v0.30.0 (2026-11-30)

### Feat

- **overlaps**: per agency, the other feeds as country page rows with the segments and stops in both
- **overlaps**: agencies with a fingerprint score read as overlapping service, the rest as listed by name

### Fix

- **overlaps**: shorter agency and score lines

## v0.29.0 (2026-11-26)

### Feat

- **service**: horizon starts on the Monday of the build's week

### Perf

- **publish**: stale files from the previous manifest instead of listing the slug

## v0.28.0 (2026-11-25)

### Feat

- **pages**: overlap hatnotes from feeds.json overlaps on index, feed and route pages, zip sha256 on the feed card
- **flex**: GTFS-Flex areas, location groups, windows and booking rules on route pages
- **root**: sources page from source-stats.json, per catalog counts, outcomes, overlap and joins, in every UI language
- **root**: slim search.json built with the root
- **root**: search every catalog feed with state, realtime and no-country filters

### Fix

- **pages**: overlap notes say agencies are listed in other feeds, not that their service is
- **root**: include daisyUI table on the sources page, numeric headers right-aligned

## v0.27.0 (2026-11-24)

### Feat

- **pipeline**: run every shard after feed-catalog's published_artifacts instead of the 11:00 UTC schedule

## v0.26.0 (2026-11-23)

### Feat

- **pipeline**: build sites from feed-catalog's gtfs-zips store, download only feeds without a stored zip; feed-fetch v0.7.0

## v0.25.1 (2026-11-22)

### Fix

- **pipeline**: read the locality file with the schedule bucket's ZIPS_S3 keys, feed-fetch v0.4.0

## v0.25.0 (2026-11-22)

### Feat

- **places**: municipality place tags from a localities file, feed-fetch v0.2.0
- **feed-pages**: a page for every catalog feed with URL checks, catalog rows and licenses
- **templates**: route map insets show live vehicles from the route's one poll
- **templates**: vehicles drawn as in web-common, shrunk by a crowd scale where they crowd

### Fix

- **templates**: vehicles in a white and dark ring alike, arrow halo fits its size, route colors not swapped for contrast
- **templates**: fare zone names wrap in stop cells and fare charts instead of being cut
- **templates**: insets laid out before the maps load, vehicles shrink by the area they occupy
- **templates**: maps keep their height while loading, live line over the map, mode chips in the page
- **templates**: route accordion chevron centered at the summary's right edge
- **templates**: stop code, platform, zone and notes follow the stop name inline

## v0.24.0 (2026-11-20)

### Feat

- **pipeline**: tag sites runs gtfs.zone/memory: heavy

## v0.23.2 (2026-11-19)

### Refactor

- reader rows, facts, places, languages and the worker pool from gtfs-zone-feed-fetch

## v0.23.1 (2026-11-19)

### Fix

- **pages**: fares, translations and language codes no longer fail a site

## v0.23.0 (2026-11-18)

### Feat

- **content**: stop location, place and place tags in the content report
- **reader**: read only trips whose service runs in a route's window
- **build**: build_site reads the zip from bytes or a binary file
- **i18n**: Dutch UI catalog
- **i18n**: Swedish UI catalog
- **i18n**: Finnish UI catalog
- **i18n**: German UI catalog
- **i18n**: Polish UI catalog
- **i18n**: Spanish UI catalog
- **i18n**: Italian UI catalog
- **i18n**: Japanese UI catalog
- **i18n**: root and country pages in each UI language, picker, hreflang and sitemap alternates
- **i18n**: translations.txt applied to each page set's feed text, kana readings beside stop names
- **i18n**: a page set per feed language with picker, hreflang and sitemap alternates
- **i18n**: root, country and error pages through the catalogs, root.js text as JSON
- **i18n**: gettext catalogs for en and fr, dates and lists from Babel
- **i18n**: read feed_lang, agency_lang and translations.txt, feed languages in the content report
- **fares**: site fares page with every fare by network or agency and transfers in words
- **fares**: Fares v2 on route pages, by area with media and timeframes
- **fares**: zone fare charts and zone badges on route pages
- **fares**: flat Fares v1 card on route pages
- **reader**: read stop zones and Fares v1 and v2 tables
- **live**: one white border for vehicle dots and arrows
- **maps**: route map stops never overlap, insets where they reveal hidden stops
- **timetable**: block continuations as lettered column notes
- **live**: mark each running trip's next stop instead of the live edge
- **timetable**: stop codes, platforms, block continuations and per-day validity
- **timetable**: show every stop, dim approximate times, one system map line width for all modes

### Fix

- **pages**: service range and table dates from the calendars, feed_info dates shown beside them
- **i18n**: fi, sv and nl route titles and intros start with a word, not the lowercase mode
- **i18n**: day labels inside trip notes start lowercase where weekday names do
- **i18n**: stand-alone weekday names, tests follow the set of UI catalogs

### Perf

- **pipeline**: stream each download to a temporary file
- **reader**: thin shapes with Douglas-Peucker as they are read
- **reader**: share repeated stop ids, times and trip strings
- **service**: index service_ids by date once per feed, drop unused calendars on read

## v0.22.3 (2026-11-14)

### Fix

- **publish**: retry out-of-memory sites alone with the whole memory cap

## v0.22.2 (2026-11-14)

### Fix

- **map**: fetch realtime feeds through cors.gtfs.zone

## v0.22.1 (2026-11-13)

### Fix

- **publish**: upload only changed root files and fewer threads per site

## v0.22.0 (2026-11-13)

### Feat

- **publish**: skip date-only page changes and upload in parallel

## v0.21.2 (2026-11-11)

### Fix

- **titles**: name the town for sites that share a feed name

## v0.21.1 (2026-11-05)

### Fix

- **docker**: install git in the builder for the gtfs-zone-vocab git dependency

## v0.21.0 (2026-11-05)

### Feat

- route modes from gtfs-zone-vocab, with coach, air, taxi and misc modes

## v0.20.0 (2026-11-05)

### Feat

- **pipeline**: bucket over obstore instead of boto3

## v0.19.1 (2026-11-05)

### Fix

- **timetable**: show every stop for extended rail, metro, tram and ferry route types

## v0.19.0 (2026-11-04)

### Feat

- agency search, world map and region maps on the root pages
- live times in timetables, rt-viewer style vehicles with popups

### Fix

- **maps**: scale vehicles with zoom, small but visible zoomed out
- **maps**: fetch rt.gtfs.zone vehicles without the CORS proxy

## v0.18.1 (2026-11-03)

### Fix

- **maps**: fetch rt.gtfs.zone vehicles without the CORS proxy

## v0.18.0 (2026-11-03)

### Feat

- MapLibre route and system maps with a route accordion

## v0.17.0 (2026-10-28)

### Feat

- link the GitHub repo from the header

## v0.16.0 (2026-10-28)

### Feat

- **seo**: name the state, province or country a feed runs in in titles, descriptions and JSON-LD

### Fix

- **catalog**: redirect a moved feed's slug to the feed it joined
- **deps**: upgrade packages with published security advisories

## v0.15.0 (2026-10-25)

### Feat

- **build**: merge routes that share agency, type, names and colors
- **seo**: build a site with the same zip as another as not indexed
- **seo**: add an index site option, set from catalog.index_countries
- **seo**: noindex expired routes and fully expired sites, and leave them out of the sitemap

## v0.14.0 (2026-10-17)

### Feat

- **reader**: treat a route_color shared by every route as no color

## v0.13.0 (2026-10-10)

### Feat

- **catalog**: take feeds from every country, with romanized slugs and aliases
- add a per-site locale option with French page text

## v0.12.1 (2026-10-02)

## v0.12.0 (2026-10-01)

### BREAKING CHANGE

- the module is now gtfs_zone_timetable_sites

### Refactor

- rename the package to gtfs-zone-timetable-sites

## v0.11.1 (2026-10-01)

## v0.11.0 (2026-09-30)

### Feat

- **maps**: split system maps into local and long-route maps by grid density

## v0.10.1 (2026-09-29)

### Fix

- **root**: label feeds that built with no routes as having no routes

## v0.10.0 (2026-09-29)

### Feat

- **root**: list every file with its source, date range and status; keep expired routes

## v0.9.0 (2026-09-29)

### Feat

- build whole catalog feeds, group routes and maps by mode, show feed status

### Fix

- **timetable**: keep time cells under the sticky stop column

## v0.8.0 (2026-09-29)

### Feat

- **footer**: credit the publisher, license and catalogs
- **content**: publish a per-site content report and skip known-bad feeds
- **colors**: hash a color for routes without route_color

### Fix

- **timetable**: draw the stop rail above table rows

## v0.7.0 (2026-09-29)

### Feat

- **catalog**: build sites from geometry-car feeds.json in shards

## v0.6.0 (2026-09-29)

### Feat

- **maps**: label trip ends and caption stops on hover

## v0.5.0 (2026-09-29)

### Feat

- **seo**: sitemap, IndexNow, amenity legend, multiday service and page updates

## v0.4.0 (2026-09-28)

### Feat

- **root**: brand color dot per agency

## v0.3.0 (2026-09-28)

### Feat

- **timetable**: branching rail strip and one-cell dwell times

### Fix

- **pipeline**: serve svg as image/svg+xml, rebuild every site on a new version

## v0.2.0 (2026-09-28)

### Feat

- dev command, basemap styles, clickable system map and logo
- dagster pipeline publishing sites to the bucket
- timetables, route and home pages, SVG maps and page size report
- scaffold package, config, build and serve CLI
