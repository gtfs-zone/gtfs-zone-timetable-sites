// A route group's section on the feed page: its badge, intro, day types over
// its whole service with counts and first and last trips from each one's
// typical day, other dates, validity, fare line and stops. Date-free.
import { serviceDayTypes, routeDataSource, routeTimetables, cellTime, type Timetable } from 'gtfs-zone-web-common/gtfs/timetable';
import { textSpan, typicalDay, type DayType } from 'gtfs-zone-web-common/gtfs/day-types';
import { routeColor } from 'gtfs-zone-web-common/gtfs/route-colors';

import type { RouteData, RouteSummary } from '../../../schema/site-data';
import { joinAnd, longDate, type Text } from '../i18n';
import { clockLabel, exceptionName, inText, type TimeFormat, weekdayName } from '../text/days';
import { modeLabel, modeName, type Mode } from './modes';
import { tidy, type Translate } from './site';

// Minimum WCAG contrast for badge text on the route color.
const MIN_CONTRAST = 4.5;

function luminance(color: string): number {
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(color.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

/** `text` when it contrasts enough with `background`, else black or white, whichever contrasts more. */
export function textColor(background: string, text: string | null): string {
  if (text && /^[0-9A-Fa-f]{6}$/.test(text) && contrast(background, text) >= MIN_CONTRAST) {
    return text.toUpperCase();
  }
  return contrast(background, '000000') >= contrast(background, 'FFFFFF') ? '000000' : 'FFFFFF';
}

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
}

/** Earliest and latest trip start over the tables; a frequency column's last start is the last headway before its end. */
function tripSpan(tables: Timetable[]): [number, number] | null {
  const starts: number[] = [];
  for (const table of tables) {
    for (const column of table.columns) {
      const headway = column.headway;
      if (headway) {
        const gap = headway.headwaySecs;
        const last = gap > 0 ? headway.start + Math.floor((headway.end - headway.start - 1) / gap) * gap : headway.start;
        starts.push(headway.start, Math.max(headway.start, last));
        continue;
      }
      for (const cell of column.cells) {
        const time = cell && (cellTime(cell) ?? cell.window?.[0] ?? null);
        if (time !== null && time !== undefined) {
          starts.push(time);
          break;
        }
      }
    }
  }
  return starts.length ? [Math.min(...starts), Math.max(...starts)] : null;
}

/** The day type narrowed to its typical day's trips, for its tables. */
function typicalType(dayType: DayType): DayType {
  const typical = typicalDay(dayType);
  return { ...dayType, dates: [typical.date], tripIds: typical.tripIds, extra: [], missing: [], partial: new Map() };
}

const columnsOf = (table: Timetable) => table.columns.length;

export function routeSection(
  text: Text,
  route: RouteSummary,
  data: RouteData,
  timezone: string,
  timeFormat: TimeFormat,
  translate: Translate,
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

  // Stop names in the page set's language.
  const names = data.stops.name?.map((value, i) => (value ? translate('stops.stop_name', data.stops.id[i], value) : value));
  const source = routeDataSource({ ...data, stops: { ...data.stops, name: names } }, timezone);
  const types = serviceDayTypes(source);
  const span = textSpan(source.services);

  // Per regular day type, its typical day's tables.
  const regular = types
    .filter((dayType) => dayType.regular)
    .map((dayType) => {
      const typical = typicalType(dayType);
      return { dayType, trips: typical.tripIds.length, tables: routeTimetables(source, [typical]) };
    });
  const days = regular.map(({ dayType, trips, tables }) => {
    const day = weekdayName(text, dayType.weekdays);
    const times = tripSpan(tables);
    if (!times) {
      return `${day}: ${t('route.trips', { count: trips })}.`;
    }
    const [first, last] = times.map((seconds) => clockLabel(seconds, timeFormat));
    return trips === 1 && first === last
      ? t('page.day_line_single', { day, first })
      : t('page.day_line', { day, trips: t('route.trips', { count: trips }), first, last });
  });

  // The busiest day type's busiest table gives the ends; the stops follow its order.
  const busiest = regular.reduce<(typeof regular)[number] | null>((best, entry) => (!best || entry.trips > best.trips ? entry : best), null);
  const tables = [...(busiest?.tables ?? [])].sort((a, b) => columnsOf(b) - columnsOf(a));
  const ends = tables[0]?.rows.map((row) => tidy(row.name));
  const endpoints = ends && ends.length >= 2 && ends[0] !== ends[ends.length - 1] ? [ends[0], ends[ends.length - 1]] : null;
  const dayNames = regular.map(({ dayType }) => weekdayName(text, dayType.weekdays));
  const daysText = joinAnd(dayNames.map((day) => inText(day, locale)), locale);
  const vars = { route: title, mode: modeLabel(text, mode), first: endpoints?.[0] ?? '', last: endpoints?.[1] ?? '', days: daysText };
  const intro = endpoints && dayNames.length
    ? t('route.intro_both', vars)
    : endpoints
      ? t('route.intro_ends', vars)
      : dayNames.length
        ? t('route.intro_days', vars)
        : '';

  const exceptions = span ? types.filter((dayType) => !dayType.regular).map((dayType) => exceptionName(text, dayType.dates, span)) : [];

  return {
    key: route.key,
    badge,
    name,
    title,
    colors: [color, textColor(color, route.textColor)],
    mode,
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
    stops: stopNames(source, data, tables),
    url: translate('routes.route_url', id, route.url),
  };
}

/** The route's stops: the busiest table's in its order, then the other tables', then any other stop of the route, each station once. */
function stopNames(source: ReturnType<typeof routeDataSource>, data: RouteData, tables: Timetable[]): StopName[] {
  const seen = new Set<string>();
  const out: StopName[] = [];
  const add = (id: string) => {
    if (seen.has(id)) return;
    seen.add(id);
    const name = tidy(source.place(id)?.name ?? '');
    out.push(name ? { name, unnamed: false } : { name: id, unnamed: true });
  };
  for (const table of tables) {
    for (const row of table.rows) add(row.stopId);
  }
  const station = (id: string): string => {
    let at = id;
    for (let parent = source.place(at)?.parent; parent && source.place(parent); parent = source.place(at)?.parent) {
      at = parent;
    }
    return at;
  };
  for (const pattern of data.patterns) {
    for (const stop of pattern.stops) add(station(data.stops.id[stop]));
  }
  return out;
}

