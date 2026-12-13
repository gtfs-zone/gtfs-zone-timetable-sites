// sources.json as the sources page shows it: what each catalog adds, which
// catalogs list a feed by level, and what became of every entry. A port of
// sources.py.
import type { SourceCatalog, SourceListing, SourcesData } from '../../../schema/site-data';

export interface CatalogName {
  key: string;
  name: string;
  short: string;
  url: string;
}

// Catalog names, short names and links, as feed-catalog's pages name them.
const CATALOGS: Record<string, [name: string, short: string, url: string]> = {
  transitland: ['Transitland', 'TL', 'https://github.com/transitland/transitland-atlas'],
  mobilitydatabase: ['Mobility Database', 'MDB', 'https://mobilitydatabase.org'],
  ntd: ['National Transit Database', 'NTD', 'https://www.transit.dot.gov/ntd'],
  transitous: ['Transitous', 'TS', 'https://github.com/public-transport/transitous'],
};

// Listing levels, in the order a feed passes them.
export const LEVELS = ['realtime', 'neverUp', 'notRead', 'readFailed', 'ended', 'current'] as const;
export type Level = (typeof LEVELS)[number];

// What became of a catalog's entries, in bar order. `spec:<spec>` reasons are
// notGtfs, an unknown reason is other.
export const GROUPS = ['kept', 'notGtfs', 'noUrl', 'repeated', 'other'] as const;
export type Group = (typeof GROUPS)[number];
const REASON_GROUPS: Record<string, Group> = { noUrl: 'noUrl', repeated: 'repeated' };

export function catalogName(key: string): CatalogName {
  const [name, short, url] = CATALOGS[key] ?? [key, key, ''];
  return { key, name, short, url };
}

/** `part` as a percentage of `whole`, for a bar width. */
export function share(part: number, whole: number): number {
  return whole ? Math.round((100_000 * part) / whole) / 1000 : 0;
}

export interface ReachRow {
  name: CatalogName;
  total: number;
  segments: { catalogs: number; feeds: number; width: number }[];
}

/** Per catalog, its feeds by how many catalogs list them, widths against the largest catalog. */
export function reachRows(listings: SourceListing[], order: string[]): ReachRow[] {
  const byCatalog = new Map(order.map((key) => [key, new Map<number, number>()]));
  for (const x of listings) {
    for (const key of x.catalogs) {
      const counts = byCatalog.get(key)!;
      counts.set(x.catalogs.length, (counts.get(x.catalogs.length) ?? 0) + (x.feeds ?? 0));
    }
  }
  const total = (counts: Map<number, number>) => [...counts.values()].reduce((a, b) => a + b, 0);
  const widest = Math.max(0, ...[...byCatalog.values()].map(total));
  return [...byCatalog.entries()].map(([key, counts]) => ({
    name: catalogName(key),
    total: total(counts),
    segments: order
      .map((_, i) => i + 1)
      .filter((k) => counts.get(k))
      .map((k) => ({ catalogs: k, feeds: counts.get(k)!, width: share(counts.get(k)!, widest) })),
  }));
}

export function reasonGroup(reason: string): Group {
  return reason.startsWith('spec:') ? 'notGtfs' : (REASON_GROUPS[reason] ?? 'other');
}

export interface AccountingRow {
  name: CatalogName;
  read: number;
  segments: { key: Group; entries: number; width: number }[];
  reasons: { key: string; spec: string; group: Group; entries: number }[];
}

/** Per catalog with counts, its entries by group, widths against the one listing the most, and each reason, most first. */
export function accountingRows(catalogs: Record<string, SourceCatalog>, order: string[]): AccountingRow[] {
  const counted = order.filter((key) => catalogs[key]?.read !== undefined);
  const widest = Math.max(0, ...counted.map((key) => catalogs[key].read!));
  return counted.map((key) => {
    const stats = catalogs[key];
    const excluded = Object.entries(stats.excluded ?? {});
    const groups = new Map<Group, number>([['kept', stats.kept ?? 0]]);
    for (const [reason, n] of excluded) {
      const group = reasonGroup(reason);
      groups.set(group, (groups.get(group) ?? 0) + n);
    }
    return {
      name: catalogName(key),
      read: stats.read!,
      segments: GROUPS.filter((g) => groups.get(g)).map((g) => ({
        key: g,
        entries: groups.get(g)!,
        width: share(groups.get(g)!, widest),
      })),
      reasons: excluded
        .map(([reason, n], i) => ({ reason, n, i }))
        .sort((a, b) => b.n - a.n || a.i - b.i)
        .map(({ reason, n }) => ({
          key: reason.split(':')[0],
          spec: reason.includes(':') ? reason.slice(reason.indexOf(':') + 1).toUpperCase() : '',
          group: reasonGroup(reason),
          entries: n,
        })),
    };
  });
}

export interface ListingRow {
  catalogs: CatalogName[];
  listed: boolean[];
  feeds: number;
  current: number;
  levels: { key: Level; feeds: number; width: number }[];
}

/** One row per combination of catalogs, most feeds first, its feeds by level against the largest combination. */
export function listingRows(listings: SourceListing[], order: string[]): ListingRow[] {
  const rows = listings.map((x, i) => ({ x, i })).sort((a, b) => b.x.feeds - a.x.feeds || a.i - b.i);
  const widest = Math.max(0, ...rows.map(({ x }) => x.feeds));
  return rows.map(({ x }) => {
    const levels = x.levels ?? {};
    return {
      catalogs: x.catalogs.map(catalogName),
      listed: order.map((key) => x.catalogs.includes(key)),
      feeds: x.feeds,
      current: x.feeds ? (levels.current ?? 0) / x.feeds : 0,
      levels: LEVELS.filter((level) => levels[level]).map((level) => ({
        key: level,
        feeds: levels[level],
        width: share(levels[level], widest),
      })),
    };
  });
}

export interface SourcesView {
  generated: string | null;
  feeds: number;
  order: CatalogName[];
  reach: ReachRow[];
  listings: ListingRow[];
  accounting: AccountingRow[];
}

/** The page's content: catalogs with the most feeds first, then any only the listings name. */
export function sourcesView(data: SourcesData): SourcesView {
  const order = Object.entries(data.catalogs)
    .sort(([ka, a], [kb, b]) => b.feeds - a.feeds || (ka < kb ? -1 : ka > kb ? 1 : 0))
    .map(([key]) => key);
  const extra = [...new Set(data.listings.flatMap((x) => x.catalogs))].filter((key) => !order.includes(key)).sort();
  order.push(...extra);
  return {
    generated: data.generated,
    feeds: data.feeds,
    order: order.map(catalogName),
    reach: data.listings.length ? reachRows(data.listings, order) : [],
    listings: listingRows(data.listings, order),
    accounting: accountingRows(data.catalogs, order),
  };
}
