// Site data read at render, from DATA_DIR (default web/.data): the bucket's
// _data/ tree, as `pnpm pull-data` or `timetable-sites data` writes it.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import type {
  CatalogView,
  FeedFares,
  FeedSummary,
  RedirectsData,
  RouteData,
  RootCountry,
  RootData,
  RootSite,
  SourcesData,
} from '../../schema/site-data';
import { DATA_SCHEMA } from '../../schema/site-data';

export const DATA_DIR = process.env.DATA_DIR ?? join(process.cwd(), '.data');

function readData<T extends { schema: number; kind: string }>(path: string, kind: string): T {
  const doc = JSON.parse(readFileSync(join(DATA_DIR, path), 'utf8')) as T;
  if (doc.schema !== DATA_SCHEMA || doc.kind !== kind) {
    throw new Error(`${path}: schema ${doc.schema} ${doc.kind}, want ${DATA_SCHEMA} ${kind}`);
  }
  return doc;
}

const EMPTY_ROOT: RootData = {
  schema: DATA_SCHEMA,
  kind: 'root',
  countries: [],
  counts: { noLine: 0, stopLinesOnly: 0, noPlace: 0 },
};

let root: RootData | undefined;

/** root.json, or no countries when it has not been pulled. */
export function rootData(): RootData {
  root ??= existsSync(join(DATA_DIR, 'root.json'))
    ? readData<RootData>('root.json', 'root')
    : EMPTY_ROOT;
  return root;
}

export function countrySites(country: RootCountry): RootSite[] {
  return country.subdivisions.flatMap((group) => group.sites);
}

/** sources.json, or undefined when it has not been written. */
export function sourcesData(): SourcesData | undefined {
  return existsSync(join(DATA_DIR, 'sources.json'))
    ? readData<SourcesData>('sources.json', 'sources')
    : undefined;
}

/** redirects.json's aliases, none when it has not been written. */
export function redirectsData(): RedirectsData['aliases'] {
  return existsSync(join(DATA_DIR, 'redirects.json'))
    ? readData<RedirectsData>('redirects.json', 'redirects').aliases
    : {};
}

/** The slugs with site data: directories holding a catalog.json. */
export function siteSlugs(): string[] {
  if (!existsSync(DATA_DIR)) {
    return [];
  }
  return readdirSync(DATA_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(DATA_DIR, entry.name, 'catalog.json')))
    .map((entry) => entry.name)
    .sort();
}

export interface SiteFiles {
  slug: string;
  catalog: CatalogView;
  /** null for a feed the catalog lists without a built site. */
  summary: FeedSummary | null;
  /** Only for a feed with fares or a fares error. */
  fares?: FeedFares;
}

function optional<T extends { schema: number; kind: string }>(path: string, kind: string): T | undefined {
  return existsSync(join(DATA_DIR, path)) ? readData<T>(path, kind) : undefined;
}

/** A site's catalog view, and its summary and fares once the feed was built. */
export function siteFiles(slug: string): SiteFiles {
  return {
    slug,
    catalog: readData<CatalogView>(join(slug, 'catalog.json'), 'catalog'),
    summary: optional<FeedSummary>(join(slug, 'summary.json'), 'summary') ?? null,
    fares: optional<FeedFares>(join(slug, 'fares.json'), 'fares'),
  };
}

export interface SiteData extends SiteFiles {
  /** Route files by key, in summary order. */
  routes: Map<string, RouteData>;
}

// The last site read: its page sets render one after another, and a large
// feed's route files are too big to keep every site's.
let last: SiteData | undefined;

/** A site's files and every route file. */
export function siteData(slug: string): SiteData {
  if (last?.slug === slug) {
    return last;
  }
  const files = siteFiles(slug);
  const routes = new Map<string, RouteData>();
  for (const route of files.summary?.routes ?? []) {
    routes.set(route.key, readData<RouteData>(join(slug, 'routes', `${route.key}.json`), 'route'));
  }
  last = { ...files, routes };
  return last;
}
