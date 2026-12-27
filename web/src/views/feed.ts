// A feed page per page set: head, facts paragraph, route sections by mode,
// about card, feed card, overlaps and footer, from one site's data. Only a
// stub's robots tag reads the date.
import type { CatalogView, FeedSummary, Place, RootCountry } from '../../../schema/site-data';
import type { SiteData } from '../data';
import { countryName, FALLBACK, joinAnd, joinSentences, longDate, text as pageText, type Key, type Text } from '../i18n';
import type { Crumb } from '../jsonld';
import { BASE_URL, countryLanguages, countryPath, ROOT_PATHS, ROOT_TITLE, upToRoot, type Alternate } from '../paths';
import { fareLines } from '../fares/text';
import { capitalize } from '../text/days';
import { dataset, feedView, kinds, overlapsView, type AgencyCard, type FeedView, type OverlapsView } from './catalog';
import { MODE_ORDER, modeAnchor, modeLabel, modeName, type Mode } from './modes';
import { routeSection, type RouteSection } from './route';
import type { TimetableConfig } from './route-timetable';
import {
  agencies as siteAgencies,
  dataSource,
  type DataSource,
  type PageSet,
  placeLabel,
  siteAlternates,
  siteTitle,
  tidy,
  type Translate,
  translator,
  withLocality,
} from './site';

export interface ModeGroup {
  mode: Mode;
  heading: string;
  anchor: string;
  routes: RouteSection[];
}

/** A route's fare line: flat fares, the chart the island draws, or why the fares could not be read. */
export type FareLine = { one: string } | { several: string[] } | { chart: string } | { error: string };

export interface FeedPageView {
  text: Text;
  slug: string;
  lang: string;
  path: string;
  /** `../` up to the bucket root. */
  root: string;
  title: string;
  description: string;
  canonical: string;
  languages: Alternate[];
  noindex: boolean;
  /** The page's trail from the root, for its BreadcrumbList. */
  trail: Crumb[];
  jsonld: unknown[];
  siteTitle: string;
  h1Sub: string;
  facts: string;
  /** Feed text built: route sections and the about card. */
  built: boolean;
  groups: ModeGroup[];
  fares: Map<string, FareLine>;
  faresPage: boolean;
  systemMap: boolean;
  agencies: AgencyCard[];
  notes: string[];
  /** The timetable island's config; none without a built site. */
  timetable: TimetableConfig | null;
  unknownLanguages: string[];
  feed: FeedView | null;
  overlaps: OverlapsView | null;
  /** A feed the catalog lists without a built site. */
  catalogOnly: boolean;
  source: DataSource;
}

/** A schema.org WebPage whose spatialCoverage is the feed's place, or nothing without one. */
function placeJsonld(place: Place | null, label: string, url: string): unknown[] {
  if (!place || !label) return [];
  const address: Record<string, string | null> = { '@type': 'PostalAddress', addressCountry: place.countryCode };
  if (place.region) address.addressRegion = place.region;
  return [
    {
      '@context': 'https://schema.org',
      '@type': 'WebPage',
      url,
      spatialCoverage: {
        '@type': 'Place',
        name: label,
        address,
        geo: { '@type': 'GeoCoordinates', latitude: place.lat, longitude: place.lon },
      },
    },
  ];
}

function rangeText({ t, locale }: Text, start: string | null, end: string | null): string {
  if (start && end) return t('range.valid', { start: longDate(start, locale), end: longDate(end, locale) });
  if (start) return t('range.from', { start: longDate(start, locale) });
  return end ? t('range.to', { end: longDate(end, locale) }) : '';
}

/** The opening paragraph: routes by mode, agencies, service, feed_info's dates when they differ, counts. */
function factsText(text: Text, summary: FeedSummary, place: string, translate: Translate): string {
  const { t, locale } = text;
  const sentences: string[] = [];
  const byMode = new Map<Mode, number>();
  for (const route of summary.routes) {
    const mode = modeName(route.type);
    byMode.set(mode, (byMode.get(mode) ?? 0) + 1);
  }
  const parts = MODE_ORDER.filter((mode) => byMode.has(mode)).map((mode) =>
    t('page.mode_routes', { count: byMode.get(mode)!, mode: modeLabel(text, mode) }),
  );
  if (parts.length) {
    const routes = joinAnd(parts, locale);
    sentences.push(place ? t('page.facts_routes', { routes, place }) : t('page.facts_routes_noplace', { routes }));
  }
  const agencies = summary.agencies
    .filter((agency) => agency.routes > 0)
    .map((agency) => tidy(translate('agency.agency_name', agency.id, agency.name)))
    .filter(Boolean);
  if (agencies.length === 1) {
    sentences.push(t('page.facts_agency', { agency: agencies[0] }));
  } else if (agencies.length) {
    sentences.push(t('page.facts_agencies', { agencies: joinAnd(agencies, locale) }));
  }
  if (summary.service) {
    sentences.push(
      t('page.facts_service', { start: longDate(summary.service.start, locale), end: longDate(summary.service.end, locale) }),
    );
  }
  const info = summary.feedInfo;
  if (info && (info.start || info.end) && summary.service) {
    const { start, end } = summary.service;
    if ((info.start ?? start) !== start || (info.end ?? end) !== end) {
      sentences.push(t('index.feed_info_valid', { range: rangeText(text, info.start, info.end) }));
    }
  }
  const { routes, stops, trips } = summary.counts;
  sentences.push(t('page.facts_gtfs', { routes, stops, trips }));
  return joinSentences(sentences, locale);
}

// Google rejects a Dataset whose description is shorter.
const DATASET_DESCRIPTION_MIN = 50;

/** `description` with as many of `extras` after it as it takes to reach DATASET_DESCRIPTION_MIN characters. */
export function datasetDescription(description: string, extras: string[], locale: string): string {
  let out = description;
  for (const extra of extras.filter(Boolean)) {
    if ([...out].length >= DATASET_DESCRIPTION_MIN) break;
    out = joinSentences([out, extra], locale);
  }
  return out;
}

/**
 * Feed notes, amenities all trips or stops share and why GTFS-Flex could not
 * be read, and the amenities the timetables mark with icons: those some
 * trips or stops have and others not.
 */
function feedAmenities(text: Text, site: SiteData): { notes: string[]; marked: string[] } {
  const { t } = text;
  const values = { bikes: new Set<number>(), trips: new Set<number>(), stops: new Set<number>() };
  for (const data of site.routes.values()) {
    const count = data.trips.id.length;
    for (let i = 0; i < count; i++) {
      values.bikes.add(data.trips.bikes?.[i] ?? 0);
      values.trips.add(data.trips.wheelchair?.[i] ?? 0);
    }
    const served = new Set(data.patterns.flatMap((pattern) => pattern.stops));
    for (const stop of served) {
      const own = data.stops.wheelchair?.[stop] ?? 0;
      const parent = data.stops.parent?.[stop];
      values.stops.add(own || parent === null || parent === undefined ? own : (data.stops.wheelchair?.[parent] ?? 0));
    }
  }
  const notes: string[] = [];
  const marked: string[] = [];
  for (const [name, found] of Object.entries(values)) {
    if (found.size === 1 && found.has(1)) notes.push(t(`amenity.${name}_all` as Key));
    else if (found.size === 1 && found.has(2)) notes.push(t(`amenity.${name}_none` as Key));
    else if (found.has(1)) marked.push(name);
  }
  for (const error of site.summary?.flexErrors ?? []) {
    notes.push(t('flex.unreadable', { error }));
  }
  return { notes, marked };
}

function fareLinesOf(text: Text, site: SiteData): Map<string, FareLine> {
  const out = new Map<string, FareLine>();
  const summary = site.summary;
  if (!summary) return out;
  const { t } = text;
  // One unreadable route makes every route's fares unreadable.
  let error = summary.fares.error ?? '';
  for (const route of summary.routes) {
    const cost = site.costs.get(route.key);
    if (!error && cost?.kind === 'error') error = cost.error;
  }
  for (const route of summary.routes) {
    if (error) {
      out.set(route.key, { error: t('fares.unreadable', { error }) });
      continue;
    }
    const cost = site.costs.get(route.key);
    if (cost?.kind === 'flat') {
      const lines = fareLines(text, cost.fares, cost.timeframes, site.catalog.site.timeFormat);
      out.set(route.key, lines.length === 1 ? { one: t('fare.one', { fare: lines[0] }) } : { several: lines });
    } else if (cost?.kind === 'zones') {
      out.set(route.key, { chart: t(cost.byStop ? 'fare.by_stop' : 'fare.by_zone') });
    }
  }
  return out;
}

// A stub of a feed down this long keeps its page but leaves the index.
const NOINDEX_DOWN_DAYS = 90;
const DAY_MS = 86_400_000;

/** A stub's page is indexed when its site is, its feed is named and not down for over NOINDEX_DOWN_DAYS on `today`. */
export function stubIndexable(catalog: CatalogView, today: Date): boolean {
  const feed = catalog.feed;
  if (!catalog.site.index || !feed?.name.trim()) {
    return false;
  }
  return !(feed.state === 'down' && feed.since && downTooLong(feed.since, today));
}

/** Whether a feed down since `since` (an ISO date or time) has been down over NOINDEX_DOWN_DAYS on `today`. */
export function downTooLong(since: string, today: Date): boolean {
  const start = Date.parse(since.slice(0, 10));
  return !!start && (today.getTime() - start) / DAY_MS > NOINDEX_DOWN_DAYS;
}

/** The key of the country a site's feed is in, lower case; "" for none. */
export function feedCountryKey({ catalog, summary }: Pick<SiteData, 'catalog' | 'summary'>): string {
  return (catalog.feed?.countryCode ?? summary?.place?.countryCode ?? '').toLowerCase();
}

/** A site's feed page in one page set; `country` is root.json's entry for its feedCountryKey. */
export function feedPage(site: SiteData, country: RootCountry | undefined, sets: PageSet[], set: PageSet): FeedPageView {
  const text = pageText(set.locale);
  const { t, locale } = text;
  const { catalog, summary, slug } = site;
  const options = catalog.site;
  const feed = catalog.feed;
  const translate = translator(summary?.translations, set.lang);
  const title = siteTitle(text, summary, catalog, set.lang);
  const place = placeLabel(summary, title, options.locality);
  const path = `${slug}/${set.prefix}`;
  const root = upToRoot(path);
  const canonical = `${BASE_URL}/${path}`;

  const sections = summary
    ? summary.routes.map((route) => {
        const timezone =
          summary.agencies.find((agency) => agency.id === route.agency)?.timezone ?? summary.agencies[0]?.timezone ?? 'UTC';
        return routeSection(
          text,
          route,
          site.routes.get(route.key)!,
          timezone,
          options.timeFormat,
          translate,
          set.lang,
          site.routeTags?.get(route.key),
        );
      })
    : [];
  const groups: ModeGroup[] = MODE_ORDER.flatMap((mode) => {
    const routes = sections.filter((section) => section.mode === mode);
    return routes.length ? [{ mode, heading: capitalize(modeLabel(text, mode)), anchor: modeAnchor(mode), routes }] : [];
  });
  // As the Python build's modes_text: mode names sorted by their key.
  const modes = joinAnd(
    [...new Set(sections.map((section) => section.mode))].sort().map((mode) => modeLabel(text, mode)),
    locale,
  );

  let description: string;
  if (summary) {
    const count = summary.routes.length;
    description = place
      ? t('page.description', { site: title, count, modes, place })
      : t('page.description_noplace', { site: title, count, modes });
  } else {
    description = t('feed.description', { name: place ? `${title}, ${place}` : title, kinds: feed ? kinds(text, feed) : '', state: feed ? feedView(text, feed, false, '').stateText : '' });
  }

  const languages = siteAlternates(slug, sets, '', `${root}${slug}/`, set.lang);

  // Root, the feed's country page, the feed.
  const home = ROOT_PATHS[locale];
  const trail: Crumb[] = [{ name: ROOT_TITLE, path: home }];
  const code = feedCountryKey(site);
  if (code) {
    const codes = country ? countryLanguages(country) : [FALLBACK];
    trail.push({ name: countryName(code, locale, country?.name ?? feed?.country ?? undefined), path: countryPath(code, locale, codes) });
  }
  trail.push({ name: withLocality(title, options.locality), path });

  const source = dataSource(summary, catalog, set.lang);

  const facts = summary ? factsText(text, summary, place, translate) : '';
  const view = feed ? feedView(text, feed, summary !== null, summary?.sha256 ?? '', options.noSite) : null;
  const extras = summary ? [facts] : view ? [view.reason, `${t('field.feed_id')}: ${feed!.feedId}`] : [];
  const about = datasetDescription(description, extras, locale);

  // The catalog's Dataset, with the zip's facts.
  const ld = feed
    ? dataset(feed, summary ? `${title} GTFS` : `${feed.name} ${kinds(pageText('en'), feed)}`, canonical, about)
    : { '@context': 'https://schema.org', '@type': 'Dataset', '@id': canonical, url: canonical, name: `${title} GTFS`, description: about, isAccessibleForFree: true };
  if (summary) {
    ld.creator = { '@type': 'Organization', name: source.publisher, ...(source.publisherUrl ? { url: source.publisherUrl } : {}) };
    if (source.licenses.length) ld.license = source.licenses[0];
    if (summary.service) ld.temporalCoverage = `${summary.service.start}/${summary.service.end}`;
    if (place) ld.spatialCoverage = { '@type': 'Place', name: place };
    if (options.downloadUrl) {
      const others = ((ld.distribution as { contentUrl: string }[] | undefined) ?? []).filter(
        (item) => item.contentUrl !== options.downloadUrl,
      );
      ld.distribution = [{ '@type': 'DataDownload', encodingFormat: 'application/zip', contentUrl: options.downloadUrl }, ...others];
    }
  }

  const amenities = summary ? feedAmenities(text, site) : { notes: [], marked: [] };

  const agencies: AgencyCard[] = siteAgencies(summary, set.lang).map(({ name, url, phone }) => ({ name: tidy(name), url, phone }));

  return {
    text,
    slug,
    lang: set.lang,
    path,
    root,
    title: summary
      ? place
        ? t('page.title_place', { site: title, place })
        : t('page.title', { site: title })
      : t('feed.title', { name: feed?.name ?? title, kinds: feed ? kinds(text, feed) : '' }),
    description,
    canonical,
    languages,
    noindex: options.noSite ? !stubIndexable(catalog, new Date()) : !options.index,
    trail,
    jsonld: [ld, ...placeJsonld(summary?.place ?? null, place, canonical)],
    siteTitle: title,
    h1Sub: place ? t('page.h1_sub', { place }) : t('page.h1_sub_noplace'),
    facts,
    built: summary !== null,
    groups,
    fares: fareLinesOf(text, site),
    faresPage: site.faresPage,
    systemMap: options.map === 'maplibre' && sections.length > 0,
    agencies,
    notes: amenities.notes,
    timetable: summary
      ? {
          lang: set.lang,
          locale,
          defaultLang: summary.languages.default,
          readings: summary.languages.readings,
          timeFormat: options.timeFormat,
          horizonDays: options.horizonDays,
          feedFirst: summary.service?.start ?? null,
          marked: amenities.marked,
          tripUpdates: options.tripUpdatesUrl,
          vehicles: options.vehiclesUrl,
          fares: summary.fares.error ? '' : summary.fares.v2 ? 'v2' : summary.fares.v1 ? 'v1' : '',
          faresPage: site.faresPage,
          map: options.map === 'maplibre',
        }
      : null,
    unknownLanguages: summary?.languages.unknown ?? [],
    feed: view,
    overlaps: overlapsView(text, catalog.overlaps, agencies, feed?.agencyCount ?? 0),
    catalogOnly: summary === null,
    source,
  };
}
