// Site data: the JSON the Python `site_data` asset writes under
// `_data/v<DATA_SCHEMA>/<slug>/` and the TypeScript pages and islands read.
// The JSON Schema for the same files is `site-data.schema.json`; change both
// together and bump DATA_SCHEMA when a reader of the old shape would misread
// the new one. Paths below are under `_data/v<DATA_SCHEMA>/`.
// Design: docs/frontend-rewrite.md.

/** The version every file carries in `schema` and its bucket prefix `_data/v<n>/`. */
export const DATA_SCHEMA = 1;

/** An ISO date, `YYYY-MM-DD`. */
export type IsoDate = string;

/** Days since 1970-01-01. */
export type EpochDay = number;

/** Seconds from noon minus 12 h of the service day, as GTFS times (may pass 24 h). */
export type ServiceSeconds = number;

/** A Google encoded polyline, precision 5, of (lat, lon) points. */
export type Polyline = string;

/**
 * A service's dates, as `service_rule` wrote them for live.json:
 * [first, last, weekdays, added, removed]. `first` and `last` are the
 * calendar.txt range (last < first without a calendar row), `weekdays` seven
 * 0/1 digits from Monday, `added` and `removed` the calendar_dates.txt dates
 * as gaps: the first as an EpochDay, each next one as days after the previous.
 */
export type ServiceRule = [
  first: EpochDay,
  last: EpochDay,
  weekdays: string,
  added: number[],
  removed: number[],
];

/**
 * translations.txt rows the pages apply, by normalized language code, then
 * `table.field` (`stops.stop_name`), then key: the record_id, `record_id`
 * U+001F `record_sub_id`, or `=` and the field_value for rows matched by value.
 */
export type Translations = Record<string, Record<string, Record<string, string>>>;

/** A file's place in `<slug>/`, as `kind`. */
export type DataKind =
  | 'index'
  | 'summary'
  | 'catalog'
  | 'route'
  | 'map'
  | 'fares'
  | 'root'
  | 'sources'
  | 'redirects'
  | 'pages'
  | 'globe'
  | 'globe-tags';

interface DataFile<K extends DataKind> {
  schema: typeof DATA_SCHEMA;
  kind: K;
}

// <slug>/index.json

/** What the site's data is: every other file and its sha256, and their hash. */
export interface DataIndex extends DataFile<'index'> {
  slug: string;
  /** sha256 of the GTFS zip the data was built from; null for a stub. */
  sha256: string | null;
  /** Path under `<slug>/` to the sha256 of its bytes. */
  files: Record<string, string>;
  /** sha256 of `files` as sorted `path sha256` lines: the site's data hash. */
  hash: string;
}

// <slug>/summary.json

export interface FeedLanguages {
  /** The language of the feed's own text: feed_lang, else agency_lang, else `en`. */
  default: string;
  /** Every language a page set is built in, the default first. */
  offered: string[];
  /** Reading codes (`ja-Hrkt`) translations.txt gives stop names in. */
  readings: string[];
  /** Codes the feed uses that are not understood. */
  unknown: string[];
}

export interface FeedInfo {
  publisher: string;
  publisherUrl: string;
  version: string;
  start: IsoDate | null;
  end: IsoDate | null;
  lang: string;
}

export interface DateRange {
  start: IsoDate;
  end: IsoDate;
}

export interface SummaryAgency {
  id: string;
  name: string;
  url: string;
  phone: string;
  timezone: string;
  lang: string;
  /** Route groups the agency runs. */
  routes: number;
}

/** Where the feed's stops are (gtfs-zone-feed-fetch `feed_place`). */
export interface Place {
  locality: string | null;
  region: string | null;
  country: string | null;
  countryCode: string | null;
  /** Only for a feed within one region. */
  lat: number | null;
  lon: number | null;
}

/** A route group: the routes.txt rows sharing agency, type, names and colors. */
export interface RouteSummary {
  /** Unique slug: the route file's name and the section's anchor (`#r-<key>`). */
  key: string;
  /** The group's route_ids, the first being the one its fields come from. */
  ids: string[];
  agency: string;
  shortName: string;
  longName: string;
  desc: string;
  type: number;
  /** RRGGBB, upper case; null when routes.txt gives none. */
  color: string | null;
  textColor: string | null;
  sortOrder: number | null;
  url: string;
  network?: string;
  /** Agency name added to the name when another agency's route has the same name. */
  label?: string;
  trips: number;
  /** Distinct stops and flex places its trips serve. */
  stops: number;
  /** First and last date any of its services runs; null without one. */
  service: DateRange | null;
}

export interface FeedSummary extends DataFile<'summary'> {
  slug: string;
  sha256: string;
  languages: FeedLanguages;
  feedInfo: FeedInfo | null;
  /** First and last date any service runs, over the whole feed. */
  service: DateRange | null;
  /** Agencies by routes run, most first. */
  agencies: SummaryAgency[];
  counts: { routes: number; trips: number; stops: number };
  place: Place | null;
  fares: { v1: boolean; v2: boolean; error?: string };
  /** GTFS-Flex problems that dropped the Flex part (page note). */
  flexErrors?: string[];
  /** The root globe's lines: from shapes, stop to stop only, or none. */
  lines: 'shapes' | 'stops' | '';
  /** Route groups in route order (route_sort_order, numeric short names, name). */
  routes: RouteSummary[];
  /** For agency, routes and feed_info fields. */
  translations?: Translations;
}

// <slug>/catalog.json

/** The site's options (sites.yaml merged with defaults). */
export interface SiteOptions {
  slug: string;
  title: string | null;
  locality: string | null;
  locale: string | null;
  timeFormat: '12h' | '24h';
  horizonDays: number;
  index: boolean;
  map: 'maplibre' | 'none';
  /** A route filter drops some of the feed's routes. */
  filtered: boolean;
  downloadUrl: string;
  licenses: string[];
  vehiclesUrl: string | null;
  tripUpdatesUrl: string | null;
  /** Only in a stub: why the catalog feed has no timetables. */
  noSite?: NoSite;
}

/**
 * A stub is a catalog feed's data with no timetables: index.json and
 * catalog.json, no summary.json. `filtered`: the catalog filter makes no site
 * of it; `failed`: its site has never built, with the content report's outcome.
 */
export type NoSite = { reason: 'filtered' } | { reason: 'failed'; outcome: string };

export interface Check {
  state: string;
  code?: number | null;
  error?: string | null;
  finalUrl?: string | null;
  since?: string | null;
  neverUp?: boolean;
}

export interface CatalogRow {
  rowId: string;
  kind: string;
  feedId: string;
  name: string;
  operatorName: string;
  catalog: string;
  licenseUrl: string | null;
  urls: Record<string, string>;
  auth: number | string | null;
  check: Check | null;
}

/**
 * The feeds.json entry, as gtfs-zone-feed-catalog's artifacts.py writes it,
 * with every field that changes per run without a change of state left out
 * (`content.checked`).
 */
export interface CatalogFeed {
  feedId: string;
  name: string;
  subtitle?: string | null;
  urls: Record<string, string[]>;
  roleState: Record<string, string>;
  state: string;
  since?: string | null;
  neverUp?: boolean;
  country?: string | null;
  countryCode?: string | null;
  subdivision?: string | null;
  municipality?: string | null;
  staticBytes?: number | null;
  lastModified?: string | null;
  licenses?: string[];
  catalogLinks?: string[];
  auth?: string[];
  content?: Record<string, unknown>;
  rows: CatalogRow[];
  agencies?: string[];
  agencyCount?: number;
}

export interface OverlapSide {
  segments: number;
  segmentsFound: number;
  stops: number;
  stopsFound: number;
}

export interface SharedAgency {
  name: string;
  score: number | null;
  counts: { here: OverlapSide; there: OverlapSide } | null;
}

/** Another catalog feed listing one of this feed's agencies. */
export interface OverlapLink {
  kind: 'contains' | 'containedIn' | 'shares';
  agencies: SharedAgency[];
  name: string;
  place: string;
  /** The other feed's site, when it has one. */
  slug: string | null;
  agencyCount: number;
  /** The other feed's content facts (serviceStart, serviceEnd, routes, ...). */
  content: Record<string, unknown>;
}

export interface CatalogView extends DataFile<'catalog'> {
  site: SiteOptions;
  feed: CatalogFeed | null;
  overlaps: OverlapLink[];
}

// <slug>/routes/<key>.json

export interface GroupRoute {
  id: string;
  agency: string;
  shortName: string;
  longName: string;
  type: number;
}

/**
 * Stops and flex places by index, column by column. A column whose values are
 * all empty is left out; `id` is always there. A row with only an id is a
 * GTFS-Flex location or location group (see `flex`).
 */
export interface StopTable {
  id: string[];
  name?: (string | null)[];
  code?: (string | null)[];
  lat?: (number | null)[];
  lon?: (number | null)[];
  /** Index of the parent station row, null for none. */
  parent?: (number | null)[];
  platform?: (string | null)[];
  /** zone_id, only when the route's fares v1 rules use zones. */
  zone?: (string | null)[];
  wheelchair?: (number | null)[];
  tz?: (string | null)[];
}

/** [start_window, end_window, pickup_booking_rule_id, drop_off_booking_rule_id]. */
export type FlexWindow = [
  start: ServiceSeconds | null,
  end: ServiceSeconds | null,
  pickupBookingRule: string,
  dropOffBookingRule: string,
];

/**
 * The times of trips that share a pattern and their running times: `dep[0]`
 * is 0 and each next entry the seconds after the previous timed stop (null at
 * an untimed stop); `arr` lists [stop index, seconds of dwell] where the
 * arrival is before the departure.
 */
export interface Profile {
  dep: (number | null)[];
  arr?: [index: number, dwell: number][];
}

/** A stop sequence with its per-stop fields, and the running times over it. */
export interface Pattern {
  /** StopTable indexes. */
  stops: number[];
  pickup?: number[];
  dropOff?: number[];
  timepoint?: (number | null)[];
  flex?: (FlexWindow | null)[];
  profiles: Profile[];
}

/** Trips by index, column by column; a column of empty values is left out. */
export interface TripTable {
  id: string[];
  /** Index into `routes`, only for a group of several routes. */
  route?: number[];
  pattern: number[];
  profile: number[];
  /** The first timed stop's time; null for a trip with only flex windows. */
  start: (ServiceSeconds | null)[];
  /** Index into `services`. */
  service: number[];
  direction: (0 | 1 | null)[];
  headsign?: string[];
  shortName?: string[];
  /** Index into `shapes`, -1 for none. */
  shape?: number[];
  block?: string[];
  wheelchair?: number[];
  bikes?: number[];
}

/** [start_time, end_time, headway_secs, exact_times]. */
export type Frequency = [start: ServiceSeconds, end: ServiceSeconds, headway: number, exact: 0 | 1];

export interface FareAttribute {
  id: string;
  agency: string;
  /** Decimal as text, as in the feed. */
  price: string;
  currency: string;
  payment: number;
  transfers: number | null;
  transferDuration: number | null;
}

export interface FaresV1 {
  attributes: FareAttribute[];
  /** [fare_id, route_id, origin_id, destination_id, contains_id]. */
  rules: [string, string, string, string, string][];
}

export interface FaresV2 {
  /**
   * [leg_group_id, network_id, from_area_id, to_area_id,
   * from_timeframe_group_id, to_timeframe_group_id, fare_product_id,
   * rule_priority, transfer_only].
   */
  legRules: [string, string, string, string, string, string, string, number | null, 0 | 1][];
  /** fare_product_id to its rows: [name, fare_media_id, amount, currency]. */
  products: Record<string, [string, string, string, string][]>;
  /** area_id to area_name. */
  areas: Record<string, string>;
  /** stop_id to its area_ids, for the stops of this file. */
  stopAreas: Record<string, string[]>;
  /** timeframe_group_id to [start_time, end_time, service_id] rows. */
  timeframes: Record<string, [ServiceSeconds | null, ServiceSeconds | null, string][]>;
  /** fare_media_id to [name, media_type]. */
  media: Record<string, [string, number]>;
  /**
   * [from_leg_group_id, to_leg_group_id, transfer_count, duration_limit,
   * duration_limit_type, fare_transfer_type, fare_product_id]; only in
   * fares.json.
   */
  transferRules?: [string, string, number | null, number | null, number | null, number, string][];
  /** network_id to network_name; only in fares.json. */
  networks?: Record<string, string>;
}

export interface BookingRule {
  type: number | null;
  priorNoticeMin: number | null;
  priorNoticeMax: number | null;
  priorNoticeLastDay: number | null;
  priorNoticeLastTime: ServiceSeconds | null;
  priorNoticeStartDay: number | null;
  priorNoticeStartTime: ServiceSeconds | null;
  priorNoticeService: string;
  message: string;
  pickupMessage: string;
  dropOffMessage: string;
  phone: string;
  infoUrl: string;
  bookingUrl: string;
}

export interface Flex {
  /** location_id to its name and polygons, each polygon its rings. */
  locations?: Record<string, { name: string; polygons: Polyline[][] }>;
  /** location_group_id to its name and stop_ids (rows of `stops`). */
  groups?: Record<string, { name: string; stops: string[] }>;
  bookingRules?: Record<string, BookingRule>;
}

export interface RouteData extends DataFile<'route'> {
  key: string;
  routes: GroupRoute[];
  /** Every service a trip uses, over its whole range (no window). */
  services: ServiceRule[];
  stops: StopTable;
  patterns: Pattern[];
  trips: TripTable;
  /** Trip index (as text) to its frequencies.txt rows. */
  frequencies?: Record<string, Frequency[]>;
  /** Shapes thinned at ROUTE_TOLERANCE. */
  shapes?: Polyline[];
  fares?: { v1?: FaresV1; v2?: FaresV2 };
  flex?: Flex;
  /** For the stops, routes and trips of this file. */
  translations?: Translations;
}

// <slug>/map.json

export interface MapData extends DataFile<'map'> {
  /** Route keys in summary order; lines and stops refer to them by index. */
  routes: string[];
  /** Lines at the system map's tolerance, a line shared by routes stored once. */
  lines: { r: number[]; c: Polyline }[];
  /** Stops served by two or more routes: [lat, lon, route indexes, stop_id]. */
  stops: [number, number, number[], string][];
  /** Names of `stops`, by stop_id, in the feed's own text. */
  names: Record<string, string>;
  translations?: Translations;
}

// <slug>/fares.json

/** The whole feed's fares, for the fares page; only when the feed has fares. */
export interface FeedFares extends DataFile<'fares'> {
  v1?: FaresV1;
  v2?: FaresV2;
  /** Every route_id of the feed (routes without trips too) to [agency_id, network_id]. */
  routes?: Record<string, [agency: string, network: string]>;
  error?: string;
}

// root.json

/** A site's row on the root and country pages. */
export interface RootSite {
  slug: string;
  /** Title of the default page set. */
  title: string;
  /** Title per page-set language, with several. */
  titles?: Record<string, string>;
  /** Host and path of the feed's download URL. */
  source: string;
  /** Page-set languages, the default first. */
  languages?: string[];
  routes: number;
  /** First and last date of the site's service. */
  service?: DateRange;
  /** False when nothing can be shown whatever the date: never built, an unusable feed, no routes. */
  available: boolean;
  /** True once a page was built from the feed. */
  built: boolean;
  /** Outcome of the last download and build, and its detail (an HTTP status). */
  outcome?: string;
  detail?: string;
}

/** A country's boundary credits, for its page footer. */
export interface BoundaryCredits {
  source: string;
  sourceUrl: string;
  license: string;
  licenseUrl: string;
}

export interface RootSubdivision {
  /** ISO 3166-2 code of the region, "" for a catalog subdivision without one. */
  id: string;
  /** "" for sites with no region. */
  name: string;
  /** Available first, then by title. */
  sites: RootSite[];
}

export interface RootCountry {
  /** Lower-case ISO 3166-1 code, or `other`. */
  key: string;
  /** The catalog's name, for codes without a CLDR name. */
  name?: string;
  boundaries?: BoundaryCredits;
  subdivisions: RootSubdivision[];
}

/** What the root and country pages list; no date in it. */
export interface RootData extends DataFile<'root'> {
  /** By code, `other` last. */
  countries: RootCountry[];
  /** Catalog feeds with no line, with stop-to-stop lines only, with no country. */
  counts: { noLine: number; stopLinesOnly: number; noPlace: number };
}

// sources.json

/** A catalog's counts in source-stats.json. */
export interface SourceCatalog {
  feeds: number;
  /** Entries read, kept, and left out by reason (`spec:<spec>` for another spec's data). */
  read?: number;
  kept?: number;
  excluded?: Record<string, number>;
}

/** The feeds a combination of catalogs lists, by the first level they do not pass. */
export interface SourceListing {
  catalogs: string[];
  feeds: number;
  levels: Record<string, number>;
}

/** What the sources page shows from feed-catalog's source-stats.json. */
export interface SourcesData extends DataFile<'sources'> {
  /** The date source-stats.json was made. */
  generated: IsoDate | null;
  feeds: number;
  catalogs: Record<string, SourceCatalog>;
  listings: SourceListing[];
}

// redirects.json

/** Old slugs that redirect to a current site. */
export interface RedirectsData extends DataFile<'redirects'> {
  /**
   * Old slug to its current slug and the page directories under it to
   * redirect: "" for the feed page, then `<lang>/`, `fares/`, `<lang>/fares/`.
   */
  aliases: Record<string, { to: string; paths: string[] }>;
}

// pages.json

/** A page in each of its languages, as [language, path from the bucket root] pairs. */
export type PagePaths = [lang: string, path: string][];

/** One indexable page, for sitemap.xml and IndexNow. */
export interface PageEntry {
  /** The page in each language, the default (`x-default`) first; one pair for one language. */
  paths: PagePaths;
  /** The date the data the page renders last changed, the same for every language. */
  lastmod: IsoDate;
  /**
   * A stub's feed has been down since this date: the page leaves the index
   * once that is more than 90 days before the request, as `stubIndexable`.
   */
  downSince?: IsoDate;
}

/**
 * Every page search engines may index: the root and country pages, each
 * site's feed and fares pages and each stub's page, by their default path.
 * Pages that are never indexed (sources, redirects, `index: false`, a stub of
 * an unnamed feed, a fares page with only the error) are left out.
 */
export interface PagesData extends DataFile<'pages'> {
  pages: PageEntry[];
}

// globe.json

/**
 * The root globe's current files, paths from `_data/v<DATA_SCHEMA>/`. Both
 * are named by their content and never change, so a page may keep them; this
 * file is what moves.
 */
export interface GlobeData extends DataFile<'globe'> {
  /** routes.pmtiles: layer `routes`, a line per piece of route drawn once, `k` its tag's number in `tags`, `c` the color and `o` the paint order of the topmost route on it (the GTFS editor's `routeSortKey`, higher on top; absent when not known), `z` the latest last service date (YYYYMMDD, 99999999 with none) of any part on it and `zs` of any shape part (absent with none). */
  tiles: string;
  /** The tag table, a GlobeTagsDoc. */
  tags: string;
}

/** The feeds on each of the globe's lines, by the line's `k`. */
export interface GlobeTagsDoc extends DataFile<'globe-tags'> {
  /** Feed slugs. */
  feeds: string[];
  /** [feed number, s (1 a line from shapes.txt, 0 from stop positions), latest last service date as YYYYMMDD or null with none]. */
  parts: [number, 0 | 1, number | null][];
  /** Per `k`, its parts' numbers, topmost first. */
  tags: number[][];
}

export type SiteDataFile =
  | DataIndex
  | FeedSummary
  | CatalogView
  | RouteData
  | MapData
  | FeedFares
  | RootData
  | SourcesData
  | RedirectsData
  | PagesData
  | GlobeData
  | GlobeTagsDoc;
