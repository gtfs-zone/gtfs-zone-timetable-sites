// A route's timetables as the island shows them: days in page order, each
// with its notes and tables, a table's column heads, rows (rail, stop
// number, zone, readings) and cells, and its legend. A port of pages.py's
// day_views and table_view over web-common's timetables. Free of the DOM.
import { tripDates, type DayType } from 'gtfs-zone-web-common/gtfs/day-types';
import { routeGraph, type RailRow } from 'gtfs-zone-web-common/gtfs/route-graph';
import { endpointThreshold, gutterWidth, isEndpoint, laneX, rowPaths } from 'gtfs-zone-web-common/gtfs/route-strip';
import { isoDate, type EpochDay, type ServiceDates } from 'gtfs-zone-web-common/gtfs/service-rule';
import { cellTime, type Timetable, type TimetableCell, type TimetableColumn, type TimetableSource } from 'gtfs-zone-web-common/gtfs/timetable';

import type { PlainText } from '../i18n';
import { longDate } from '../i18n/format';
import { clockLabel, dayName, dayNotes, tripNote, type TimeFormat } from '../text/days';

/** Arrival and departure are both shown when they differ by more than this. */
const DWELL_SECONDS = 60;

/** Amenities the tables mark with icons, by name: bikes on trips, wheelchairs on trips and at stops. */
export type Amenity = 'bikes' | 'trips' | 'stops';
export const AMENITY_ICONS: Record<Amenity, string> = { bikes: 'bike', trips: 'wheelchair', stops: 'wheelchair' };

/** A time as a cell shows it: clock text, PM for bold in 12h tables, and days past the service day. */
export interface TimeText {
  text: string;
  pm: boolean;
  days: number;
}

export interface CellView {
  time: TimeText | null;
  untimed: boolean;
  /** 'd' drop off only, 'p' pick up only, 'f' on request. */
  mark: string;
  arrival: TimeText | null;
  /** A GTFS-Flex window's start and end, in place of a time. */
  window: [TimeText, TimeText] | null;
  /** The booking marks of the cell's booking rules. */
  booking: string;
}

export interface ColumnHead {
  number: string;
  headsign: string;
  every: string;
  shaded: boolean;
  note: string;
  bikes: boolean;
  wheelchair: boolean;
}

export interface HeadsignSpan {
  text: string;
  span: number;
  shaded: boolean;
}

export interface RowView {
  stopId: string;
  name: string;
  /** The stop's timezone abbreviation when it is not the route's. */
  zone: string;
  cells: CellView[];
  google: string;
  /** SVG paths of the row's rail, empty for a straight lane 0 drawn by CSS. */
  paths: string[];
  /** CSS halves of a straight rail: 'u' above the dot, 'd' below. */
  rail: string;
  dotX: number;
  solid: boolean;
  wheelchair: boolean;
  num: number;
  /** Times here are approximate (timepoint=0), dimmed. */
  approx: boolean;
  code: string;
  platform: string;
  fareZone: string;
  reading: string;
  readingLang: string;
  /** A GTFS-Flex location the feed gives no name; `name` is its id. */
  unnamed: boolean;
  /** A location group's stop names. */
  members: string[];
}

/** A legend entry, led by an icon when `icon` is set, or by a note letter when `letter` is. */
export interface LegendKey {
  icon: string;
  text: string;
  letter: string;
}

export interface TableView {
  title: string;
  anchor: string;
  heads: ColumnHead[];
  headsigns: HeadsignSpan[];
  showNumbers: boolean;
  showHeadsigns: boolean;
  showNotes: boolean;
  showAmenities: boolean;
  rows: RowView[];
  legend: LegendKey[];
  trips: number;
  gutter: number;
  /** The rail returns to its first stop, on lane 0 (route-graph's loop). */
  loop: boolean;
  /** For live times: each column's trip id ('' for a frequency column). */
  tripIds: string[];
  stopIds: string[];
  /** Each column's times in the route's zone from its service day's start, whole minutes, as seconds. */
  sched: (number | null)[][];
  /** Minutes each row's zone adds to `sched`. */
  shifts: number[];
}

export interface DayView {
  anchor: string;
  name: string;
  notes: string[];
  tables: TableView[];
  /** Trips run over the window, each once per date it runs. */
  runs: number;
  trips: number;
  first: string;
  last: string;
  valid: string;
}

export interface DayViewOptions {
  /** Amenities marked feed-wide (some yes, some not). */
  marked?: ReadonlySet<string>;
  /** The feed's today, for the valid line. */
  today?: EpochDay | null;
  /** Fare zone badge text by station. */
  fareZones?: ReadonlyMap<string, string>;
  /** Booking mark by booking_rule_id (`bookingMarks`). */
  bookings?: ReadonlyMap<string, string>;
  /** A stop's name reading and its language code, by stop_id. */
  readings?: ReadonlyMap<string, [string, string]>;
}

/** Runs of whitespace collapsed, ends trimmed. */
const tidy = (value: string) => value.split(/\s+/).filter(Boolean).join(' ');

export function slugify(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
}

/** Clock time without AM/PM; PM marked for bold in 12h tables. */
export function clock(seconds: number, format: TimeFormat): TimeText {
  const minutes = Math.floor(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const rest = minutes - days * 1440;
  const hours = Math.floor(rest / 60);
  const minute = String(rest % 60).padStart(2, '0');
  if (format === '24h') return { text: `${String(hours).padStart(2, '0')}:${minute}`, pm: false, days };
  return { text: `${((hours + 11) % 12) + 1}:${minute}`, pm: hours >= 12, days };
}

export function cellView(cell: TimetableCell | null, format: TimeFormat, bookings?: ReadonlyMap<string, string>): CellView {
  const empty: CellView = { time: null, untimed: false, mark: '', arrival: null, window: null, booking: '' };
  if (!cell) return empty;
  const booking = cell.booking.map((rule) => bookings?.get(rule) ?? '').join(' ');
  let mark = '';
  if (!cell.pickup && cell.dropOff) mark = 'd';
  else if (cell.pickup && !cell.dropOff) mark = 'p';
  if (cell.request) mark += 'f';
  const time = cellTime(cell);
  if (cell.window && time === null) {
    return { ...empty, mark, booking, window: [clock(cell.window[0], format), clock(cell.window[1], format)] };
  }
  if (time === null) return { ...empty, untimed: true, mark, booking };
  const arrival =
    cell.arrival !== null && cell.departure !== null && cell.departure - cell.arrival > DWELL_SECONDS
      ? clock(cell.arrival, format)
      : null;
  return { ...empty, time: clock(time, format), mark, arrival, booking };
}

/** booking_rule_id to its cell mark, in order of first use: 'b' when the tables use one rule, else 'b1', 'b2', ... */
export function bookingMarks(tables: Timetable[]): Map<string, string> {
  const rules = new Set<string>();
  for (const table of tables) {
    for (const column of table.columns) {
      for (const cell of column.cells) for (const rule of cell?.booking ?? []) rules.add(rule);
    }
  }
  if (rules.size === 1) return new Map([[[...rules][0], 'b']]);
  return new Map([...rules].map((rule, i) => [rule, `b${i + 1}`]));
}

const firstTime = (column: TimetableColumn): number | null => {
  for (const cell of column.cells) {
    const time = cell && cellTime(cell);
    if (time !== null && time !== undefined) return time;
  }
  return null;
};

/** Alternate shading each time the hour of a column's first time changes. */
function hourShading(columns: TimetableColumn[]): boolean[] {
  let shaded = true;
  let hour: number | null = null;
  return columns.map((column) => {
    const first = firstTime(column);
    const thisHour = first === null ? null : Math.floor(first / 3600);
    if (thisHour !== hour) {
      shaded = !shaded;
      hour = thisHour;
    }
    return shaded;
  });
}

// Headsigns naming a service or a loop rather than a place to head to.
const NOT_A_PLACE = /\b(loop|clockwise|counterclockwise|inbound|outbound|train|special)\b/i;

function tableTitle({ t }: PlainText, headsigns: string[]): string {
  const text = headsigns.join(' / ');
  if (headsigns.some((h) => NOT_A_PLACE.test(h) || !/^[\p{L}\p{N}]/u.test(h))) return text;
  return t('table.to', { places: text });
}

/** Adjacent columns with the same headsign share one header cell. */
function headsignSpans(heads: ColumnHead[]): HeadsignSpan[] {
  const spans: HeadsignSpan[] = [];
  for (const head of heads) {
    const last = spans[spans.length - 1];
    if (last && last.text === head.headsign) {
      last.span++;
      last.shaded &&= head.shaded;
    } else {
      spans.push({ text: head.headsign, span: 1, shaded: head.shaded });
    }
  }
  return spans;
}

/** The zone's abbreviation on `day`, as 'CDT', else its name. */
export function zoneLabel(zone: string | null, day: EpochDay): string {
  if (!zone) return '';
  try {
    const parts = new Intl.DateTimeFormat('en-US', { timeZone: zone, timeZoneName: 'short' }).formatToParts(
      new Date((day * 86_400 + 12 * 3600) * 1000),
    );
    const name = parts.find((p) => p.type === 'timeZoneName')?.value ?? '';
    return name && !/^(GMT|UTC)?[+-]/.test(name) && name !== 'GMT' && name !== 'UTC' ? name : zone;
  } catch {
    return zone;
  }
}

/** Whether the row is only lane 0 running straight, drawn by CSS. */
function straight(row: RailRow, loop: boolean): boolean {
  const lane0 = (lanes: number[]) => lanes.length === 0 || (lanes.length === 1 && lanes[0] === 0);
  return !loop && row.lane === 0 && !row.through.length && lane0(row.merges) && lane0(row.branches);
}

/** A to Z, then AA, AB and on, like spreadsheet columns. */
export function noteLetter(index: number): string {
  let letters = '';
  let rest = index + 1;
  while (rest) {
    const digit = (rest - 1) % 26;
    letters = String.fromCharCode(65 + digit) + letters;
    rest = Math.floor((rest - 1) / 26);
  }
  return letters;
}

/** Google Maps URL for a point, empty without one. */
function googleLink(lat: number | null | undefined, lon: number | null | undefined): string {
  if (lat === null || lat === undefined || lon === null || lon === undefined) return '';
  return `https://www.google.com/maps/search/?api=1&query=${lat.toFixed(5)},${lon.toFixed(5)}`;
}

/** What a table needs of the route beyond its timetables: stop places and points, and group members. */
export interface RouteStops {
  source: TimetableSource;
  /** A stop's [lat, lon], if the feed gives one. */
  point(stopId: string): [number, number] | null;
  /** A location group's stop_ids. */
  members(groupId: string): string[];
}

export function tableView(
  text: PlainText,
  stops: RouteStops,
  table: Timetable,
  format: TimeFormat,
  anchor: string,
  numbers: ReadonlyMap<string, number>,
  options: DayViewOptions = {},
): TableView {
  const { t } = text;
  const marked = options.marked ?? new Set<string>();
  // Per column its date note, lettered by its first column.
  const notes = table.columns.map((column) => tripNote(text, table.dayType, column.tripId));
  const letters = new Map<string, string>();
  for (const note of notes) if (note && !letters.has(note)) letters.set(note, noteLetter(letters.size));
  const shading = hourShading(table.columns);
  const heads = table.columns.map((column, i): ColumnHead => {
    let every = '';
    if (column.headway) {
      every = t('table.every', {
        minutes: Math.floor(column.headway.headwaySecs / 60),
        until: clockLabel(column.headway.end, format),
      });
    }
    return {
      number: tidy(column.shortName),
      headsign: tidy(column.headsign),
      every,
      shaded: shading[i],
      note: notes[i] ? letters.get(notes[i])! : '',
      bikes: marked.has('bikes') && column.bikes === 1,
      wheelchair: marked.has('trips') && column.wheelchair === 1,
    };
  });
  const graph = routeGraph(table.sequence);
  // Trips starting and ending at each row.
  const starts = table.rows.map(() => 0);
  const ends = table.rows.map(() => 0);
  for (const column of table.columns) {
    const served = column.cells.flatMap((cell, k) => (cell ? [k] : []));
    if (served.length) {
      starts[served[0]]++;
      ends[served[served.length - 1]]++;
    }
  }
  const threshold = endpointThreshold(table.columns.length);
  const rows = table.rows.map((row, k): RowView => {
    const rail = graph.rows[k];
    const isStraight = straight(rail, graph.loop);
    const place = stops.source.place(row.stopId);
    const point = stops.point(row.stopId);
    const reading = options.readings?.get(row.stopId);
    return {
      stopId: row.stopId,
      name: tidy(row.name),
      zone: zoneLabel(row.timezone, table.dayType.dates[0]),
      cells: table.columns.map((column) => cellView(column.cells[k], format, options.bookings)),
      google: row.kind ? '' : googleLink(point?.[0], point?.[1]),
      paths: isStraight ? [] : rowPaths(graph, k, { kind: 'stop', leadIn: false, leadOut: false }),
      rail: isStraight ? [rail.merges.length ? 'u' : '', rail.branches.length ? 'd' : ''].filter(Boolean).join(' ') : '',
      dotX: laneX(rail.lane),
      solid: isEndpoint({ startsHere: starts[k], endsHere: ends[k], serves: 0 }, threshold),
      wheelchair: marked.has('stops') && row.wheelchair === 1,
      num: numbers.get(row.stopId) ?? 0,
      approx: !row.exact,
      code: tidy(row.code),
      platform: tidy(row.platform),
      fareZone: options.fareZones?.get(row.stopId) ?? '',
      reading: reading && reading[0] !== row.name ? tidy(reading[0]) : '',
      readingLang: reading && reading[0] !== row.name ? reading[1] : '',
      unnamed: row.kind === 'location' && !place?.name,
      members: row.kind === 'group' ? stops.members(row.stopId).map((id) => tidy(stops.source.place(id)?.name ?? '')) : [],
    };
  });

  const cells = rows.flatMap((row) => row.cells);
  const shown = cells.flatMap((c) => [c.time, c.arrival, ...(c.window ?? [])].filter((x): x is TimeText => x !== null));
  const keys: string[] = [];
  if (format === '12h' && shown.some((time) => time.pm)) keys.push('pm');
  const days = new Set(shown.map((time) => time.days).filter(Boolean));
  if (days.size === 1 && days.has(1)) keys.push('next_day');
  else if ([...days].some((d) => d > 0)) keys.push('later_days');
  if ([...days].some((d) => d < 0)) keys.push('evening_before');
  if (cells.some((c) => c.untimed)) keys.push('untimed');
  if (cells.some((c) => c.window)) keys.push('window');
  if (rows.some((row) => row.unnamed)) keys.push('unnamed');
  if (cells.some((c) => c.mark.includes('d'))) keys.push('drop_off');
  if (cells.some((c) => c.mark.includes('p'))) keys.push('pick_up');
  if (cells.some((c) => c.mark.includes('f'))) keys.push('flag');
  if (cells.some((c) => c.arrival)) keys.push('dwell');
  if (rows.some((row) => row.approx && row.cells.some((c) => c.time))) keys.push('approx');
  const usedMarks = new Set(cells.flatMap((c) => c.booking.split(' ').filter(Boolean)));
  const icons: LegendKey[] = [];
  const shownIcons: Record<Amenity, boolean> = {
    bikes: heads.some((head) => head.bikes),
    trips: heads.some((head) => head.wheelchair),
    stops: rows.some((row) => row.wheelchair),
  };
  for (const name of Object.keys(AMENITY_ICONS) as Amenity[]) {
    if (shownIcons[name]) icons.push({ icon: AMENITY_ICONS[name], text: t(`amenity.${name}`), letter: '' });
  }
  const legend: LegendKey[] = [
    ...icons,
    ...[...letters].map(([note, letter]) => ({ icon: '', text: note, letter })),
    ...keys.map((key) => ({ icon: '', text: t(`legend.${key}` as Parameters<typeof t>[0]), letter: '' })),
    ...[...(options.bookings?.values() ?? [])]
      .filter((mark) => usedMarks.has(mark))
      .map((mark) => ({ icon: '', text: t('legend.booking', { mark }), letter: '' })),
  ];
  const headsigns = table.headsigns.map(tidy);
  return {
    title: tableTitle(text, headsigns),
    anchor,
    heads,
    headsigns: headsignSpans(heads),
    showNumbers: new Set(heads.map((head) => head.number)).size > 1,
    showHeadsigns: new Set(heads.map((head) => head.headsign)).size > 1,
    showNotes: letters.size > 0,
    showAmenities: heads.some((head) => head.bikes || head.wheelchair),
    rows,
    legend,
    trips: table.columns.length,
    gutter: gutterWidth(graph.laneCount),
    loop: graph.loop,
    tripIds: table.columns.map((column) => (column.headway ? '' : column.tripId)),
    stopIds: table.rows.map((row) => row.stopId),
    sched: table.columns.map((column) =>
      table.rows.map((row, k) => {
        const time = column.cells[k] && cellTime(column.cells[k]!);
        return time === null || time === undefined ? null : Math.floor((time - row.shift - column.dayShift) / 60) * 60;
      }),
    ),
    shifts: table.rows.map((row) => Math.floor(row.shift / 60)),
  };
}

/** Trips run over the window: each trip once per date it runs. */
export function tableRuns(table: Timetable): number {
  return table.columns.reduce((sum, column) => sum + tripDates(table.dayType, column.tripId).length, 0);
}

/** Regular day types in weekday order, then exceptions by date. */
function dayOrder(a: DayType, b: DayType): number {
  const key = (d: DayType): [number, number, number] => [d.regular ? 0 : 1, d.regular ? Math.min(...d.weekdays) : 0, d.dates[0]];
  const [x, y] = [key(a), key(b)];
  return x[0] - y[0] || x[1] - y[1] || x[2] - y[2];
}

/** Tables grouped by day type, busiest first by runs over the window; within a day, busiest table first. */
export function orderedDays(tables: Timetable[]): [DayType, Timetable[]][] {
  const byDay = new Map<DayType, Timetable[]>();
  for (const table of tables) byDay.set(table.dayType, [...(byDay.get(table.dayType) ?? []), table]);
  const dayRuns = new Map([...byDay].map(([day, group]) => [day, group.reduce((sum, table) => sum + tableRuns(table), 0)]));
  return [...byDay.keys()]
    .sort((a, b) => dayRuns.get(b)! - dayRuns.get(a)! || dayOrder(a, b))
    .map((day) => [
      day,
      [...byDay.get(day)!].sort((a, b) => tableRuns(b) - tableRuns(a) || (a.directionId ?? 0) - (b.directionId ?? 0)),
    ]);
}

/** stop_id to 1..N in order of first appearance among the rows of the tables in page order, so the map and tables share numbers. */
export function stopNumbers(tables: Timetable[]): Map<string, number> {
  const numbers = new Map<string, number>();
  for (const [, group] of orderedDays(tables)) {
    for (const table of group) {
      for (const row of table.rows) if (!row.kind && !numbers.has(row.stopId)) numbers.set(row.stopId, numbers.size + 1);
    }
  }
  return numbers;
}

/** Earliest and latest trip start over the tables; a frequency column's last start is the last headway before its end. */
function tripSpan(tables: Timetable[]): [number, number] | null {
  const starts: number[] = [];
  for (const table of tables) {
    for (const column of table.columns) {
      const headway = column.headway;
      if (headway) {
        const gap = headway.headwaySecs;
        const last = headway.start + Math.floor((headway.end - headway.start - 1) / gap) * gap;
        starts.push(headway.start, Math.max(headway.start, last));
        continue;
      }
      const first = firstTime(column);
      if (first !== null) starts.push(first);
    }
  }
  return starts.length ? [Math.min(...starts), Math.max(...starts)] : null;
}

/** Tables sharing a title within a day are titled by their first and last stops instead. */
function distinctTitles({ t }: PlainText, views: TableView[]): TableView[] {
  const counts = new Map<string, number>();
  for (const view of views) counts.set(view.title, (counts.get(view.title) ?? 0) + 1);
  return views.map((view) =>
    counts.get(view.title)! > 1 && view.rows.length
      ? { ...view, title: t('table.from_to', { first: view.rows[0].name, last: view.rows[view.rows.length - 1].name }) }
      : view,
  );
}

/** 'Valid until Dec 31, 2026.', or 'Valid from ... to ...' when service starts after `today`, from the services of the tables' trips. Empty for exception days. */
function validLabel(text: PlainText, source: TimetableSource, tables: Timetable[], today: EpochDay | null | undefined): string {
  const { t, locale } = text;
  if (!tables.length || !tables[0].dayType.regular) return '';
  const byId = tripsById(source);
  const services = new Set<ServiceDates>();
  for (const table of tables) {
    for (const column of table.columns) {
      const trip = byId.get(column.tripId);
      if (trip) services.add(source.services[trip.service]);
    }
  }
  const starts: number[] = [];
  const ends: number[] = [];
  for (const service of services) {
    if (service.last >= service.first) {
      starts.push(service.first);
      ends.push(service.last);
    }
    starts.push(...service.added);
    ends.push(...service.added);
  }
  if (!ends.length) return '';
  const first = Math.min(...starts);
  const last = Math.max(...ends);
  if (today !== null && today !== undefined && first > today) {
    return t('day.valid', {
      range: t('range.valid', { start: longDate(isoDate(first), locale), end: longDate(isoDate(last), locale) }),
    });
  }
  return t('day.valid_until', { date: longDate(isoDate(last), locale) });
}

const byIdCache = new WeakMap<TimetableSource, Map<string, TimetableSource['trips'][number]>>();
function tripsById(source: TimetableSource) {
  let map = byIdCache.get(source);
  if (!map) byIdCache.set(source, (map = new Map(source.trips.map((trip) => [trip.id, trip]))));
  return map;
}

/** A view per day type in page order (`orderedDays`), stops numbered by `stopNumbers`. */
export function dayViews(
  text: PlainText,
  stops: RouteStops,
  tables: Timetable[],
  format: TimeFormat,
  options: DayViewOptions = {},
): DayView[] {
  const numbers = stopNumbers(tables);
  const anchors = new Set<string>();
  return orderedDays(tables).map(([day, group]) => {
    const name = dayName(text, day);
    let anchor = slugify(name) || 'day';
    while (anchors.has(anchor)) anchor += '-2';
    anchors.add(anchor);
    const span = tripSpan(group);
    const views = distinctTitles(
      text,
      group.map((table, i) => tableView(text, stops, table, format, `${anchor}-${i + 1}`, numbers, options)),
    );
    return {
      anchor,
      name,
      notes: dayNotes(text, day),
      tables: views,
      runs: group.reduce((sum, table) => sum + tableRuns(table), 0),
      trips: views.reduce((sum, view) => sum + view.trips, 0),
      first: span ? clockLabel(span[0], format) : '',
      last: span ? clockLabel(span[1], format) : '',
      valid: validLabel(text, stops.source, group, options.today),
    };
  });
}

