// A catalog feed's card and its overlaps, from catalog.json: a port of the
// Python build's feedpage.py. Values are untrusted catalog text; Astro
// escapes them.
import type { CatalogFeed, CatalogRow, NoSite, OverlapLink, RootSite, SharedAgency } from '../../../schema/site-data';
import { longDate, type Key, type Text } from '../i18n';

const EDITOR_BASE = 'https://edit.gtfs.zone';
const VIEWER_BASE = 'https://viz.rt.gtfs.zone';
const STATIC_ROLES = ['scheduled'];
const RT_ROLES = ['vehicles', 'trip_updates', 'alerts', 'realtime'];
const ROLE_FORMATS: Record<string, string> = {
  scheduled: 'application/zip',
  vehicles: 'application/x-protobuf',
  trip_updates: 'application/x-protobuf',
  alerts: 'application/x-protobuf',
  realtime: 'application/x-protobuf',
};
const CATALOG_NAMES: Record<string, string> = {
  transitland: 'Transitland',
  mobilitydatabase: 'Mobility Database',
  ntd: 'National Transit Database',
  transitous: 'Transitous',
};
// feed-catalog's artifacts.ATTRIBUTION, by catalog: name, URL, license, license URL.
const ATTRIBUTION: Record<string, [string, string, string, string]> = {
  transitland: ['Transitland Atlas', 'https://github.com/transitland/transitland-atlas', 'CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'],
  mobilitydatabase: ['Mobility Database', 'https://mobilitydatabase.org', 'CC0 1.0', 'https://creativecommons.org/publicdomain/zero/1.0/'],
  ntd: ['National Transit Database (FTA)', 'https://data.transportation.gov/d/2u7n-ub22', 'Public Domain U.S. Government', 'https://www.usa.gov/government-works'],
  transitous: ['Transitous', 'https://github.com/public-transport/transitous', 'CC0 1.0', 'https://creativecommons.org/publicdomain/zero/1.0/'],
};
const OUTCOMES = new Set(['ok', 'not_zip', 'missing_files', 'parse_error', 'http_error', 'timeout', 'memory', 'empty', 'error']);
const CHECK_ERRORS = new Set(['dns', 'refused', 'timeout', 'tls', 'relative']);
// Outcomes of a feed nothing can be shown from, as data/root.py's UNUSABLE.
const UNUSABLE = new Set(['not_zip', 'missing_files', 'parse_error', 'empty']);

export interface UrlView {
  url: string;
  absolute: boolean;
  state: string;
  check: string;
  redirect: string;
}

export interface RoleView {
  role: string;
  label: string;
  badge: string;
  state: string;
  chipTitle: string;
  urls: UrlView[];
}

export interface RowView {
  catalog: string;
  name: string;
  catalogId: string;
  href: string;
  operator: string;
}

export interface Credit {
  name: string;
  url: string;
  license: string;
  licenseUrl: string;
}

export interface FeedView {
  state: string;
  stateLabel: string;
  stateText: string;
  roles: RoleView[];
  facts: [string, string][];
  rows: RowView[];
  licenses: string[];
  credits: Credit[];
  editorUrl: string;
  viewerUrl: string;
  /** Why there are no timetables, for a feed without a site. */
  reason: string;
}

export const absolute = (url: string) => /^https?:\/\//.test(url);

/** The date of an ISO date or datetime. */
const day = (value: string | null | undefined) => (value ? value.slice(0, 10) : '');

const str = (value: unknown) => (typeof value === 'string' ? value : '');

export function hasRealtime(feed: CatalogFeed): boolean {
  return RT_ROLES.some((role) => feed.urls[role]?.length);
}

/** GTFS, GTFS Realtime, or both. */
export function kinds({ t }: Text, feed: CatalogFeed): string {
  if (feed.urls.scheduled?.length && hasRealtime(feed)) return t('feed.kind_both');
  return t(hasRealtime(feed) ? 'feed.kind_rt' : 'feed.kind_static');
}

function stateText(text: Text, feed: CatalogFeed): string {
  const { t, locale } = text;
  const label = t(`state.${feed.state}` as Key);
  if (feed.neverUp && feed.state === 'down') return t('state.never_up', { state: label });
  const since = day(feed.since);
  return since && feed.state !== 'unknown' ? t('state.since', { state: label, date: longDate(since, locale) }) : label;
}

function catalogUrl(row: CatalogRow): string {
  if (row.catalog === 'transitland') return `https://www.transit.land/feeds/${row.feedId}`;
  if (row.catalog === 'mobilitydatabase') return `https://mobilitydatabase.org/feeds/${row.kind === 'rt' ? 'gtfs_rt' : 'gtfs'}/${row.feedId}`;
  if (row.catalog === 'transitous') return `https://github.com/public-transport/transitous/blob/main/feeds/${row.feedId.split('/')[0]}.json`;
  return '';
}

function editorUrl(feed: CatalogFeed): string {
  const scheduled = feed.urls.scheduled?.[0] ?? '';
  return absolute(scheduled) ? `${EDITOR_BASE}/#load=${encodeURIComponent(scheduled)}` : '';
}

function viewerUrl(feed: CatalogFeed): string {
  const scheduled = feed.urls.scheduled?.[0] ?? '';
  if (!scheduled || !hasRealtime(feed)) return '';
  const params = new URLSearchParams({ scheduled });
  const slots: [string, string][] = [['vehicles', 'rt_vp'], ['trip_updates', 'rt_tu'], ['alerts', 'rt_al']];
  for (const [role, key] of slots) {
    const urls = feed.urls[role];
    if (urls?.length) params.set(key, urls[0]);
  }
  // An endpoint of undeclared type takes the first empty slot.
  const empty = slots.find(([, key]) => !params.has(key));
  if (feed.urls.realtime?.length && empty) params.set(empty[1], feed.urls.realtime[0]);
  return `${VIEWER_BASE}/#${params.toString()}`;
}

function urlRow(feed: CatalogFeed, role: string, url: string): CatalogRow | undefined {
  const rows = feed.rows.filter((row) => Object.values(row.urls).includes(url));
  return rows.find((row) => row.urls[role] === url) ?? rows[0];
}

function checkText(text: Text, row: CatalogRow | undefined, auth: boolean): string {
  const { t, locale } = text;
  if (auth || row?.auth) return t('check.key');
  const check = row?.check;
  if (!check || check.state === 'unknown') return t('check.unknown');
  let detail = '';
  if (check.code) {
    detail = t('check.http', { code: String(check.code) });
  } else if (check.error) {
    detail = t(`check.error_${CHECK_ERRORS.has(check.error) ? check.error : 'request'}` as Key);
  }
  const since = day(check.since);
  let line: string;
  if (check.state === 'down' && check.neverUp) {
    line = t('check.never');
  } else if (since) {
    line = t(`check.${check.state}_since` as Key, { date: longDate(since, locale) });
  } else {
    line = t(`state.${check.state}` as Key);
  }
  return detail ? t('check.detail', { text: line, detail }) : line;
}

function roleViews(text: Text, feed: CatalogFeed): RoleView[] {
  const { t } = text;
  return [...STATIC_ROLES, ...RT_ROLES].flatMap((role) => {
    const urls = feed.urls[role];
    if (!urls?.length) return [];
    const state = feed.roleState[role] ?? 'unknown';
    const label = t(`role.${role}` as Key);
    const auth = (feed.auth ?? []).includes(role);
    return [
      {
        role,
        label,
        badge: role === 'realtime' ? t('role.badge_realtime') : label,
        state,
        chipTitle: t(`role.chip_${state}` as Key, { role: label }),
        urls: urls.map((url) => {
          const row = urlRow(feed, role, url);
          return {
            url,
            absolute: absolute(url),
            state: row?.check?.state ?? 'unknown',
            check: checkText(text, row, auth),
            redirect: row?.check?.finalUrl ?? '',
          };
        }),
      },
    ];
  });
}

/** Bytes as '22.3 MB' or '22,3 Mo'. */
function size({ t, locale }: Text, n: number): string {
  for (const [unit, scale] of [['gb', 1e9], ['mb', 1e6], ['kb', 1e3]] as const) {
    if (n >= scale) {
      const value = new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(n / scale);
      return t(`size.${unit}`, { size: value });
    }
  }
  return t('size.b', { size: n });
}

function outcomeLabel({ t }: Text, outcome: string): string {
  return t(`outcome.${OUTCOMES.has(outcome) ? outcome : 'error'}` as Key);
}

/** What the feed's schedule is and held; the last download's outcome only for a feed without a site. */
function factRows(text: Text, feed: CatalogFeed, built: boolean, sha256: string): [string, string][] {
  const { t, locale } = text;
  const content = feed.content ?? {};
  const facts: [string, string][] = [];
  const state = str(content.state);
  if (state && !built) {
    const since = day(str(content.since));
    const outcome = outcomeLabel(text, state);
    facts.push([t('field.download'), since ? t('page.download_since', { outcome, date: longDate(since, locale) }) : outcome]);
  }
  const start = day(str(content.serviceStart));
  const end = day(str(content.serviceEnd));
  if (start && end) {
    facts.push([t('field.service'), t('range.both', { start: longDate(start, locale), end: longDate(end, locale) })]);
  }
  if (str(content.publisher)) facts.push([t('field.publisher'), str(content.publisher)]);
  if (str(content.version)) facts.push([t('field.version'), str(content.version)]);
  if (typeof content.routes === 'number') {
    const number = (n: unknown) => new Intl.NumberFormat(locale).format(typeof n === 'number' ? n : 0);
    facts.push([
      t('field.contents'),
      t('feed.contents', { routes: number(content.routes), stops: number(content.stops), trips: number(content.trips) }),
    ]);
  }
  if (typeof feed.staticBytes === 'number') facts.push([t('field.size'), size(text, feed.staticBytes)]);
  const modified = day(feed.lastModified);
  if (modified) facts.push([t('field.last_modified'), longDate(modified, locale)]);
  if (sha256) facts.push([t('field.sha256'), sha256]);
  facts.push([t('field.feed_id'), feed.feedId]);
  return facts;
}

function rowViews(feed: CatalogFeed): RowView[] {
  const views = new Map<string, RowView>();
  for (const row of feed.rows) {
    const view = {
      catalog: CATALOG_NAMES[row.catalog] ?? row.catalog,
      name: row.name,
      catalogId: row.feedId,
      href: catalogUrl(row),
      operator: row.operatorName === row.name ? '' : row.operatorName,
    };
    const key = JSON.stringify([view.catalog, view.name, view.catalogId]);
    if (!views.has(key)) views.set(key, view);
  }
  return [...views.values()];
}

/** Why the feed has no timetables: its site's own failed outcome when the stub names one, else the catalog's. */
export function noSiteReason(text: Text, feed: CatalogFeed, noSite?: NoSite): string {
  const { t } = text;
  const outcome = noSite?.reason === 'failed' ? noSite.outcome : str(feed.content?.state);
  if (outcome && outcome !== 'ok') return t('feed.no_site_outcome', { outcome: outcomeLabel(text, outcome) });
  if (!feed.urls.scheduled?.length) return t('feed.no_site_realtime');
  if (feed.roleState.scheduled !== 'up') return t('feed.no_site_down');
  return t('feed.no_site');
}

export function licenses(feed: CatalogFeed): string[] {
  return feed.licenses?.length
    ? feed.licenses
    : [...new Set(feed.rows.map((row) => row.licenseUrl).filter((url): url is string => !!url))].sort();
}

/** The feed card, on a site's page when `built` (from the zip with `sha256`); `noSite` from a stub. */
export function feedView(text: Text, feed: CatalogFeed, built: boolean, sha256: string, noSite?: NoSite): FeedView {
  const catalogs = new Set(feed.rows.map((row) => row.catalog));
  return {
    state: feed.state,
    stateLabel: text.t(`state.${feed.state}` as Key),
    stateText: stateText(text, feed),
    roles: roleViews(text, feed),
    facts: factRows(text, feed, built, sha256),
    rows: rowViews(feed),
    licenses: licenses(feed),
    credits: Object.entries(ATTRIBUTION)
      .filter(([catalog]) => catalogs.has(catalog))
      .map(([, [name, url, license, licenseUrl]]) => ({ name, url, license, licenseUrl })),
    editorUrl: editorUrl(feed),
    viewerUrl: viewerUrl(feed),
    reason: noSiteReason(text, feed, noSite),
  };
}

/** schema.org Dataset of the feed, for Google Dataset Search. */
export function dataset(feed: CatalogFeed, name: string, url: string, description: string): Record<string, unknown> {
  const doc: Record<string, unknown> = {
    '@context': 'https://schema.org',
    '@type': 'Dataset',
    '@id': url,
    url,
    name,
    description,
    identifier: feed.feedId,
    isAccessibleForFree: true,
    keywords: ['GTFS', 'public transit', 'transit schedule', ...(hasRealtime(feed) ? ['GTFS Realtime'] : [])],
    includedInDataCatalog: { '@type': 'DataCatalog', name: 'sites.gtfs.zone', url: 'https://sites.gtfs.zone/' },
    distribution: [...STATIC_ROLES, ...RT_ROLES].flatMap((role) => {
      const first = feed.urls[role]?.[0];
      return first && absolute(first)
        ? [{ '@type': 'DataDownload', encodingFormat: ROLE_FORMATS[role], contentUrl: first }]
        : [];
    }),
  };
  const aliases = [...new Set(feed.rows.map((row) => row.name).filter((name) => name && name !== feed.name))].sort();
  if (aliases.length) doc.alternateName = aliases;
  const operators = [...new Set(feed.rows.map((row) => row.operatorName).filter(Boolean))].sort();
  if (operators.length) doc.creator = operators.map((name) => ({ '@type': 'Organization', name }));
  if (feed.licenses?.length) doc.license = feed.licenses[0];
  if (feed.lastModified) doc.dateModified = feed.lastModified;
  const where = [feed.municipality, feed.subdivision, feed.country].filter(Boolean).join(', ');
  if (where) doc.spatialCoverage = { '@type': 'Place', name: where };
  const start = str(feed.content?.serviceStart);
  const end = str(feed.content?.serviceEnd);
  if (start && end) doc.temporalCoverage = `${start}/${end}`;
  return doc;
}

// Overlaps.

/** `name` as feeds.json `agencyKeys` has it: without accents, case or punctuation. */
export function agencyKey(name: string): string {
  const plain = name.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase();
  return plain.replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

export function agencyAnchor(name: string): string {
  return `overlaps-${agencyKey(name).split(' ').join('-')}`;
}

export interface AgencyCard {
  name: string;
  url: string;
  phone: string;
}

export interface OverlapRow {
  link: OverlapLink;
  /** The other feed as a country page row. */
  site: RootSite;
  lines: string[];
}

export interface OverlapGroup {
  agency: AgencyCard;
  anchor: string;
  rows: OverlapRow[];
}

export interface OverlapsView {
  partOf: OverlapLink[];
  holds: OverlapLink[];
  sharesText: string;
  groups: OverlapGroup[];
}

const compareText = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

function overlapOrder(a: OverlapLink, b: OverlapLink): number {
  return compareText(a.name.toLowerCase(), b.name.toLowerCase()) || compareText(a.place, b.place) || compareText(a.slug ?? '', b.slug ?? '');
}

/** found / total as a percent, rounded down so only all of it reads 100%, with a decimal below 1%. */
function share({ locale }: Text, found: number, total: number): string {
  const value = total ? found / total : 0;
  if (value > 0 && value < 0.01) {
    return new Intl.NumberFormat(locale, { style: 'percent', maximumFractionDigits: 1 }).format(value);
  }
  return new Intl.NumberFormat(locale, { style: 'percent' }).format(Math.floor(value * 100) / 100);
}

function bothText(text: Text, key: Key, here: [number, number], there: [number, number]): string {
  const number = (n: number) => new Intl.NumberFormat(text.locale).format(n);
  return text.t(key, {
    here: number(here[0]),
    here_total: number(here[1]),
    here_share: share(text, ...here),
    there: number(there[0]),
    there_total: number(there[1]),
    there_share: share(text, ...there),
  });
}

function overlapLines(text: Text, link: OverlapLink, agency: SharedAgency, agencyCount: number): string[] {
  const { t, locale } = text;
  const number = (n: number) => new Intl.NumberFormat(locale).format(n);
  const lines: string[] = [];
  if (agencyCount && link.agencyCount) {
    const key: Key =
      agencyCount === 1 && link.agencyCount === 1
        ? 'overlap.agencies_only'
        : agencyCount === 1
          ? 'overlap.agencies_here_only'
          : link.agencyCount === 1
            ? 'overlap.agencies_there_only'
            : 'overlap.agencies_both';
    lines.push(t(key, { shared: number(link.agencies.length), here: number(agencyCount), there: number(link.agencyCount) }));
  }
  if (agency.counts) {
    const { here, there } = agency.counts;
    lines.push(bothText(text, 'overlap.segments_both', [here.segmentsFound, here.segments], [there.segmentsFound, there.segments]));
    lines.push(bothText(text, 'overlap.stops_both', [here.stopsFound, here.stops], [there.stopsFound, there.stops]));
  } else if (agency.score !== null) {
    lines.push(t('overlap.score', { share: share(text, Math.round(agency.score * 1000), 1000) }));
  } else {
    lines.push(t('overlap.not_compared'));
  }
  return lines;
}

/** The other feed as a country page row, from its last download; its status is set in the browser. */
function overlapSite(link: OverlapLink): RootSite {
  const content = link.content;
  const routes = typeof content.routes === 'number' ? content.routes : 0;
  const start = str(content.serviceStart);
  const end = str(content.serviceEnd);
  const outcome = str(content.state) || undefined;
  return {
    slug: link.slug ?? '',
    title: link.name,
    source: link.place,
    routes,
    service: start && end ? { start, end } : undefined,
    available: !(outcome && UNUSABLE.has(outcome)) && routes > 0 && !!end,
    built: link.slug !== null,
    outcome,
  };
}

/** The hatnote and section of a feed's overlaps, per agency of the feed, the most of it in both first; null without any. */
export function overlapsView(text: Text, links: OverlapLink[], agencies: AgencyCard[], agencyCount: number): OverlapsView | null {
  if (!links.length) return null;
  const ordered = [...links].sort(overlapOrder);
  const cards = new Map(agencies.map((card) => [agencyKey(card.name), card]));
  const found = new Map<string, [OverlapLink, SharedAgency][]>();
  const names = new Map<string, string>();
  for (const link of ordered) {
    for (const agency of link.agencies) {
      const key = agencyKey(agency.name);
      found.set(key, [...(found.get(key) ?? []), [link, agency]]);
      if (!names.has(key)) names.set(key, agency.name);
    }
  }
  const keys = [
    ...[...cards.keys()].filter((key) => found.has(key)),
    ...[...found.keys()].filter((key) => !cards.has(key)).sort((a, b) => compareText(a.toLowerCase(), b.toLowerCase())),
  ];
  const strength = (agency: SharedAgency) => agency.score ?? -1;
  const shares = ordered.filter((link) => link.kind === 'shares').length;
  return {
    partOf: ordered.filter((link) => link.kind === 'containedIn'),
    holds: ordered.filter((link) => link.kind === 'contains'),
    sharesText: shares ? text.t('overlap.shares', { count: shares }) : '',
    groups: keys.map((key) => {
      const card = cards.get(key) ?? { name: names.get(key)!, url: '', phone: '' };
      const pairs = [...found.get(key)!].sort((a, b) => strength(b[1]) - strength(a[1]));
      return {
        agency: card,
        anchor: agencyAnchor(card.name),
        rows: pairs.map(([link, agency]) => ({ link, site: overlapSite(link), lines: overlapLines(text, link, agency, agencyCount) })),
      };
    }),
  };
}

