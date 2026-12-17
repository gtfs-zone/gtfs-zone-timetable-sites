// What a route's feed page section says of its service, over route data in one
// language: day types over its whole service, each regular one's typical day
// with its trip count and first and last trip start, and the stops of the
// busiest one's tables. The facts web-common's serviceDayTypes and
// routeTimetables give, without building tables: a large feed's page has
// hundreds of routes, each with thousands of trips.
import {
  dayTypes,
  startDayOffset,
  textSpan,
  timezoneShift,
  typicalDay,
  type DateSpan,
  type DayTypeTrip,
} from 'gtfs-zone-web-common/gtfs/day-types';
import { routeSequence, type RouteSequence } from 'gtfs-zone-web-common/gtfs/route-sequence';
import type { RouteSource, RouteSourceStopTime } from 'gtfs-zone-web-common/gtfs/route-source';
import { decodeServiceRule, type EpochDay, type ServiceDates } from 'gtfs-zone-web-common/gtfs/service-rule';

import type { RouteData } from '../../../schema/site-data';

const DAY_SECONDS = 86_400;
/** web-common's timetable constants: a headsign group's share of stops, exact departures per column. */
const BRANCH_OVERLAP = 0.5;
const MAX_EXACT_DEPARTURES = 60;

export interface Place {
  kind: '' | 'location' | 'group';
  name: string;
  parent: string | null;
  timezone: string;
}

export interface RegularDay {
  /** 0 for Monday to 6 for Sunday. */
  weekdays: number[];
  /** Trips on the typical day. */
  trips: number;
  /** Earliest and latest trip start that day, in seconds. */
  span: [number, number] | null;
}

export interface RouteFacts {
  /** The dates the text describes (web-common's textSpan). */
  span: DateSpan | null;
  regular: RegularDay[];
  /** Each exception day type's dates. */
  exceptions: EpochDay[][];
  /** Row stop ids of the busiest regular day type's tables, most columns first. */
  tables: string[][];
  services: ServiceDates[];
}

interface Pattern {
  index: number;
  places: string[];
  stations: string[];
  /** The stations as one string, a headsign-less trip's group key. */
  stationKey: string;
  /** Equal for patterns whose stop times read the same in a trip key. */
  content: number;
  refs: RouteSourceStopTime[];
  /** Each GTFS-Flex window's start, else null. */
  windows: (number | null)[];
}

interface Times {
  /** Times from the trip start, null where the stop has none. */
  departure: (number | null)[];
  arrival: (number | null)[];
  /** Index of the first timed stop, -1 for none. */
  first: number;
  /** Equal for profiles whose times differ by a constant. */
  shape: number;
}

interface Trip {
  id: string;
  service: number;
  direction: number | null;
  headsign: string;
  shortName: string;
  pattern: Pattern;
  times: Times;
  start: number;
  frequencies: [number, number, number, number][];
}

/** Interns values by a string form: equal forms, equal numbers. */
function interner(): (form: string) => number {
  const ids = new Map<string, number>();
  return (form) => {
    let id = ids.get(form);
    if (id === undefined) ids.set(form, (id = ids.size));
    return id;
  };
}

/** The route file's stops and GTFS-Flex places by id, named as a timetable names them. */
export function routePlaces(data: RouteData): Map<string, Place> {
  const { stops } = data;
  const flexKind = (id: string): Place['kind'] =>
    data.flex?.locations?.[id] ? 'location' : data.flex?.groups?.[id] ? 'group' : '';
  const places = new Map<string, Place>();
  stops.id.forEach((id, i) => {
    const kind = flexKind(id);
    const parent = stops.parent?.[i];
    places.set(id, {
      kind,
      name: kind === 'location' ? data.flex!.locations![id].name : kind === 'group' ? data.flex!.groups![id].name : (stops.name?.[i] ?? ''),
      parent: parent === null || parent === undefined ? null : stops.id[parent],
      timezone: stops.tz?.[i] ?? '',
    });
  });
  return places;
}

/** The facts of route data; stop names, and so their translations, change none of them. */
export function routeFacts(data: RouteData, timezone: string): RouteFacts {
  const { stops, trips } = data;
  const places = routePlaces(data);
  const stations = new Map<string, string>();
  const station = (id: string): string => {
    let at = stations.get(id);
    if (at === undefined) {
      at = id;
      for (let parent = places.get(at)?.parent; parent && places.get(parent); parent = places.get(at)?.parent) at = parent;
      stations.set(id, at);
    }
    return at;
  };
  const stopTimezone = (id: string): string => {
    const place = places.get(id);
    if (!place) return '';
    return place.timezone || !place.parent ? place.timezone : stopTimezone(place.parent);
  };
  const stopIdOf = (place: string) => (places.get(place)?.kind ? '' : place);

  const contentId = interner();
  const patterns = data.patterns.map((pattern, index): Pattern => {
    const placeIds = pattern.stops.map((stop) => stops.id[stop]);
    const stations = placeIds.map(station);
    const content = placeIds.map((place, j) => {
      const flex = pattern.flex?.[j];
      return [
        place,
        pattern.pickup?.[j] ?? 0,
        pattern.dropOff?.[j] ?? 0,
        flex && flex[0] !== null && flex[1] !== null ? [flex[0], flex[1]] : null,
        flex ? [...new Set([flex[2], flex[3]].filter(Boolean))] : [],
      ];
    });
    return {
      index,
      places: placeIds,
      stations,
      stationKey: stations.join('\0'),
      content: contentId(JSON.stringify(content)),
      refs: placeIds.map((id, i): RouteSourceStopTime => {
        const kind = places.get(id)?.kind;
        return { ref: { kind: kind === 'location' ? 'location' : kind === 'group' ? 'location_group' : 'stop', id }, stop_sequence: i };
      }),
      windows: placeIds.map((_, j) => {
        const flex = pattern.flex?.[j];
        return flex && flex[0] !== null && flex[1] !== null ? flex[0] : null;
      }),
    };
  });

  const shapeId = interner();
  const profiles = data.patterns.map((pattern) =>
    pattern.profiles.map((profile): Times => {
      const dwell = new Map(profile.arr ?? []);
      const departure: (number | null)[] = [];
      const arrival: (number | null)[] = [];
      let at = 0;
      let first = -1;
      profile.dep.forEach((step, j) => {
        if (step === null || step === undefined) {
          departure.push(null);
          arrival.push(null);
          return;
        }
        at += step;
        if (first < 0) first = j;
        departure.push(at);
        arrival.push(at - (dwell.get(j) ?? 0));
      });
      const base = first < 0 ? 0 : departure[first]!;
      const relative = (times: (number | null)[]) => times.map((time) => (time === null ? null : time - base));
      return { departure, arrival, first, shape: shapeId(JSON.stringify([relative(departure), relative(arrival)])) };
    }),
  );

  const sourceTrips = trips.id.map((id, i): Trip => ({
    id,
    service: trips.service[i],
    direction: trips.direction[i],
    headsign: trips.headsign?.[i] ?? '',
    shortName: trips.shortName?.[i] ?? '',
    pattern: patterns[trips.pattern[i]],
    times: profiles[trips.pattern[i]][trips.profile[i]],
    start: trips.start[i] ?? 0,
    frequencies: data.frequencies?.[String(i)] ?? [],
  }));
  const departureAt = (trip: Trip, j: number) => {
    const time = trip.times.departure[j];
    return time === null ? null : trip.start + time;
  };
  const arrivalAt = (trip: Trip, j: number) => {
    const time = trip.times.arrival[j];
    return time === null ? null : trip.start + time;
  };
  /** web-common's tripDayOffset. */
  const dayOffset = (trip: Trip, day: EpochDay): number => {
    const j = trip.times.first;
    if (j < 0) return 0;
    return startDayOffset(departureAt(trip, j)!, stopTimezone(stopIdOf(trip.pattern.places[j])), timezone, day);
  };

  const services = data.services.map(decodeServiceRule);
  const span = textSpan(services);
  if (!span) {
    return { span, regular: [], exceptions: [], tables: [], services };
  }
  // A trip key and identity as web-common's tripKey and tripIdentity tell trips apart.
  const typeTrips = sourceTrips.map((trip): DayTypeTrip => {
    const named = JSON.stringify([trip.direction, trip.shortName, trip.headsign]);
    const { times } = trip;
    const base = times.first < 0 ? 0 : departureAt(trip, times.first);
    const first = trip.pattern.places.length
      ? [stopIdOf(trip.pattern.places[0]), arrivalAt(trip, 0), departureAt(trip, 0)]
      : [];
    return {
      id: trip.id,
      key: `${trip.pattern.content} ${times.shape} ${base} ${named} ${trip.frequencies.length ? JSON.stringify(trip.frequencies) : ''}`,
      identity: `${named} ${JSON.stringify(first)}`,
      service: trip.service,
      shift: dayOffset(trip, span.start),
    };
  });
  const types = dayTypes(typeTrips, services, span);

  // Trips by direction, then headsign group, as web-common's routeTimetables splits them.
  const byDirection = new Map<number, Trip[]>();
  for (const trip of sourceTrips) {
    if (!trip.pattern.places.length) continue;
    const direction = trip.direction ?? 0;
    let list = byDirection.get(direction);
    if (!list) byDirection.set(direction, (list = []));
    list.push(trip);
  }
  const groups = [...byDirection.keys()].sort((a, b) => a - b).flatMap((direction) => branches(byDirection.get(direction)!));

  const name = (id: string) => places.get(id)?.name || undefined;
  const tablesOf = (date: EpochDay, tripIds: string[]): Table[] => {
    const ids = new Set(tripIds);
    return groups.flatMap((group) => {
      const running = group.filter((trip) => ids.has(trip.id));
      return running.length ? [table(running, date)] : [];
    });
  };
  // A stop order depends only on the trips' patterns in the order they first
  // come and their trip counts, which day types often share.
  const sequences = new Map<string, { sequence: RouteSequence; tripOf: Map<Pattern, string> }>();
  const sequenceOf = (running: Trip[]) => {
    const counts = new Map<Pattern, number>();
    for (const trip of running) counts.set(trip.pattern, (counts.get(trip.pattern) ?? 0) + 1);
    const key = [...counts].map(([pattern, count]) => `${pattern.index}x${count}`).join(',');
    let known = sequences.get(key);
    if (!known) {
      const byId = new Map(running.map((trip) => [trip.id, trip]));
      const source: RouteSource = {
        tripsForRoute: () => running.map((trip) => ({ trip_id: trip.id })),
        stopTimesForTrip: (id) => byId.get(id)!.pattern.refs,
        stationRoot: station,
        stopName: name,
        locationGroupName: name,
        zoneName: name,
        refName: (ref) => name(ref.id),
      };
      const tripOf = new Map<Pattern, string>();
      for (const trip of running) if (!tripOf.has(trip.pattern)) tripOf.set(trip.pattern, trip.id);
      known = { sequence: routeSequence(source, data.routes[0]?.id ?? '', ''), tripOf };
      sequences.set(key, known);
    }
    return known;
  };
  const table = (running: Trip[], day: EpochDay): Table => {
    const { sequence, tripOf } = sequenceOf(running);
    const rows = sequence.stops.map((stop) => stop.ref.id);
    const shifts = rows.map((id) => {
      const zone = stopTimezone(id);
      return zone && zone !== timezone ? timezoneShift(zone, timezone, day) : 0;
    });
    const starts: number[] = [];
    let columns = 0;
    for (const trip of running) {
      const dayShift = -dayOffset(trip, day) * DAY_SECONDS;
      const begin = firstTime(trip, rows.length, (j) => sequence.positionOf(tripOf.get(trip.pattern)!, j), shifts, dayShift);
      for (const [headway, offset] of tripColumns(trip)) {
        columns++;
        if (headway) {
          const [start, end, gap] = headway;
          const last = gap > 0 ? start + Math.floor((end - start - 1) / gap) * gap : start;
          starts.push(start, Math.max(start, last));
        } else if (begin !== null) {
          starts.push(begin + offset);
        }
      }
    }
    return { rows, columns, starts };
  };

  /** The time of the trip's column at its first row with one: a departure, else an arrival, else a GTFS-Flex window's start. */
  function firstTime(trip: Trip, size: number, positionOf: (j: number) => number | null, shifts: number[], dayShift: number): number | null {
    // undefined where the trip has no cell.
    const departure: (number | null | undefined)[] = new Array(size).fill(undefined);
    const arrival: (number | null | undefined)[] = new Array(size).fill(undefined);
    const window: (number | null | undefined)[] = new Array(size).fill(undefined);
    let top = size;
    trip.pattern.places.forEach((_, j) => {
      const row = positionOf(j);
      if (row === null) return;
      const shift = shifts[row] + dayShift;
      const dep = departureAt(trip, j);
      const arr = arrivalAt(trip, j);
      const own = trip.pattern.windows[j];
      departure[row] = dep === null ? null : dep + shift;
      // Two platforms of one station in a row: the cell keeps the first arrival.
      if (arrival[row] === undefined || arrival[row] === null) arrival[row] = arr === null ? null : arr + shift;
      window[row] = own === null ? null : own + shift;
      if (row < top) top = row;
    });
    for (let row = top; row < size; row++) {
      if (departure[row] === undefined) continue;
      const time = departure[row] ?? arrival[row] ?? window[row];
      if (time !== null && time !== undefined) return time;
    }
    return null;
  }

  /** web-common's tripColumns: per column, its headway as [start, end, headway_secs] and its time shift. */
  function tripColumns(trip: Trip): [[number, number, number] | null, number][] {
    if (!trip.frequencies.length) return [[null, 0]];
    const j = trip.times.first;
    const first = j < 0 ? 0 : departureAt(trip, j)!;
    const out: [[number, number, number] | null, number][] = [];
    for (const [start, end, headwaySecs, exact] of trip.frequencies) {
      const count = headwaySecs > 0 ? Math.max(0, Math.ceil((end - start) / headwaySecs)) : Infinity;
      if (exact && count <= MAX_EXACT_DEPARTURES) {
        for (let departure = start; departure < end; departure += headwaySecs) out.push([null, departure - first]);
      } else {
        out.push([[start, end, headwaySecs], start - first]);
      }
    }
    return out;
  }

  const regular: (RegularDay & { tables: Table[] })[] = types
    .filter((dayType) => dayType.regular)
    .map((dayType) => {
      // With no trip on only some dates every date has the same trips: the first is typical.
      const typical = dayType.partial.size ? typicalDay(dayType) : { date: dayType.dates[0], tripIds: dayType.tripIds };
      const tables = tablesOf(typical.date, typical.tripIds);
      const starts = tables.flatMap((t) => t.starts);
      let low = Infinity;
      let high = -Infinity;
      for (const start of starts) {
        if (start < low) low = start;
        if (start > high) high = start;
      }
      return { weekdays: dayType.weekdays, trips: typical.tripIds.length, span: starts.length ? [low, high] : null, tables };
    });
  const busiest = regular.reduce<(typeof regular)[number] | null>((best, entry) => (!best || entry.trips > best.trips ? entry : best), null);
  return {
    span,
    regular: regular.map(({ weekdays, trips: count, span: times }) => ({ weekdays, trips: count, span: times })),
    exceptions: types.filter((dayType) => !dayType.regular).map((dayType) => dayType.dates),
    tables: [...(busiest?.tables ?? [])].sort((a, b) => b.columns - a.columns).map((t) => t.rows),
    services,
  };
}

interface Table {
  rows: string[];
  columns: number;
  starts: number[];
}

/** web-common's branches: trips split into headsign groups whose stations overlap enough, in trip order. */
function branches(trips: Trip[]): Trip[][] {
  const keyOf = (trip: Trip) => trip.headsign || trip.pattern.stationKey;
  const stopsByKey = new Map<string, Set<string>>();
  const added = new Map<string, Set<Pattern>>();
  for (const trip of trips) {
    const key = keyOf(trip);
    let stations = stopsByKey.get(key);
    if (!stations) {
      stopsByKey.set(key, (stations = new Set()));
      added.set(key, new Set());
    }
    const seen = added.get(key)!;
    if (seen.has(trip.pattern)) continue;
    seen.add(trip.pattern);
    for (const id of trip.pattern.stations) stations.add(id);
  }
  const names = [...stopsByKey.keys()];
  const parent = new Map(names.map((name) => [name, name]));
  const root = (name: string): string => {
    while (parent.get(name) !== name) name = parent.get(name)!;
    return name;
  };
  names.forEach((a, i) => {
    const sa = stopsByKey.get(a)!;
    for (const b of names.slice(i + 1)) {
      const sb = stopsByKey.get(b)!;
      let shared = 0;
      for (const stop of sa) if (sb.has(stop)) shared++;
      if (shared / Math.min(sa.size, sb.size) >= BRANCH_OVERLAP) parent.set(root(b), root(a));
    }
  });
  const groups = new Map<string, Trip[]>();
  for (const trip of trips) {
    const key = root(keyOf(trip));
    let list = groups.get(key);
    if (!list) groups.set(key, (list = []));
    list.push(trip);
  }
  return [...groups.values()];
}

/**
 * Whether two copies of a route's trips (in two languages) tell trips apart
 * alike: their headsigns and trip names equal and empty for the same trips.
 * Then their facts are the same, as only that equality reaches them.
 */
export function tripsReadAlike(a: RouteData, b: RouteData): boolean {
  return sameClasses(a.trips.headsign, b.trips.headsign) && sameClasses(a.trips.shortName, b.trips.shortName);
}

function sameClasses(a: string[] | undefined, b: string[] | undefined): boolean {
  if (a === b) return true;
  const forward = new Map<string, string>();
  const backward = new Map<string, string>();
  const count = Math.max(a?.length ?? 0, b?.length ?? 0);
  for (let i = 0; i < count; i++) {
    const x = a?.[i] ?? '';
    const y = b?.[i] ?? '';
    if (!x !== !y || (forward.get(x) ?? y) !== y || (backward.get(y) ?? x) !== x) return false;
    forward.set(x, y);
    backward.set(y, x);
  }
  return true;
}
