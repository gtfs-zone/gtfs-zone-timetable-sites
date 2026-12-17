// The root's search.json, loaded once per page, and a feed's link and result
// row, shared by the search and the globe.

import {
  type CatalogFeed,
  type FeedState,
  parseSearchDocument,
  realtimeRoles,
} from 'gtfs-zone-web-common/gtfs/feed-catalog';
import { FeedMatcher } from 'gtfs-zone-web-common/gtfs/feed-search';
import { LANG, t } from './text';
import type { Box } from './view-box';

export const STATE_BADGE: Record<FeedState, string> = {
  up: 'badge-success',
  partial: 'badge-warning',
  down: 'badge-error',
  unknown: 'badge-ghost',
};
const DATE = new Intl.DateTimeFormat(LANG, { dateStyle: 'medium', timeZone: 'UTC' });

/** search.json's `ln`: 2 with a line from shapes.txt, 1 with only stop-to-stop lines. */
export const SHAPE_LINES = 2;
export const STOP_LINES = 1;

export interface Catalog {
  /** The bucket's search.json: each feed's `feedId` is its slug, "" with none. */
  feeds: CatalogFeed[];
  /** Built on first use: the list of every feed needs none. */
  readonly matcher: FeedMatcher;
  /** Per feed, its page sets' languages other than the default. */
  langs: string[][];
  /** Per feed, its globe lines (`ln`), 0 with none. */
  lines: number[];
  /** Per feed, the box of its globe lines (`b`), null with none. */
  boxes: (Box | null)[];
  /** Feed index by slug. */
  bySlug: Map<string, number>;
  /** Feed indexes by schedule last modified, newest first. */
  recent: number[];
}

async function fetchCatalog(src: string): Promise<Catalog> {
  const response = await fetch(src);
  if (!response.ok) throw new Error(`${src}: HTTP ${response.status}`);
  const doc = (await response.json()) as { feeds?: { lg?: string[]; ln?: number; b?: Box }[] };
  const feeds = parseSearchDocument(doc);
  const raw = doc.feeds ?? [];
  const recent = feeds
    .map((_, i) => i)
    .sort((a, b) => {
      const ma = feeds[a].lastModified ?? '';
      const mb = feeds[b].lastModified ?? '';
      return ma === mb ? feeds[a].name.localeCompare(feeds[b].name) : mb.localeCompare(ma);
    });
  let matcher: FeedMatcher | undefined;
  return {
    feeds,
    get matcher() {
      return (matcher ??= new FeedMatcher(feeds));
    },
    langs: raw.map((f) => f.lg ?? []),
    lines: raw.map((f) => f.ln ?? 0),
    boxes: raw.map((f) => f.b ?? null),
    bySlug: new Map(feeds.flatMap((f, i) => (f.feedId ? [[f.feedId, i] as const] : []))),
    recent,
  };
}

const loads = new Map<string, Promise<Catalog>>();
/** search.json at `src`, fetched on first use; a failed load is tried again next time. */
export function loadCatalog(src: string): Promise<Catalog> {
  let load = loads.get(src);
  if (!load) {
    load = fetchCatalog(src);
    load.catch(() => loads.delete(src));
    loads.set(src, load);
  }
  return load;
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className: string,
  text?: string
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/** A feed's page in the page's language when it has that page set, else its default set; null with no page. */
export function feedHref(index: number, catalog: Catalog, root: string): string | null {
  const slug = catalog.feeds[index].feedId;
  if (!slug) return null;
  const lang = catalog.langs[index].includes(LANG) ? `${LANG.toLowerCase()}/` : '';
  return `${root}${slug}/${lang}`;
}

// A feed's row, linked to its page when it has one
export function resultItem(index: number, catalog: Catalog, root: string): HTMLLIElement {
  const li = document.createElement('li');
  const feed = catalog.feeds[index];
  const href = feedHref(index, catalog, root);
  const row = el(href ? 'a' : 'div', 'flex min-h-11 items-center gap-3 rounded-box px-4 py-2');
  if (href && row instanceof HTMLAnchorElement) {
    row.href = href;
    row.classList.add('hover:bg-base-200', 'focus-visible:bg-base-200');
  }
  const text = el('span', 'flex min-w-0 flex-1 flex-col');
  const name = el('span', 'font-semibold', feed.name);
  if (feed.subtitle) name.append(el('span', 'font-normal', ` - ${feed.subtitle}`));
  const line = [feed.place.join(', ')];
  if (feed.lastModified) {
    line.push(t('root.modified', { date: DATE.format(new Date(`${feed.lastModified}T00:00:00Z`)) }));
  }
  text.append(name, el('span', 'break-words text-sm text-base-content/70', line.filter(Boolean).join(' - ')));
  const chips = el('span', 'flex shrink-0 flex-wrap items-center justify-end gap-1');
  for (const role of realtimeRoles(feed)) {
    const state = feed.roleState[role] ?? 'unknown';
    const roleKey = `role.${role}`;
    const label = t(roleKey);
    const chip = el('span', `badge badge-sm ${STATE_BADGE[state]}`, role === 'realtime' ? t('role.badge_realtime') : label);
    const chipKey = `role.chip_${state}`;
    chip.title = t(chipKey, { role: label });
    chips.append(chip);
  }
  const stateKey = `state.${feed.state}`;
  chips.append(el('span', `badge badge-sm ${STATE_BADGE[feed.state]}`, t(stateKey)));
  row.append(text, chips);
  li.append(row);
  return li;
}
