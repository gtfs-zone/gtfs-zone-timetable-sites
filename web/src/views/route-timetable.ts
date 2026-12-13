// A route file's timetables in one page set: its text translated, the window
// from today (web-common's windowTimetables) and the day views over it.
import type { TimetableWindow } from 'gtfs-zone-web-common/gtfs/day-types';
import { epochDay, type EpochDay } from 'gtfs-zone-web-common/gtfs/service-rule';
import { routeDataSource, windowTimetables, type Timetable, type TimetableSource } from 'gtfs-zone-web-common/gtfs/timetable';

import type { RouteData, Translations } from '../../../schema/site-data';
import type { PlainText } from '../i18n';
import type { UiLocale } from '../i18n/format';
import type { TimeFormat } from '../text/days';
import { bookingMarks, dayViews, type DayView, type DayViewOptions, type RouteStops } from './timetable';

/** A field in `lang` where translations.txt gives it: by record id, else by value, else the feed's own. */
function translated(translations: Translations | undefined, lang: string, field: string, id: string, value: string): string {
  const rows = translations?.[lang]?.[field];
  return rows?.[id] || (value ? rows?.[`=${value}`] : undefined) || value;
}

/** The route data with its stop names and codes, headsigns and trip short names in `lang`. */
export function translatedData(data: RouteData, lang: string): RouteData {
  const tr = data.translations;
  if (!tr?.[lang]) return data;
  const { stops, trips } = data;
  const column = <T extends string | null>(values: T[] | undefined, field: string, ids: string[]) =>
    values?.map((value, i) => (value ? translated(tr, lang, field, ids[i], value) : value) as T);
  return {
    ...data,
    stops: { ...stops, name: column(stops.name, 'stops.stop_name', stops.id), code: column(stops.code, 'stops.stop_code', stops.id) },
    trips: {
      ...trips,
      headsign: column(trips.headsign, 'trips.trip_headsign', trips.id),
      shortName: column(trips.shortName, 'trips.trip_short_name', trips.id),
    },
  };
}

/**
 * stop_id to its name's reading and the reading's code, for stops whose name
 * translations.txt gives in a reading code (`codes`, the first first) and
 * whose name in `lang` is the feed's own or the default language's.
 */
export function stopReadings(data: RouteData, lang: string, defaultLang: string, codes: readonly string[]): Map<string, [string, string]> {
  const out = new Map<string, [string, string]>();
  const tr = data.translations;
  data.stops.id.forEach((id, i) => {
    const own = data.stops.name?.[i] ?? '';
    if (!own) return;
    const shown = translated(tr, lang, 'stops.stop_name', id, own);
    if (shown !== own && shown !== translated(tr, defaultLang, 'stops.stop_name', id, own)) return;
    for (const code of codes) {
      const reading = translated(tr, code, 'stops.stop_name', id, own);
      if (reading !== own) {
        out.set(id, [reading, code]);
        break;
      }
    }
  });
  return out;
}

/** The route's stops for its tables: places, points and group members. */
export function routeStops(data: RouteData, source: TimetableSource): RouteStops {
  const index = new Map(data.stops.id.map((id, i) => [id, i]));
  return {
    source,
    point(stopId) {
      const i = index.get(stopId);
      const lat = i === undefined ? null : data.stops.lat?.[i];
      const lon = i === undefined ? null : data.stops.lon?.[i];
      return lat === null || lat === undefined || lon === null || lon === undefined ? null : [lat, lon];
    },
    members: (groupId) => data.flex?.groups?.[groupId]?.stops ?? [],
  };
}

export interface RouteTimetableOptions extends Omit<DayViewOptions, 'today' | 'bookings' | 'readings'> {
  lang: string;
  defaultLang: string;
  /** Reading codes (summary.languages.readings). */
  readings: readonly string[];
  format: TimeFormat;
  days: number;
  /** The feed's first service date. */
  feedFirst: string | null;
}

export interface RouteTimetable {
  window: TimetableWindow;
  tables: Timetable[];
  days: DayView[];
  source: TimetableSource;
  stops: RouteStops;
  /** Booking mark by booking_rule_id. */
  bookings: Map<string, string>;
  /** The route data in the page set's language. */
  data: RouteData;
}

/** The route's timetables from `today` (the feed's local date), or null when it has none. */
export function routeTimetable(
  text: PlainText,
  raw: RouteData,
  timezone: string,
  today: EpochDay,
  options: RouteTimetableOptions,
): RouteTimetable | null {
  const data = translatedData(raw, options.lang);
  const source = routeDataSource(data, timezone);
  const built = windowTimetables(source, today, options.feedFirst ? epochDay(options.feedFirst) : null, options.days);
  if (!built) return null;
  const stops = routeStops(data, source);
  const bookings = bookingMarks(built.tables);
  const days = dayViews(text, stops, built.tables, options.format, {
    ...options,
    today,
    bookings,
    readings: stopReadings(raw, options.lang, options.defaultLang, options.readings),
  });
  return { ...built, days, source, stops, bookings, data };
}

/** What the timetable island needs of the feed page, as its JSON config. */
export interface TimetableConfig {
  /** The page set's language and UI catalog. */
  lang: string;
  locale: UiLocale;
  defaultLang: string;
  readings: string[];
  timeFormat: TimeFormat;
  horizonDays: number;
  /** The feed's first service date. */
  feedFirst: string | null;
  /** Amenities marked with icons, feed-wide. */
  marked: string[];
  tripUpdates: string | null;
  vehicles: string | null;
  /** The feed's fares when readable: 'v2' with leg rules, 'v1', else ''. */
  fares: 'v1' | 'v2' | '';
  /** A fares page sits at `fares/` next to the feed page. */
  faresPage: boolean;
  /** Route maps are drawn. */
  map: boolean;
}
