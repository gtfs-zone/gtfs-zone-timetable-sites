# Frontend rewrite: site data, feed pages and the split from Python

History: the split is done. The Python page build is deleted; the pipeline writes only site data and `web/` renders every page.

The design later steps implement (plan item 20, steps 20c to 20e). The
decision is org-root ADR 0013: Python makes site data, TypeScript (Astro
static output, islands, gtfs-zone-web-common) makes pages, they release
apart, one page per feed with no route pages, and nothing stored depends
on the build date.

Sections marked **Proposed, pending agreement** need the maintainer's
agreement before code depends on them; the rest of the design assumes the
proposal.

Contents:

1. [Day types without today](#1-day-types-without-today)
2. [The feed page](#2-the-feed-page)
3. [Site data](#3-site-data)
4. [i18n](#4-i18n)
5. [Bucket layout, sitemap and SEO](#5-bucket-layout-sitemap-and-seo)
6. [Where the code goes](#6-where-the-code-goes)
7. [Steps](#7-steps)

## 1. Day types without today

**Agreed (2026-12-13): option B.**

Today `site_timetables` makes day types (`gtfs/service.py` `day_types`)
over `horizon_days` (28) from the Monday of the build week. The feed page
HTML must now name each route's day types, trip counts and first and last
trips without a build date. The timetables themselves are still made in
the browser over `horizon_days` from today, exactly as now (see
[Timetable island](#timetable-island)); this section is only about the
date-free text.

### Options

Measured with today's `day_types` (Python) on the cached example zips,
per route group:

| | A: first window | B: whole service, typical day | C: periods |
|---|---|---|---|
| Dates | first `horizon_days` of each route's service, from the Monday of its first week | every date of the route's service | the service split at calendar.txt start and end dates, day types per part |
| MBTA D and E (Green Line) | "Monday, Tuesday, Wednesday, and Friday": a holiday Thursday falls in the first 28 days | "Weekday" | as B (one period) |
| SNCB, an IC route | no regular day type, 7 exceptions | "Weekday", "Weekend", 16 exceptions | no calendar.txt boundaries (calendar_dates only), so one period or a new rule to cut it |
| Toei | same as B | Weekday / Weekend, or Weekday / Saturday / Sunday | as B |
| Time, Python, whole feed | Toei 0.1 s, MBTA 1.7 s, SNCB 0.5 s | Toei 1.9 s, MBTA 2.3 s, SNCB 3.6 s | more than B |
| Exception day types | MBTA 52, SNCB 754 | MBTA 43, SNCB 2,603 (about 3 per route) | |

- **A** is what the code does now with a fixed start, so it is cheap and
  needs no new rule. But the first weeks of a feed are its least typical:
  a feed published before a holiday names its holiday week as the regular
  schedule, and a feed carrying past service describes the past.
- **B** runs the same `day_types` (MERGE_SIMILARITY clustering, the most
  common cluster on each weekday is its regular schedule, ties to the
  earliest) over the route's whole service. It needs no new number. A
  calendar with a placeholder end (2050) makes the far future count most;
  that is the feed as it is. The cost is bounded by grouping dates by the
  set of services active on them, which gives the same clusters: distinct
  sets over service days are Toei 3 of 406, MBTA 22 of 37, SNCB 292 of
  320, VRR 218 of 224.
- **C** is closest to a printed timetable for seasonal feeds, but a
  calendar_dates-only feed (SNCB: nearly every date has its own service
  set) has no period boundaries, and cutting it needs a new threshold.
  It also multiplies the text.

### Decision: B, with counts from the typical day

Day types are made over each route group's whole service (first to last
date any of its services runs), with today's algorithm unchanged. On the
page:

- **Regular day types** in weekday order, each with its trip count and
  first and last trip **of its typical day**: the trip set that runs on
  the most of the day type's dates (earliest on ties). A cluster's union
  of trips over a whole year overstates it: SNCB's S2 Saturday cluster
  holds 427 trips, while a Saturday runs 64; MBTA's Red Line weekday
  union is 483, its typical weekday 474.
- **Exception day types** (regular on no weekday) by name only, with
  `exception_name` over the route's service dates ("Thu, Nov 26",
  "Weekday, Jul 1 to Aug 31").
- First and last trips as `trip_span` does today (a frequency column's
  last start is its last headway), as clock labels ("5:16 AM",
  "12:47 AM +1").

The same function, run in the browser over the window from today, gives
the timetables; run at render over the whole service, it gives the text.
It lives once, in web-common (see [Where the code goes](#6-where-the-code-goes)).

Agreed with it, since both depend on today:

- The page-level `noindex` rules that need a date go: "every route has
  expired" and "the catalog feed has been down more than
  `NOINDEX_DOWN_DAYS`". A feed whose service ended is still the right
  answer to "<agency> GTFS". `noindex` stays for date-free reasons: the
  site's `index: false`, a feed with no name.
- "Expired", "upcoming", "expiring" and "ended on" badges (route, root and
  country rows, overlap rows) are set in the browser from the dates in
  the HTML.

## 2. The feed page

One page per feed and page set (language): `/<slug>/` for the default
language, `/<slug>/<lang>/` for the others. It replaces the index and all
route pages, and is written to answer "MBTA GTFS", "MBTA schedule" and
"when does the Red Line run in Boston". Every number comes from the feed
(no invented prose); text is in the page set's language, from the feed's
translations where it gives them.

Inputs at render: `summary.json`, `catalog.json`, every
`routes/<key>.json` (for the route sections) and `fares.json` of the
site (see [Site data](#3-site-data)).

### Head

| Element | Key and English text | Values |
|---|---|---|
| `<title>` | `page.title_place`: "{site} schedules, timetables and GTFS - {place}" | `site`: the site title (`site_title`: configured title, else up to 3 agencies by routes run, "and N others", else the catalog name) |
| | `page.title` (no place): "{site} schedules, timetables and GTFS" | `place`: the place label (`place_label`: locality and region, or the configured `locality`) |
| `<meta name="description">` | `page.description_one` / `_other`: "{site} schedules for {count} {modes} route(s) in {place}: when each route runs, its first and last trips, its stops, and the GTFS feed." | `modes`: `modes_text` (lower case, "bus, subway and train") |
| | `page.description_noplace_one` / `_other`: the same without "in {place}" | |
| `<link rel="canonical">` | the page's own URL | |
| hreflang | one per page set plus `x-default` (the default set), as now | |
| JSON-LD | `BreadcrumbList` (root, country, feed; 17c), the place (`place_jsonld`), and a `Dataset` for the GTFS feed | see [JSON-LD](#json-ld) |

Example (MBTA, English, with its place label as an illustration): "MBTA
and Cape Cod Regional Transit Authority schedules, timetables and GTFS -
Boston, Massachusetts".

### Body, in order

```html
<h1>{site}</h1>
<p class="lede">{page.h1_sub}</p>
```

- `page.h1_sub`: "Schedules and timetables in {place}" (`page.h1_sub_noplace`:
  "Schedules and timetables"). The h1 keeps the bare title so the header,
  breadcrumbs and h1 agree.

**Opening facts paragraph** (one `<p>`, sentences joined by a space, each
left out when its value is missing):

1. `page.facts_routes`: "The feed has {routes} in {place}." where
   `routes` is `join_and` of `page.mode_routes_one` / `_other` per mode in
   MODE_ORDER: "{count} {mode} route(s)" (`mode` from `mode.<name>`).
   Without a place: `page.facts_routes_noplace`: "The feed has {routes}."
   Example from the MBTA zip's route groups: "The feed has 5 light rail
   routes, 3 subway routes, 14 train routes, 342 bus routes and 8 ferry
   routes in Boston, Massachusetts."
2. `page.facts_agencies`: "They are run by {agencies}." (one agency:
   `page.facts_agency`: "They are run by {agency}."), all agencies by
   routes run.
3. `page.facts_service`: "The timetables in the feed run from {start} to
   {end}." from `summary.service` (`long_date`).
4. `index.feed_info_valid` (kept): "The feed says it is valid {range}."
   when feed_info's dates differ from the calendars'.
5. `page.facts_gtfs`: "The GTFS feed has {routes} routes, {stops} stops and
   {trips} trips." from `summary.counts`.

Then, kept from the index: the overlap hatnote (`overlap.part_of`,
`overlap.holds`, the shares link), the fares page link (`fares.link`),
the system map card (an island, empty in the HTML apart from its heading
`index.map` and the mode buttons) and the route filter row.

**Route sections**: grouped by mode (`<h2 id="{mode anchor}">` with
`mode_groups` headings when there is more than one mode), each route group
in summary order:

```html
<section class="route" id="r-{key}" data-route-key="{key}" data-start="{start}" data-end="{end}">
  <h3><span class="badge" style="...">{badge}</span> {name}</h3>
  <p>{intro}</p>
  <ul class="days">
    <li>{day line}</li> ...
  </ul>
  <p>{page.other_dates}</p>
  <p>{index.valid}</p>
  <p>{fare line}</p>
  <details class="stops">
    <summary>{page.stops_count}</summary>
    <p>{stop names}</p>
  </details>
  <a class="btn" href="#r-{key}" data-timetable="{key}">{page.open_timetable}</a>
  <div class="route-timetable" data-timetable-mount="{key}" data-src="/_data/v{DATA_SCHEMA}/{slug}/routes/{key}.json" hidden></div>
</section>
```

- `badge`, `name`, colors: `route_view` as now (short name or long name,
  long name when there is a short one, the agency label for names shared
  across agencies; `badge_colors`).
- `intro`: the kept keys `route.intro_both` ("The {route} {mode} route
  runs between {first} and {last}, with {days} timetables."),
  `route.intro_ends` and `route.intro_days`; `first` and `last` from
  `endpoints` (first and last stop of the busiest direction of the typical
  day of the busiest regular day type), `days` the regular day type names
  (`join_and`, lower case where the locale writes weekdays so).
- `day line`, per regular day type: `page.day_line`: "{day}: {trips}.
  First trip at {first}, last at {last}." with `trips` from the kept
  `route.trips_one` / `_other` ("{count} trips"). One trip:
  `page.day_line_single` (a plain key cannot end in a plural suffix): "{day}: one trip, at {first}." Example, MBTA Red
  Line: "Weekday: 474 trips. First trip at {first}, last at {last}."
- `page.other_dates`: "Also runs on other dates: {days}." with the
  exception day names joined by ", "; left out without exceptions.
- `index.valid` (kept): "Timetables valid {range}." from the route's
  `service` dates.
- `fare line`: `fare.one` / `fare.several` (kept) with `fare_lines`, or
  `fare.by_zone` / `fare.by_stop` naming the zone chart the timetable
  island shows; `fares.unreadable` when the feed's fares failed.
- `page.stops_count_one` / `_other`: "{count} stop(s)". The names are the
  route's stops in the busiest direction's stop order, then any other
  stops of other directions in their order, joined by ", ", each once. A
  flex place shows its name, or its id in `<i>` when the feed gives none.
- The anchor `#r-{key}` keeps today's index anchors working. Opening it
  (click, or loading the page with that hash) makes the timetable island
  fetch the route file and build the timetables in place; day sections
  get anchors `#r-{key}-{day anchor}`.
- `page.open_timetable`: "Timetable"; its label for screen readers
  `page.open_timetable_label`: "Open the timetable of {route}".

**About** card, kept: agency cards (name, website, phone), feed notes
(amenities, flex notes), unknown language codes.

**Overlaps** section, kept as now (`overlap_section`); a row's
expiring or expired dot comes from the browser.

**Feed** card (`feed_details`), from `catalog.json`: state badge and role
chips, editor and viewer buttons, URLs with their check text, facts
(service, publisher, version, contents, size, last modified, zip SHA-256,
feed id), catalog entries, licenses, catalog credits. One change: the
"Last download" fact (`feed.checked`, "{outcome}, checked {date}") only
appears on pages of feeds without a site, and becomes
`page.download_since`: "{outcome} since {date}" from `content.since`,
since `content.checked` moves every day.

**GTFS download**: in the feed card's URL list, and in the footer.

**Footer**:

- `page.generated`: "Generated from the agency's GTFS feed. Check with the
  agency before you travel." (replaces `footer.generated`, which named the
  build date); `page.generated_catalog`: "Generated from the gtfs.zone
  feed catalog and its daily checks." (replaces `footer.generated_catalog`).
- `footer.source`, `footer.feed` (the download link, `rel="nofollow"`),
  `footer.licensed`, `footer.listed`, `footer.more`: kept.

A feed without a site (no zip built) gets the same page with only the
head, h1, feed card, overlaps and footer, from `catalog.json` alone, as
`feed.html` does now.

### JSON-LD

```json
[
  {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": ["root, country, feed"]},
  {"@context": "https://schema.org", "@type": "Dataset",
   "name": "{site} GTFS",
   "description": "{meta description}",
   "url": "{canonical}",
   "creator": {"@type": "Organization", "name": "{publisher}", "url": "{publisher url}"},
   "license": "{first license URL}",
   "temporalCoverage": "{service start}/{service end}",
   "spatialCoverage": {"@type": "Place", "name": "{place}"},
   "distribution": [{"@type": "DataDownload", "encodingFormat": "application/zip", "contentUrl": "{download URL}"}]},
  "place_jsonld as now"
]
```

`Dataset` is what `dataset()` writes for catalog-only pages now, extended
with the zip's facts. No `Event` or `Trip` markup: it would need dates.

### What leaves the HTML

The timetables, their notes and legends, live times, the route and system
maps and the zone fare charts are built by islands. Everything left in
the HTML is date-free, so the page changes only when its data or the
frontend does.

### Timetable island

Opening a route section fetches `/_data/v<DATA_SCHEMA>/<slug>/routes/<key>.json` once
and builds, in the browser:

- the window: `horizon_days` (from `catalog.json`) from the Monday of
  today's week in the feed's timezone, or the feed's first service date
  when later; a route with no service in it gets its last `horizon_days`
  of service (expired, "Ended {date}") or its first (upcoming, "Starts
  {date}"), as `route_windows` does now;
- day types over that window, then the timetables, notes, legends, stop
  numbers and rail lanes, exactly as the Python build does for that date;
- the route map (MapLibre, as now), the zone fare chart and booking rules;
- live times: the trip updates URL from `catalog.json`, trips matched by
  `trips.id`, stops by `stops.parent`.

Without JavaScript the section still has every date-free fact above, and
the GTFS link.

### Page weight

The stop lists are the largest new text. Stop names alone (each route's
distinct names joined by ", "): Toei 1.8 KB, MBTA 302 KB, SNCB 103 KB,
VRR 1.16 MB. They sit in closed `<details>` (in the HTML, indexed, not
laid out). The parity step (20d) measures page bytes before and after for
MBTA and the dev feeds, as 17b asked.

## 3. Site data

Python writes it, TypeScript reads it, and both target one contract:

- [`schema/site-data.schema.json`](../schema/site-data.schema.json): JSON
  Schema (draft 2020-12); the writer's tests validate every file against it.
- [`schema/site-data.ts`](../schema/site-data.ts): the TypeScript types and
  `DATA_SCHEMA`; the Astro project imports them.

`DATA_SCHEMA` is 1. Every file has `schema` and `kind`, and every path is
under `_data/v<DATA_SCHEMA>/` (`data.schema.data_path`). A change a reader
of the old shape would misread bumps `DATA_SCHEMA`, which reruns every
site's data into the new prefix; an added optional field does not. The old
prefix stays until the page server reading it is gone, so either side may
release first.

### Files, under `_data/v<DATA_SCHEMA>/<slug>/`

| File | Kind | From | Rewritten when |
|---|---|---|---|
| `index.json` | `DataIndex` | the others | any other file changes |
| `summary.json` | `FeedSummary` | the zip, `sites.yaml` route filter | zip sha256, `DATA_SCHEMA`, the route filter |
| `routes/<key>.json` | `RouteData` | the zip | as summary |
| `map.json` | `MapData` | the zip | as summary |
| `fares.json` | `FeedFares` | the zip, only with fares or a fares error | as summary |
| `catalog.json` | `CatalogView` | feeds.json entry, overlaps, site options | any of those changes |

And one file for every site, `_data/v<DATA_SCHEMA>/root.json` (`RootData`), written by the
root step from the sites' `site.json` and content outcomes: countries with
their regions (from the bundled boundaries) and a row per site (titles,
source, languages, route count, service dates, whether it is available and
built, its last outcome), plus the root's result counts. Countries carry
their catalog name only; pages name them with `Intl.DisplayNames`. Rows are
ordered available first, then by title; expired, expiring and stale are set
in the browser from the service dates and outcome.

The root step also writes `_data/v<DATA_SCHEMA>/sources.json` (`SourcesData`), the parts of
feed-catalog's `source-stats.json` the sources page shows (its date, feed
count, each catalog's counts and the listings), and `_data/v<DATA_SCHEMA>/redirects.json`
(`RedirectsData`), each old slug with its current slug and the feed and
fares page directories of that site to redirect.

`index.json` lists every file with its sha256 and `hash`, the sha256 of
the sorted `path sha256` lines: the site's **data hash**. The writer is
deterministic (stable order, no timestamps), so a rerun on the same input
writes nothing.

`catalog.json` leaves out fields that change per run without a change of
state (`content.checked`). A state change (up to down) rewrites it and so
re-renders the page: an event, not a daily write.

### Shapes, briefly

- **Route groups.** Routes sharing agency, route_type, names and colors
  are one group (`merge_map` as now): one section, one file. `key` is the
  route slug (`route_slugs`), used as file name and anchor.
- **Whole service.** No window: every trip, and every service as a
  `ServiceRule` (`[first, last, weekdays, added, removed]`, the encoding
  `live.json` already uses).
- **Compact trips.** A `Pattern` is a stop sequence with its
  pickup, drop-off, timepoint and flex columns; a `Profile` is a pattern's
  running times (seconds between timed stops, dwell where arrival differs);
  a trip is a row of the columnar `TripTable`: pattern, profile, start,
  service, direction, headsign, short name, shape, block, accessibility.
  Columns and fields that are empty for every row are left out.
- **Stops** per route file, columnar, with parents, so the island needs no
  other file. `zone` only when the route's fares v1 rules use zones.
- **Fares** per route: v1 attributes and the rules for the group's routes
  and its stops' zones; v2 leg rules of its networks with their products,
  media, areas (and its stops' areas) and timeframes. The whole feed's
  fares, with transfer rules and networks, are in `fares.json` for the
  fares page.
- **Flex**: locations (polygons as encoded polylines), location groups and
  booking rules the group's trips use.
- **Translations**: the translations.txt rows the pages apply
  (`languages.APPLIED`), by normalized language code, table.field and
  record (or `=` field_value). The summary carries agency, route and
  feed_info rows; a route file its own stops, routes and trips. The page
  set's text is made by one `translate()` in TypeScript, as `translate`
  does now.
- **Shapes**: thinned at ROUTE_TOLERANCE (as the reader does now), Google
  encoded polylines; web-common's `util/polyline.ts` decodes them.
- **map.json**: the system map's lines at its tolerance (a line shared by
  routes once, with their indexes) and the stops served by two or more
  routes, with their names; text-free apart from those names and their
  translations.

### Sizes on the example feeds

Built by a throwaway writer of this schema over the cached zips
(`sandbox/cache/`), whole service, gzip level 9. Bytes, raw / gzip.

| Feed | Routes (groups) | Trips | summary.json | map.json | Route files, total | Route file, median | Largest route file |
|---|---|---|---|---|---|---|---|
| Toei train (f-e910f592f4) | 6 | 5,600 | 2,951 / 938 | 3,506 / 1,285 | 586,206 / 69,980 | 97,703 / 13,724 | Oedo Line: 134,724 / 14,475 (839 trips) |
| MBTA (f-1bc83beada) | 372 | 113,707 | 133,004 / 12,104 | 336,867 / 114,440 | 17,157,055 / 1,682,765 | 26,867 / 2,929 | Red Line: 265,919 / 23,961 (4,870 trips) |
| SNCB (f-8a588caf4c) | 834 | 45,082 | 228,810 / 15,453 | 933,307 / 127,690 | 14,292,580 / 1,727,844 | 7,233 / 1,481 | S2: 369,116 / 19,666 (1,120 trips) |
| VRR (f-d29c9e1d7c) | 1,783 | 164,025 | 543,662 / 64,796 | 2,241,656 / 523,140 | 24,056,357 / 4,586,601 | 9,097 / 2,065 | 709: 208,254 / 25,182 (2,908 trips) |

Writer time and peak memory (read and write, one process): Toei 0.8 s,
MBTA 17.8 s and 0.50 GB, SNCB 7.3 s and 0.27 GB, VRR 25.8 s and 0.69 GB.

- Opening a route fetches one file: at most about 25 KB gzip on these
  feeds, against today's route page HTML plus `live.json`.
- Toei's v1 fares are by origin and destination zone: limiting a route's
  rules to its own stops' zones took its files from 2.3 MB to 0.6 MB raw.
- SNCB's largest cost is services: calendar_dates only, a service per
  train pattern (282 in S2), still under 2 KB gzip per file.
- VRR's `map.json` is large because it has no shapes (stop-to-stop lines)
  and many transfer stops; it loads when the map scrolls into view, as
  now.

### Big feeds (item 11)

Per-route files keep what a visitor fetches small whatever the feed size;
the summary grows with the route count (VRR: 65 KB gzip for 1,783). The
writer reads the whole service, not a window, so it holds more trips than
today's build: VRR peaked at 0.69 GB, well under the 2.5 GB worker cap.
For NVBW, Swiss and DELFI the writer runs under the same memory-capped
workers (`pool.py`); if a whole-service read does not fit, it writes
route groups in batches, reading stop_times once per batch, rather than
raising the cap or windowing.

## 4. i18n

### What web-common's format is

`gtfs-zone-web-common/i18n` (v10.1.0):

- A catalog is a plain object: `catalog.en.ts` exports `en` `as const`;
  every other locale is a `Translation<typeof en>` (partial; missing keys
  fall back to English). `defineCatalog(en, { fr, de }, locale?)` returns
  a typed `t(key, vars)`; an unknown key is a type error.
- `{var}` placeholders; numbers are formatted with `Intl.NumberFormat`.
- Plurals are `key_one`, `key_other` (any CLDR suffix: `_zero`, `_two`,
  `_few`, `_many`) called as `t('key', { count })`, picked with
  `Intl.PluralRules`.
- `LOCALES` is `['en', 'fr', 'de']`, and `defineCatalog` only accepts
  translations for those; the active locale comes from the `locale`
  cookie, localStorage or the browser, unless `locale` is passed (the
  server-side rendering path).
- `fmt.ts` formats dates and numbers through cached `Intl` formatters.

### The move

Keys are kept verbatim (`index.title`, `mode.light rail`, `route.trips`).

1. **web-common (20c)**: `defineCatalog` takes the catalog's own locale
   list instead of the apps' `LOCALES`, so sites can define ten
   (en, fr, ja, it, es, pl, de, fi, sv, nl) without adding seven languages
   to every app's switcher. The apps' `LOCALES` and `getLocale` stay.
2. **A one-off converter** (`scripts/po_to_ts.py`, deleted after the
   move) reads each `messages.po` and writes `src/i18n/catalog.<lang>.ts`
   in sites:
   - `msgid` to key, `msgstr` to value, comments to `//` comments.
   - A plural message becomes one key per CLDR category the language has,
     mapped from gettext's `msgstr[i]` with the Babel plural rule over
     sample counts, as `i18n.plural_forms` does now: en and the others
     `_one` / `_other`, fr `_one` (0 and 1) / `_other`, ja `_other` only,
     pl `_one` / `_few` / `_many` and `_other` (the `_many` text, for
     fractions).
   - In plural messages `{n}` becomes `{count}`, and callers pass `count`.
     Non-plural keys keep their names (`footer.license_n` keeps `{n}`).
3. **Sites wrappers** in `src/i18n/`:
   - `t(locale)`: `defineCatalog(en, translations, () => locale)`, one per
     page set at render; the page's locale is the page set's, never the
     visitor's cookie.
   - The END_PERIOD rule (a placeholder followed by "." drops the period
     when its value ends in one) wraps `t`.
   - `tHtml`: escapes the message text and plain values, inserts values
     marked as HTML (links), for `set:html`; templates that pass links
     into a string (`footer.source`, `root.found_through`) use it.
   - Babel to `Intl`: `long_date`, `short_date`, `weekday_date` to
     `Intl.DateTimeFormat` with the same skeletons and `timeZone: 'UTC'`
     on date-only values; `join_and` to `Intl.ListFormat` (conjunction);
     `price` to `Intl.NumberFormat` with `currency`; weekday names from
     `Intl.DateTimeFormat({ weekday: 'long' })`; `size` keeps its keys.
     ICU in Node and Babel's CLDR can differ in small ways (a comma, a
     narrow space); the parity step compares text with those normalized.
4. **Islands** get their strings as JSON in the page
   (`<script type="application/json" id="text">`), as `map_text` and
   `root_text` do now, so `_app/` bundles hold no catalog and stay the
   same for every language.
5. **Tests**: `tests/test_i18n.py` becomes a Vitest test: every key of
   `en` is in every other catalog with a non-empty value (no English
   fallback for a shipped language), and every plural key has every
   category its language needs. Types catch unknown keys.
6. AGENTS.md and README: a new string goes in all ten
   `src/i18n/catalog.<lang>.ts`; the Babel extractors (`babel.cfg`,
   `messages.py`) and `.po`/`.mo` files go.

The new strings of [The feed page](#2-the-feed-page) (`page.*`) are added
in all ten catalogs in the step that renders them.

## 5. Bucket layout, sitemap and SEO

### Layout

| Path | What | Status |
|---|---|---|
| `/` , `/<lang>/` | root page per UI language | unchanged URL |
| `/countries/<cc>/` (and `<lang>/`) | country page | unchanged URL |
| `/sources/` | sources page | unchanged URL |
| `/<slug>/`, `/<slug>/<lang>/` | feed page per page set | unchanged URL, now the only page per feed |
| `/<slug>/fares/`, `/<slug>/<lang>/fares/` | fares page | unchanged URL |
| `/<slug>/<route>/` | route page | **deleted, no redirect** (404) |
| `/<slug>/<route>/live.json` | live times data | deleted: the island reads the route file and `catalog.json` |
| `/<slug>/style.css`, `map.js`, `logo.svg`, `map.json`, `map-text.json` | per-site copies | deleted: `_app/` and `_data/` |
| `/<slug>/site.json` | the root's row for the site | kept, without `generated` and `expired_routes` |
| `/<slug>/content.json`, `/<slug>/manifest.json` | content report, publish manifest | kept |
| `/_data/v<DATA_SCHEMA>/<slug>/` | site data | **new** |
| `/_app/<name>.<hash>.<ext>` | JS, CSS, logo, fonts by content hash | **new**, `Cache-Control: public, max-age=31536000, immutable` |
| `/_lines/`, `/routes.pmtiles`, `/search.json`, `/places.json`, `_shards/`, `_content/`, `slugs.json`, `aliases.json` | as now | unchanged |
| `/_data/timetables/datapackage.json`, `/_data/route-lines/datapackage.json` | each dataset's Data Package descriptor for gtfs.zone/data/, written last by the data code location (README.md) | **new** |
| alias slugs (`/<old>/`) | redirect pages to the new slug | kept for feed pages; their route pages go |

A page links its CSS and islands from `_app/` by their hashed names, and
fetches `/_data/v<DATA_SCHEMA>/<slug>/...` by absolute path from the bucket root.

### Skip key and writes

- The data asset reruns a site when its zip sha256, `DATA_SCHEMA`, route
  filter or catalog view changes, and writes only files whose bytes
  changed.
- The page asset keeps per site the **skip key** (data hash, frontend
  version): the data hash from `index.json`, the frontend version the
  sites release that built `_app/`. Same key, nothing rendered. Otherwise
  it renders the site's pages and uploads those whose bytes changed.
- A frontend release changes the `_app/` hashes in every page, so it
  rewrites each page once (about one write per feed and language), never
  the data.
- Shard state records both keys: `_data/v<DATA_SCHEMA>/_shards/<nn>.json` the data's,
  `_pages/<nn>.json` the pages' (per site its key, each file's sha256 and
  each page's digest and `lastmod`), and `_pages/root.json` the root
  pages'.
- The page key also holds a digest of the site's country in `root.json`
  (its name and its sites' languages), which the feed page's breadcrumb
  reads.

### Sitemap and lastmod

- Sitemap: the root pages, the country pages and the feed pages (each
  page set), with hreflang alternates as now; fares pages as now. No route
  URLs. `index_countries` goes (17d): every feed indexable, except the
  date-free `noindex` reasons.
- **Content digest**: sha256 of the page's text as a search engine reads
  it: `<title>`, meta description, canonical, hreflang links, JSON-LD and
  the text of `<main>` with whitespace collapsed. Markup, class names and
  `_app/` hashes are outside it, so a frontend release that changes only
  markup moves no `lastmod`. A test: re-rendering a site with a different
  `_app/` hash keeps every digest.
- `lastmod` is the date of the run that saw a page's digest change, kept
  in the shard's `_pages/<nn>.json` (`{path: {digest, modified}}`, as
  `page_dates` does now). The sitemap files change only when some
  `lastmod` does.
- **IndexNow**: after a page run, the URLs whose digest changed, as now.
- Canonicals: each page set's own URL. JSON-LD: as in [The feed page](#json-ld),
  BreadcrumbList on every page (17c).

## 6. Where the code goes

### web-common (20c)

What web-common already has, and how sites uses it:

| Need | web-common now | Sites' Python today | Plan |
|---|---|---|---|
| Stop order | `gtfs/route-sequence.ts` (topological sort, LCS matching, cycles handled; `util/scs.ts`) | `timetable.stop_order` (topo sort, LCS fold on cycles) | use web-common; the sites cycle fixtures become its tests |
| Rail lanes, endpoints | `gtfs/route-graph.ts`, `gtfs/route-strip.ts` | `strip.py` (a port) | use web-common; delete `strip.py` |
| Route colors | `gtfs/route-colors.ts` | `colors.py` (hex-exact port), `pages.text_color`, `contrast` | use web-common (`routeColor`, `routeTextColor`, `contrastTextColor`) |
| Service on a date | `gtfs/store/service-calendar.ts` `servicesOn` | `service.Services.active` | new `gtfs/service-rule.ts`: decode `ServiceRule`, active services on a date, first and last date |
| Day types | none | `service.day_types`, `trip_key`, `similarity`, `start_day_offset`, `timezone_shift` | new `gtfs/day-types.ts`, string-free: dates in, `DayType` out, with the typical day |
| Window from today | none | `horizon_start`, `route_windows`, `max_day_shift` | in `gtfs/day-types.ts` |
| Timetable building | none | `timetable.build_timetable`, `branches`, `Blocks`, `trip_columns`, headways | new `gtfs/timetable.ts` over a small `TimetableSource` interface (trips, stop times, frequencies, stop parents), strings left to the caller |
| Polylines | `util/polyline.ts` (decode) | `maps.geo` (encode) | decode in web-common; encode stays Python |
| Mode of a route_type | `gtfs-zone-vocab` families via `route-sort.ts` | `timetable.mode_name`, `MODES` | sites TS keeps its mode names (they pick labels and icons); check against vocab |
| i18n | `i18n/index.ts` (en, fr, de) | gettext | `defineCatalog` over a catalog's own locales |

Tests in web-common: the shared fixtures plus dumps of the example feeds
from today's Python (`timetable-sites dump`) on a fixed date, so the TS
gives the same tables.

### Sites TypeScript (20d)

| Python today | TS home in sites | Notes |
|---|---|---|
| `service.day_name`, `weekday_name`, `exception_name`, `span_label`, `trip_note`, `day_notes`, `missing_label`, `valid_label` | `src/text/days.ts` | strings are sites' (`days.*`, `note.*`, `day.*`) |
| `pages.py` views: `table_view`, `day_views`, `cell_view`, `clock`, `clock_label`, `minute_steps`, `note_letter`, `hour_shading`, `headsign_spans`, `distinct_titles`, `stop_numbers`, `ordered_days`, `trip_span`, `endpoints`, `route_view`, `mode_groups`, `badge_colors`, `feed_amenities`, `booking_views`, `flex_notes`, `continuation` | `src/views/*.ts` | used at render (route sections) and in the timetable island |
| `fares.py` (`route_fares`, `v1_route_fares`, `v2_route_fares`, `site_fares`, `transfer_rules`) and `pages.fare_*`, `zone_labels`, `transfer_text`, `legs_text` | `src/fares/*.ts` | one consumer; reads `fares` of a route file or `fares.json` |
| `feedpage.py` (`feed_view`, `role_views`, `check_text`, `fact_rows`, `overlaps_view`, `editor_url`, `viewer_url`) | `src/views/catalog.ts` | from `catalog.json` |
| `languages.translate`, `build.stop_readings` | `src/text/translate.ts` | over `Translations` |
| `maps.geo.route_data` (stop numbers, end stops, draw rank) | `src/islands/route-map.ts` | from the route file and the tables |
| `maps.geo.system_data`, `system_text` | Python writes `map.json`; `src/islands/system-map.ts` reads it | |
| `status.site_status`, `site_row` | `src/views/status.ts` (browser) | today-dependent |
| `sources.sources_page` | `src/views/sources.ts` | from `source-stats.json` at render |
| `build.build_root`, `country_groups`, `search_feeds`, root and country pages | Astro pages | search index stays Python if the data asset writes it, else TS at render |
| `i18n.py`, `render.py`, `messages.py`, `templates/*.html` | `src/i18n/`, Astro layouts and components | Tailwind and daisyUI kept |
| `src/js/*.ts` (map, globe, lines map, live times, realtime, vehicles, search, route list) | `src/islands/` | moved as is, then fed from `_data/` |

### Stays Python

`gtfs/reader.py`, `facts.py`, `places.py`, `catalog.py`, `config.py`,
`pool.py`, `languages.feed_languages`, `build.merge_map`, `route_order`,
`route_slugs`, `route_labels`, `slugify`, `tidy`, `service_rule`,
`maps.geo` lines (`kept`, `simplify`, `tolerance`, `lines_of`,
`feed_lines`, `lines_kind`) moved to a `data/` package, `pipeline/`
(assets, bucket, sitemap XML, IndexNow, Gatus). New: `data/writer.py`
(zip to site data) and `data/summary.py`.

Deleted at cutover (20e): `build.py`'s page half, `pages.py`, `render.py`,
`templates/`, `timetable.py`, `strip.py`, `colors.py`, `maps/` (after its
lines code moves), `i18n.py`, `messages.py`, `locales/`, `status.py`,
`sources.py`, `feedpage.py`, `fares.py`.

The plan's "SVG route and system maps (with label placement and map
splitting)" no longer applies: main draws both with MapLibre
(`src/js/route-map.ts`, `system-map.ts`, `lines-map.ts`), and those move
as islands.

## 7. Steps

Each step is one branch and one agent; tests and hooks pass at each.

### 20c, web-common

1. **i18n locales**: `defineCatalog` over the catalog's own locale list;
   tests; release.
2. **Service rules and day types**: `gtfs/service-rule.ts`,
   `gtfs/day-types.ts` (day types, typical day, window from today,
   timezone shift); tests on the shared fixtures and on dumps of the four
   example feeds made with today's Python on a fixed date.
3. **Timetable building**: `gtfs/timetable.ts` over `TimetableSource`,
   using `route-sequence.ts` for stop order;
   tests against `timetable.to_text` dumps of the sites fixtures and the
   example feeds.
4. **Strips and colors parity**: tests that `route-graph` / `route-strip`
   and `route-colors` give what `strip.py` and `colors.py` give on the
   sites fixtures; fix web-common where they differ. Release; sites pins
   the tag.

### 20d, sites

1. **Data writer**: `data/` package writing the files of [Site data](#3-site-data)
   from a zip and a `Site`; `timetable-sites data --zip X --out DIR`;
   tests validate every fixture's output against the JSON Schema and that
   a second run writes byte-identical files.
2. **`site_data` asset**: per shard, in memory-capped workers; reruns on
   sha256, `DATA_SCHEMA`, route filter or catalog view; uploads changed
   files; keeps the content report, `_lines/` and `routes_tiles`. Runs
   next to today's build until cutover.
3. **Astro skeleton**: `web/` (pnpm workspace member), Tailwind and
   daisyUI, base layout from `base.html`, catalogs converted (section 4),
   root and country pages from data; `pnpm pull-data <slug>...` (read-only
   key) into `web/.data/`.
4. **Feed page**: head, facts paragraph, route sections with day types
   over the whole service, stops, fare lines, feed card, overlaps,
   JSON-LD, footer; the `page.*` strings in all ten catalogs.
5. **Timetable island**: fetch the route file on open, window from today,
   tables, notes, live times (from `catalog.json` trip updates URL),
   route map, zone fare chart; a test that on a fixed date it gives the
   same tables as the Python build for the example feeds.
6. **System map and root islands**: move `src/js/` into `src/islands/`,
   fed from `map.json`, `search.json` and `routes.pmtiles`.
7. **Other pages**: fares, sources, error, alias redirects.
8. **`site_pages` asset**: Node render per shard, skip key, content
   digests and `lastmod`, sitemap, IndexNow, `_app/` upload; measure a
   full rerender of every site and agree the result before cutover.
9. **`pnpm dev`**: Astro dev server with hot reload over pulled data.
10. **Parity**: a script diffs old page text (feed page plus its route
    pages) against the new feed page per example feed; page weight before
    and after; checked by hand on a phone and a desktop.
