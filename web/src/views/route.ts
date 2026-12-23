// A route group's section on the feed page: its badge, intro, day types over
// its whole service with counts and first and last trips from each one's
// typical day, other dates, validity, fare line and stops. Date-free.
import { routeColor, routeTextColor } from 'gtfs-zone-web-common/gtfs/route-colors';
import { runsOn, type ServiceDates } from 'gtfs-zone-web-common/gtfs/service-rule';

import type { RouteData, RouteSummary } from '../../../schema/site-data';
import { joinAnd, longDate, type Text } from '../i18n';
import { Lru } from '../server/lru';
import { clockLabel, exceptionName, inText, type TimeFormat, weekdayName } from '../text/days';
import { modeLabel, modeName, type Mode } from './modes';
import { type Place, routeFacts, type RouteFacts, routePlaces, tripsReadAlike } from './route-facts';
import { translatedData } from './route-timetable';
import { tidy, type Translate } from './site';

export interface StopName {
  name: string;
  /** No name in the feed: `name` is its id. */
  unnamed: boolean;
}

export interface RouteSection {
  key: string;
  badge: string;
  name: string;
  /** Badge and name, for text. */
  title: string;
  /** RRGGBB background and text. */
  colors: [string, string];
  mode: Mode;
  /** GTFS route_type. */
  type: number;
  modeLabel: string;
  /** GTFS route_ids of the group. */
  ids: string[];
  intro: string;
  desc: string;
  /** One line per regular day type. */
  days: string[];
  otherDates: string;
  valid: string;
  service: RouteSummary['service'];
  stops: StopName[];
  url: string;
  /** The route's agency timezone, which its times are in. */
  timezone: string;
  network: string;
}

/** What a section says of a route's service in one language. */
interface ServiceFacts {
  span: RouteFacts['span'];
  regular: RouteFacts['regular'];
  exceptions: RouteFacts['exceptions'];
  /** The busiest table's row names. */
  ends: string[] | null;
  stops: StopName[];
}

// Both small next to the route files they come from: a large feed's are a few MB.
const ROUTE_FACTS = new Lru<RouteFacts>(32 << 20);
const SERVICE_FACTS = new Lru<ServiceFacts>(64 << 20);

/** `routeFacts`, kept under `key`. */
function cachedRouteFacts(data: RouteData, timezone: string, key: string | undefined): RouteFacts {
  const known = key ? ROUTE_FACTS.get(key) : undefined;
  if (known) return known;
  const facts = routeFacts(data, timezone);
  if (key) {
    ROUTE_FACTS.set(key, facts, 1024 + 32 * (facts.tables.flat().length + facts.exceptions.flat().length) + 256 * facts.services.length);
  }
  return facts;
}

function serviceFacts(data: RouteData, timezone: string, lang: string, tag: string | undefined): ServiceFacts {
  // The route file's own translations are all that differ by language: its
  // stop names name the stops, its headsigns and trip names may tell trips
  // apart otherwise.
  const key = tag && `${tag} ${timezone} ${data.translations?.[lang] ? lang : ''}`;
  const known = key ? SERVICE_FACTS.get(key) : undefined;
  if (known) return known;
  // Stop translations are in the route file, not the summary.
  const translated = translatedData(data, lang);
  const alike = tripsReadAlike(data, translated);
  const facts = cachedRouteFacts(alike ? data : translated, timezone, tag && `${tag} ${timezone} ${alike ? '' : lang}`);
  const places = routePlaces(translated);
  const stops = stopNames(places, facts, data);
  const out: ServiceFacts = {
    span: facts.span,
    regular: facts.regular,
    exceptions: facts.exceptions,
    ends: facts.tables[0]?.map((id) => tidy(placeName(places, id))) ?? null,
    stops,
  };
  if (key) {
    SERVICE_FACTS.set(key, out, 1024 + 64 * (stops.length + (out.ends?.length ?? 0)) + 16 * out.exceptions.flat().length);
  }
  return out;
}

/**
 * A route group's section; `tag`, the route file's path and ETag, reuses
 * what was worked out of the same file before.
 */
export function routeSection(
  text: Text,
  route: RouteSummary,
  data: RouteData,
  timezone: string,
  timeFormat: TimeFormat,
  translate: Translate,
  lang: string,
  tag?: string,
): RouteSection {
  const { t, locale } = text;
  const id = route.ids[0];
  const short = tidy(translate('routes.route_short_name', id, route.shortName));
  const long = tidy(translate('routes.route_long_name', id, route.longName));
  let name = short ? long : '';
  if (route.label) {
    name = name ? `${name} (${route.label})` : route.label;
  }
  const badge = short || long || id;
  const color = routeColor(id, route.color ?? undefined).slice(1).toUpperCase();
  const mode = modeName(route.type);
  const title = name ? `${badge} ${name}` : badge;

  const facts = serviceFacts(data, timezone, lang, tag);
  const days = facts.regular.map(({ weekdays, trips, span: times }) => {
    const day = weekdayName(text, weekdays);
    if (!times) {
      return `${day}: ${t('route.trips', { count: trips })}.`;
    }
    const [first, last] = times.map((seconds) => clockLabel(seconds, timeFormat));
    return trips === 1 && first === last
      ? t('page.day_line_single', { day, first })
      : t('page.day_line', { day, trips: t('route.trips', { count: trips }), first, last });
  });

  // The busiest day type's busiest table gives the ends; the stops follow its order.
  const { ends } = facts;
  const endpoints = ends && ends.length >= 2 && ends[0] !== ends[ends.length - 1] ? [ends[0], ends[ends.length - 1]] : null;
  const dayNames = facts.regular.map(({ weekdays }) => weekdayName(text, weekdays));
  const daysText = joinAnd(dayNames.map((day) => inText(day, locale)), locale);
  const vars = { route: title, mode: modeLabel(text, mode), first: endpoints?.[0] ?? '', last: endpoints?.[1] ?? '', days: daysText };
  const intro = endpoints && dayNames.length
    ? t('route.intro_both', vars)
    : endpoints
      ? t('route.intro_ends', vars)
      : dayNames.length
        ? t('route.intro_days', vars)
        : '';

  const { span } = facts;
  const exceptions = span ? facts.exceptions.map((dates) => exceptionName(text, dates, span)) : [];

  return {
    key: route.key,
    badge,
    name,
    title,
    colors: [color, routeTextColor(`#${color}`, route.textColor ?? undefined).slice(1).toUpperCase()],
    mode,
    type: route.type,
    modeLabel: modeLabel(text, mode),
    ids: route.ids,
    intro,
    desc: tidy(translate('routes.route_desc', id, route.desc)),
    days,
    otherDates: exceptions.length ? t('page.other_dates', { days: exceptions.join(', ') }) : '',
    valid: route.service
      ? t('index.valid', {
          range: t('range.valid', { start: longDate(route.service.start, locale), end: longDate(route.service.end, locale) }),
        })
      : '',
    service: route.service,
    stops: facts.stops,
    url: translate('routes.route_url', id, route.url),
    timezone,
    network: route.network ?? '',
  };
}

/** The place's name: '' for a nameless place, the id for an unknown one, as a timetable row names it. */
function placeName(places: Map<string, Place>, id: string): string {
  const place = places.get(id);
  return (place ? place.name : id) || id;
}

/** The route's stops: the busiest table's in its order, then the other tables', then any other stop of the route, each name once. */
function stopNames(places: Map<string, Place>, { services, tables }: RouteFacts, data: RouteData): StopName[] {
  const seenIds = new Set<string>();
  // Stops on either side of a street are often two stops of one name without a parent station.
  const seenNames = new Set<string>();
  const out: StopName[] = [];
  const add = (id: string) => {
    if (seenIds.has(id)) return;
    seenIds.add(id);
    const name = tidy(places.get(id)?.name ?? '');
    if (!name) {
      out.push({ name: id, unnamed: true });
    } else if (!seenNames.has(name)) {
      seenNames.add(name);
      out.push({ name, unnamed: false });
    }
  };
  for (const rows of tables) {
    for (const id of rows) add(id);
  }
  const station = (id: string): string => {
    let at = id;
    for (let parent = places.get(at)?.parent; parent && places.get(parent); parent = places.get(at)?.parent) {
      at = parent;
    }
    return at;
  };
  // Trips on a service with no date (MBTA's canonical trips) never run: their stops are not the route's.
  const running = services.map(runsAtAll);
  const patterns = new Set(data.trips.pattern.filter((_, i) => running[data.trips.service[i]]));
  data.patterns.forEach((pattern, i) => {
    if (!patterns.has(i)) return;
    for (const stop of pattern.stops) add(station(data.stops.id[stop]));
  });
  return out;
}

/** Whether the service runs on any date. */
function runsAtAll(service: ServiceDates): boolean {
  if (service.added.size) return true;
  for (let day = service.first; day <= service.last; day++) {
    if (runsOn(service, day)) return true;
  }
  return false;
}
