// Site data read at render, from DATA_DIR (default web/.data): the bucket's
// _data/ tree, as `pnpm pull-data` or `timetable-sites data` writes it.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import type {
  CatalogView,
  FeedFares,
  FeedSummary,
  RedirectsData,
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

/** The slugs with site data: directories holding an index.json. */
export function siteSlugs(): string[] {
  if (!existsSync(DATA_DIR)) {
    return [];
  }
  return readdirSync(DATA_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(DATA_DIR, entry.name, 'index.json')))
    .map((entry) => entry.name)
    .sort();
}

export interface SiteFiles {
  summary: FeedSummary;
  catalog: CatalogView;
  /** Only for a feed with fares or a fares error. */
  fares?: FeedFares;
}

/** A site's summary, catalog view and fares; undefined for a site without a summary (a feed page). */
export function siteFiles(slug: string): SiteFiles | undefined {
  if (!existsSync(join(DATA_DIR, slug, 'summary.json'))) {
    return undefined;
  }
  const fares = join(slug, 'fares.json');
  return {
    summary: readData<FeedSummary>(join(slug, 'summary.json'), 'summary'),
    catalog: readData<CatalogView>(join(slug, 'catalog.json'), 'catalog'),
    fares: existsSync(join(DATA_DIR, fares)) ? readData<FeedFares>(fares, 'fares') : undefined,
  };
}
