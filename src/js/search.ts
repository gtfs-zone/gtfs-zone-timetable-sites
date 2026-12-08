// Search over every catalog feed (root page), narrowed to the globe's spot or
// view, with the listed feeds' counts in the results header, and the filter
// of a country page's listed sites.

import UFuzzy from '@leeoniya/ufuzzy';
import { type Catalog, loadCatalog, resultItem, STOP_LINES } from './catalog';
import { matches, type Slugs, spot, view } from './feed-filters';
import { t } from './text';

// Results shown at first, and added by each "Show more"
const PAGE = 50;

function readQuery(): string {
  return new URLSearchParams(location.hash.slice(1)).get('q') ?? '';
}

function writeQuery(q: string): void {
  const hash = q ? `#${new URLSearchParams({ q })}` : location.pathname + location.search;
  history.replaceState(null, '', hash);
}

// The query's matches, or null with none; kept per query so `matches` only
// changes with it
let matched: { q: string; found: number[] | null } = { q: '', found: null };
function match(catalog: Catalog, q: string): number[] | null {
  if (matched.q !== q) {
    matched = { q, found: q.trim() ? (catalog.matcher.match(q) ?? catalog.recent) : null };
  }
  return matched.found;
}

// Feeds in `order` with a slug in `slugs`
function narrow(order: number[], catalog: Catalog, slugs: string[]): number[] {
  const keep = new Set(slugs);
  return order.filter((i) => keep.has(catalog.feeds[i].feedId));
}

function statusText(n: number, near: 'spot' | 'view' | null): string {
  if (near === 'spot') return t('root.feeds_here', { n });
  if (near === 'view') return t('root.feeds_in_view', { n });
  return n ? t('root.feeds', { n }) : t('root.no_feeds');
}

/** Per count key in the results header, its count over `found`. */
function counts(catalog: Catalog, found: number[]): Record<string, number> {
  const n = { 'root.no_line': 0, 'root.stop_lines_only': 0, 'root.no_place': 0 };
  for (const i of found) {
    const lines = catalog.lines[i];
    if (!lines) n['root.no_line']++;
    else if (lines === STOP_LINES) n['root.stop_lines_only']++;
    if (!catalog.feeds[i].countryCode) n['root.no_place']++;
  }
  return n;
}

// The counts in the results header, set over listed feeds or, with null, back
// to the build's counts over every feed
type Listed = { catalog: Catalog; found: number[] } | null;
function initCounts(box: HTMLElement): (listed: Listed) => void {
  const items = [...box.querySelectorAll<HTMLElement>('.search-counts [data-count]')];
  const built = items.map((li) => [li.textContent, li.hidden] as const);
  return (listed) => {
    const n = listed && counts(listed.catalog, listed.found);
    items.forEach((li, i) => {
      if (n) {
        const count = n[li.dataset.count!] ?? 0;
        li.textContent = t(li.dataset.count!, { n: count });
        li.hidden = !count;
      } else {
        [li.textContent, li.hidden] = built[i];
      }
    });
  };
}

function initCatalogSearch(box: HTMLElement): void {
  const input = box.querySelector<HTMLInputElement>('input[type=search]')!;
  const results = box.querySelector<HTMLUListElement>('.search-results')!;
  const status = box.querySelector<HTMLElement>('.search-status')!;
  const clear = box.querySelector<HTMLButtonElement>('.search-clear');
  const more = box.querySelector<HTMLButtonElement>('.search-more')!;
  const setCounts = initCounts(box);
  const root = box.dataset.root ?? '';
  let loaded: Catalog | undefined;
  let shown = PAGE;
  // Indexes into the catalog's feeds
  let found: number[] = [];

  const draw = () => {
    results.replaceChildren(
      ...(loaded ? found.slice(0, shown).map((i) => resultItem(i, loaded!, root)) : [])
    );
    results.hidden = !found.length;
    more.hidden = found.length <= shown;
  };

  const update = async () => {
    const q = input.value;
    const near: Slugs = spot.get() ?? view.get();
    writeQuery(q);
    shown = PAGE;
    if (clear) clear.hidden = !spot.get();
    if (!q.trim() && !near) {
      found = [];
      status.textContent = '';
      setCounts(null);
      matches.set(null);
      draw();
      return;
    }
    status.textContent = t('root.loading');
    try {
      loaded = await loadCatalog(box.dataset.src!);
    } catch {
      status.textContent = t('root.load_error');
      return;
    }
    // Query or area changed while loading
    if (input.value !== q || (spot.get() ?? view.get()) !== near) return;
    const order = match(loaded, q);
    matches.set(order && { catalog: loaded, found: order });
    found = near ? narrow(order ?? loaded.recent, loaded, near) : order!;
    status.textContent = statusText(found.length, spot.get() ? 'spot' : near ? 'view' : null);
    setCounts({ catalog: loaded, found });
    draw();
  };

  input.value = readQuery();
  input.addEventListener('focus', () => void loadCatalog(box.dataset.src!).catch(() => undefined), {
    once: true,
  });
  input.addEventListener('input', () => void update());
  spot.on(() => void update());
  view.on(() => void update());
  clear?.addEventListener('click', () => spot.set(null));
  more.addEventListener('click', () => {
    shown += PAGE;
    draw();
  });
  if (input.value.trim()) void update();
}

/* Filter of the listed sites, on a country page */

const uf = new UFuzzy({ intraIns: 1 });
// Above this many matches uFuzzy skips ranking, as in gtfs-zone-web-common
const RANK_THRESHOLD = 1000;

function initListFilter(input: HTMLInputElement): void {
  const sections = [...document.querySelectorAll<HTMLElement>('.site-section')];
  const items = sections.flatMap((s) => [...s.querySelectorAll('li')]);
  const haystack = items.map(
    (li) =>
      `${(li.textContent ?? '').replace(/\s+/g, ' ')} ${li.closest<HTMLElement>('.site-section')?.dataset.name ?? ''}`
  );
  const status = document.getElementById(input.dataset.status!)!;
  const update = () => {
    const query = input.value.trim();
    let shown: Set<number> | null = null;
    if (query) {
      const [idxs, info, order] = uf.search(haystack, query, 1, RANK_THRESHOLD);
      shown = new Set(info && order ? order.map((o) => info.idx[o]) : (idxs ?? []));
    }
    items.forEach((li, i) => (li.hidden = shown != null && !shown.has(i)));
    for (const section of sections) {
      section.hidden = ![...section.querySelectorAll('li')].some((li) => !li.hidden);
    }
    status.textContent = shown
      ? shown.size
        ? t('root.agencies', { n: shown.size })
        : t('root.none_found')
      : '';
  };
  input.addEventListener('input', update);
  update();
}

export function initSearch(): void {
  const box = document.getElementById('catalog-search');
  if (box) initCatalogSearch(box);
  const filter = document.querySelector<HTMLInputElement>('#site-search');
  if (filter) initListFilter(filter);
}
