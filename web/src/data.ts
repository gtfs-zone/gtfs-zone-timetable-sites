// Site data read at render through the configured reader (server/config.ts):
// the bucket's _data/v<N>/ over HTTP with DATA_ORIGIN, else DATA_DIR (default
// web/.data) as `pnpm pull-data` or `timetable-sites data` writes it.
import type {
  CatalogView,
  FeedFares,
  FeedSummary,
  GlobeData,
  PagesData,
  RedirectsData,
  RouteData,
  RootCountry,
  RootData,
  RootSite,
  SourcesData,
} from '../../schema/site-data';
import { DATA_SCHEMA } from '../../schema/site-data';
import { DATA_PREFIX, dataReader } from './server/config';
import { partHash, partKey, recordInput } from './render/inputs';
import { recordRead } from './server/reader';

// Where the browser finds the data: the site's own origin unless set.
let publicBase = '/';

/** Points data URLs in pages at `base` (an origin or path ending in `/`). */
export function setPublicDataBase(base: string): void {
  publicBase = base.endsWith('/') ? base : `${base}/`;
}

/** A data file's URL from a page: the same origin serves `/_data/` unless set otherwise. */
export function dataUrl(path: string): string {
  return `${publicBase}${DATA_PREFIX}${path}`;
}

/** A slug or path segment a URL may name: no dots, slashes or empty parts. */
export function isSegment(value: string | undefined): value is string {
  return !!value && /^[\p{L}\p{N}_-][\p{L}\p{N}_.-]*$/u.test(value) && !value.includes('..');
}

async function readDoc(path: string) {
  const doc = await dataReader().read(path);
  recordRead(path, doc);
  return doc;
}

function checkKind(path: string, value: { schema: number; kind: string }, kind: string): void {
  if (value.schema !== DATA_SCHEMA || value.kind !== kind) {
    throw new Error(`${path}: schema ${value.schema} ${value.kind}, want ${DATA_SCHEMA} ${kind}`);
  }
}

async function loadDoc<T extends { schema: number; kind: string }>(path: string, kind: string): Promise<{ value: T; etag: string } | undefined> {
  const doc = await readDoc(path);
  recordInput(path, doc?.hash ?? '');
  if (!doc) return undefined;
  const value = doc.value as T;
  checkKind(path, value, kind);
  return { value, etag: doc.etag };
}

async function load<T extends { schema: number; kind: string }>(path: string, kind: string): Promise<T | undefined> {
  return (await loadDoc<T>(path, kind))?.value;
}

const EMPTY_ROOT: RootData = {
  schema: DATA_SCHEMA,
  kind: 'root',
  countries: [],
  counts: { noLine: 0, stopLinesOnly: 0, noPlace: 0 },
};

/** root.json, or no countries when there is none. */
export async function rootData(): Promise<RootData> {
  return (await load<RootData>('root.json', 'root')) ?? EMPTY_ROOT;
}

/**
 * root.json's entry for the country `key` (lower case), undefined when it has
 * none. A page that reads only this renders again only when the entry changes.
 */
export async function rootCountry(key: string): Promise<RootCountry | undefined> {
  const doc = await readDoc('root.json');
  const root = doc?.value as RootData | undefined;
  if (root) checkKind('root.json', root, 'root');
  const country = root?.countries.find((c) => c.key === key);
  recordInput(partKey('root.json', `country/${key}`), partHash(country));
  return country;
}

export function countrySites(country: RootCountry): RootSite[] {
  return country.subdivisions.flatMap((group) => group.sites);
}

/** sources.json, or undefined when there is none. */
export async function sourcesData(): Promise<SourcesData | undefined> {
  return load<SourcesData>('sources.json', 'sources');
}

/** globe.json: the globe's current tiles and tag table, or undefined when there is none. */
export async function globeData(): Promise<GlobeData | undefined> {
  return load<GlobeData>('globe.json', 'globe');
}

/** redirects.json's aliases, none when there is none. */
export async function redirectsData(): Promise<RedirectsData['aliases']> {
  return (await load<RedirectsData>('redirects.json', 'redirects'))?.aliases ?? {};
}

/** redirects.json's entry for the old slug `old`, undefined when it has none. */
export async function redirectAlias(old: string): Promise<RedirectsData['aliases'][string] | undefined> {
  const doc = await readDoc('redirects.json');
  const data = doc?.value as RedirectsData | undefined;
  if (data) checkKind('redirects.json', data, 'redirects');
  const alias = data && Object.hasOwn(data.aliases, old) ? data.aliases[old] : undefined;
  recordInput(partKey('redirects.json', `alias/${old}`), partHash(alias));
  return alias;
}

/** pages.json's pages, undefined when there is none; the same array while the file is unchanged. */
export async function pagesData(): Promise<PagesData['pages'] | undefined> {
  return (await load<PagesData>('pages.json', 'pages'))?.pages;
}

/** The slugs with site data, for a static build: a directory's listing, else root.json's sites. */
export async function siteSlugs(): Promise<string[]> {
  const reader = dataReader();
  if (reader.slugs) return reader.slugs();
  const root = await rootData();
  return [...new Set(root.countries.flatMap(countrySites).map((site) => site.slug))].sort();
}

export interface SiteFiles {
  slug: string;
  catalog: CatalogView;
  /** null for a feed the catalog lists without a built site. */
  summary: FeedSummary | null;
  /** Only for a feed with fares or a fares error. */
  fares?: FeedFares;
}

/** A site's catalog view, and its summary and fares once the feed was built; undefined for no such site. */
export async function siteFiles(slug: string): Promise<SiteFiles | undefined> {
  if (!isSegment(slug)) return undefined;
  const [catalog, summary, fares] = await Promise.all([
    load<CatalogView>(`${slug}/catalog.json`, 'catalog'),
    load<FeedSummary>(`${slug}/summary.json`, 'summary'),
    load<FeedFares>(`${slug}/fares.json`, 'fares'),
  ]);
  if (!catalog) return undefined;
  return { slug, catalog, summary: summary ?? null, ...(fares ? { fares } : {}) };
}

export interface SiteData extends SiteFiles {
  /** Route files by key, in summary order. */
  routes: Map<string, RouteData>;
  /** Each route file's path and ETag, by key: equal while the file is unchanged. */
  routeTags?: Map<string, string>;
}

// Route files read at once per site: a large feed has hundreds.
const ROUTE_READS = 8;

/** A site's files and every route file; undefined for no such site. */
export async function siteData(slug: string): Promise<SiteData | undefined> {
  const files = await siteFiles(slug);
  if (!files) return undefined;
  const keys = (files.summary?.routes ?? []).map((route) => route.key);
  const loaded: { value: RouteData; etag: string }[] = new Array(keys.length);
  const path = (key: string) => `${slug}/routes/${key}.json`;
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(ROUTE_READS, keys.length) }, async () => {
      while (next < keys.length) {
        const i = next++;
        const doc = await loadDoc<RouteData>(path(keys[i]), 'route');
        if (!doc) throw new Error(`${path(keys[i])}: missing`);
        loaded[i] = doc;
      }
    }),
  );
  return {
    ...files,
    routes: new Map(keys.map((key, i) => [key, loaded[i].value])),
    routeTags: new Map(keys.map((key, i) => [key, `${path(key)} ${loaded[i].etag}`])),
  };
}
