// Live times in a route's timetables: each running trip's next stop, from the
// trip updates feed when the trip has an update, else from the schedule.

import { fetchFeed, num, pollWhileShown, type Realtime, rt } from './realtime';
import { t } from './text';

/** A route's live.json, as build.py writes it. */
export interface LiveConfig {
  url: string | null;
  tz: string;
  fmt: string;
  /** Per table in page order: its column trips, row stops, minute steps per column and row shifts. */
  tables: {
    trips: (string | null)[];
    stops: string[];
    sched: (number | null)[][];
    shifts?: number[];
  }[];
  /** Platform stop id to the station the rows use. */
  parents: Record<string, string>;
  /** build.service_rule per service. */
  services: ServiceRule[];
  /** Per table and column, its trip's services. */
  svc: number[][][];
}
type ServiceRule = [number, number, string, number[], number[]];

const dayClocks = new Map<string, Intl.DateTimeFormat>();
// Seconds after local midnight in tz for an epoch in seconds
function secondsOfDay(epoch: number, tz: string): number {
  let f = dayClocks.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone: tz || undefined,
      hourCycle: 'h23',
      hour: 'numeric',
      minute: 'numeric',
      second: 'numeric',
    });
    dayClocks.set(tz, f);
  }
  const parts = Object.fromEntries(f.formatToParts(new Date(epoch * 1000)).map((p) => [p.type, p.value]));
  return +parts.hour * 3600 + +parts.minute * 60 + +parts.second;
}
// sec moved by whole days to within half a day of ref, for times past midnight
function nearDay(sec: number, ref: number): number {
  return sec + Math.round((ref - sec) / 86400) * 86400;
}
// A clock time as the tables show it in prose, like pages.clock_label
function clockText(sec: number, fmt: string): string {
  const minutes = Math.floor((((sec % 86400) + 86400) % 86400) / 60);
  const [h, m] = [Math.floor(minutes / 60), String(minutes % 60).padStart(2, '0')];
  if (fmt === '24h') return `${String(h).padStart(2, '0')}:${m}`;
  return `${((h + 11) % 12) + 1}:${m} ${h >= 12 ? 'PM' : 'AM'}`;
}

// Seconds from pages.minute_steps: the first minute, then minutes since the previous
function fromSteps(steps: (number | null)[]): (number | null)[] {
  let minute: number | null = null;
  return steps.map((step) => {
    if (step == null) return null;
    minute = minute == null ? step : minute + step;
    return minute * 60;
  });
}

// The route body's live.json, fetched once and shared by its map and tables;
// null without one. A failed fetch is retried on the next call
const liveConfigs = new WeakMap<Element, Promise<LiveConfig>>();
export function liveConfig(body: Element): Promise<LiveConfig | null> {
  const el = body.querySelector<HTMLElement>('.rt-data');
  if (!el) return Promise.resolve(null);
  let config = liveConfigs.get(body);
  if (!config) {
    config = fetch(el.dataset.src!).then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json() as Promise<LiveConfig>;
    });
    config.catch(() => liveConfigs.delete(body));
    liveConfigs.set(body, config);
  }
  return config;
}

// Days since 1970-01-01 of the local date at epoch in tz
const dayDates = new Map<string, Intl.DateTimeFormat>();
function dayOf(epoch: number, tz: string): number {
  let f = dayDates.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone: tz || undefined,
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
    });
    dayDates.set(tz, f);
  }
  const parts = Object.fromEntries(f.formatToParts(new Date(epoch * 1000)).map((p) => [p.type, p.value]));
  return Date.UTC(+parts.year, +parts.month - 1, +parts.day) / 86400000;
}

// A test of whether a service runs on a day, from build.service_rule:
// [first, last, weekdays, added gaps, removed gaps]
function serviceDays([first, last, weekdays, added, removed]: ServiceRule): (day: number) => boolean {
  const days = (gaps: number[]) => {
    let day = 0;
    return new Set(gaps.map((gap) => (day += gap)));
  };
  const add = days(added);
  const drop = days(removed);
  // Day 0 was a Thursday, weekday 3 counting from Monday
  return (day) =>
    add.has(day) || (!drop.has(day) && first <= day && day <= last && weekdays[(day + 3) % 7] === '1');
}

// The row of a column's next stop by the schedule, or -1 when the trip is
// not running: it runs on a service day that started `back` days ago, has
// left its first stop and not reached its last
function scheduledNext(
  sched: (number | null)[],
  runs: (day: number) => boolean,
  today: number,
  now: number
): number {
  const timed = sched.flatMap((time, row) => (time == null ? [] : [{ time, row }]));
  if (!timed.length) return -1;
  const lastTime = timed[timed.length - 1].time;
  for (let back = 0; back <= Math.floor(lastTime / 86400); back++) {
    const at = now + back * 86400;
    if (!runs(today - back) || at < timed[0].time || at >= lastTime) continue;
    return timed.find((p) => p.time > at)!.row;
  }
  return -1;
}

// Whether el is inside a folded day section
export function folded(el: Element): boolean {
  return el.closest('details.day:not([open])') != null;
}

// Opens the folded day section holding el, if any
export function unfold(el: Element): void {
  const day = el.closest<HTMLDetailsElement>('details.day');
  if (day && !day.open) day.open = true;
}

// Scrolls a table's box sideways at once so cell sits just right of the
// sticky stop column; at once, so a smooth page scroll started with it does
// not cancel it
export function scrollAcross(cell: HTMLTableCellElement): void {
  const box = cell.closest('.overflow-x-auto');
  if (!box) return;
  const stops = cell.parentElement?.firstElementChild?.getBoundingClientRect().width ?? 0;
  box.scrollLeft += cell.getBoundingClientRect().left - box.getBoundingClientRect().left - stops;
}

// The leftmost cell of a table marked as a running trip's next stop
export function leftmostNext(table: HTMLTableElement): HTMLTableCellElement | undefined {
  return [...table.querySelectorAll<HTMLTableCellElement>('td.next')].sort((a, b) => a.cellIndex - b.cellIndex)[0];
}

// The element the location hash names, if inside body
function hashTarget(body: Element): Element | null {
  const id = decodeURIComponent(location.hash.slice(1));
  const el = id ? document.getElementById(id) : null;
  return el && body.contains(el) ? el : null;
}

/** Opens the day section a hash link points into (the section or one of its tables) and scrolls to it. */
export function openHashDay(): void {
  const el = hashTarget(document.body);
  const day = el && (el.closest('details.day') ?? el.querySelector(':scope > details.day'));
  if (!(day instanceof HTMLDetailsElement) || day.open) return;
  day.open = true;
  el!.scrollIntoView({ block: 'start' });
}

interface Place {
  table: HTMLTableElement;
  col: number;
  stops: string[];
  sched: (number | null)[];
  shifts?: number[];
  runs: (day: number) => boolean;
}

type Updates = Map<string, Realtime> & { enums?: Realtime };

/**
 * Marks the next stop of each running trip in the route body's tables.
 * Predicted times go under the scheduled ones and canceled trips are struck.
 * The route's live.json is fetched once the body is first on screen.
 */
export function initLiveTimes(body: Element): void {
  let config: LiveConfig | null = null;
  const byTrip = new Map<string, Place[]>();
  // Columns with a trip, and those without one's service (frequencies), by table
  const byTable = new Map<HTMLTableElement, Place[]>();
  const unknown = new Set<HTMLTableElement>();
  async function load() {
    config = await liveConfig(body);
    if (!config) return;
    const services = config.services.map(serviceDays);
    // Tables in page order, as build.py lists them
    const tables = body.querySelectorAll<HTMLTableElement>('table.timetable');
    config.tables.forEach((data, i) => {
      const table = tables[i];
      if (!table?.tBodies[0]) return;
      data.trips.forEach((trip, col) => {
        if (!trip) return;
        const own = config!.svc[i][col].map((s) => services[s]);
        if (!own.length) unknown.add(table);
        const place: Place = {
          table,
          col,
          stops: data.stops,
          sched: fromSteps(data.sched[col]),
          shifts: data.shifts,
          runs: (day) => own.some((runs) => runs(day)),
        };
        if (!byTrip.has(trip)) byTrip.set(trip, []);
        byTrip.get(trip)!.push(place);
        if (!byTable.has(table)) byTable.set(table, []);
        byTable.get(table)!.push(place);
      });
      if (data.trips.some((trip) => !trip)) unknown.add(table);
    });
    foldDays();
  }

  // Whether a table has a trip on the service day `back` days before today
  // still to run or running at seconds after midnight
  const runsNow = (table: HTMLTableElement, today: number, seconds: number) =>
    (byTable.get(table) ?? []).some(({ sched, runs }) => {
      const last = Math.max(...sched.map((time) => time ?? -1));
      return (runs(today) && last >= 0) || (runs(today - 1) && last > seconds + 86400);
    });

  // Folds the day sections that do not run today in the feed's zone, unless
  // a hash points into them; with none running today, the ones running on
  // the next date within a week stay open, else the first. Sections with a
  // table of unknown days (frequencies) stay open
  function foldDays() {
    const days = [...body.querySelectorAll<HTMLDetailsElement>('details.day')];
    if (!config || !days.length) return;
    const now = Date.now() / 1000;
    const today = dayOf(now, config.tz);
    const seconds = secondsOfDay(now, config.tz);
    const tablesOf = (day: Element) => [...day.querySelectorAll<HTMLTableElement>('table.timetable')];
    const known = (day: Element) => !tablesOf(day).some((table) => unknown.has(table));
    const runsOn = (day: Element, date: number) =>
      tablesOf(day).some((table) => byTable.get(table)?.some((p) => p.runs(date)));
    let open = days.filter((day) => !known(day) || tablesOf(day).some((table) => runsNow(table, today, seconds)));
    for (let ahead = 1; ahead <= 7 && !open.length; ahead++) {
      open = days.filter((day) => runsOn(day, today + ahead));
    }
    if (!open.length) open = [days[0]];
    const target = hashTarget(body);
    for (const day of days) {
      day.open = open.includes(day) || (target != null && (day.contains(target) || target.contains(day)));
      // A section opened by the reader scrolls its tables to their trips
      day.addEventListener('toggle', () => day.open && scrollTables(day));
    }
    // The browser scrolled to the hash before sections above it folded
    target?.scrollIntoView({ block: 'start' });
  }

  // Scrolls each open table in el sideways to its leftmost trip running now,
  // else its first trip still to run today
  function scrollTables(el: Element) {
    if (!config) return;
    const now = Date.now() / 1000;
    const today = dayOf(now, config.tz);
    const seconds = secondsOfDay(now, config.tz);
    for (const table of el.querySelectorAll<HTMLTableElement>('table.timetable')) {
      if (folded(table)) continue;
      const next = leftmostNext(table);
      if (next) {
        scrollAcross(next);
        continue;
      }
      const ahead = (byTable.get(table) ?? [])
        .filter(({ sched, runs }) => {
          const first = sched.find((time) => time != null);
          return runs(today) && first != null && first > seconds;
        })
        .sort((a, b) => a.col - b.col)[0];
      const row = ahead?.sched.findIndex((time) => time != null) ?? -1;
      const cell = ahead && row >= 0 ? cellAt(table, row, ahead.col) : undefined;
      if (cell) scrollAcross(cell);
    }
  }
  let scrolled = false;
  const cellAt = (table: HTMLTableElement, row: number, col: number): HTMLTableCellElement | undefined =>
    table.tBodies[0].rows[row]?.cells[col + 1];
  // The legend entry for the highlight, under its table
  const keyOf = (table: Element) =>
    table.closest('[data-table]')?.querySelector<HTMLElement>('.next-key');
  const marked = new Set<HTMLElement>();
  const clear = () => {
    for (const el of marked) {
      el.classList.remove('next', 'canceled');
      el.removeAttribute('title');
      el.querySelector('.rt')?.remove();
    }
    marked.clear();
  };
  const mark = (el: HTMLElement, cls: string) => {
    el.classList.add(cls);
    marked.add(el);
  };

  // Trip updates by trip id; empty without a feed, or when it fails
  async function updates(): Promise<Updates> {
    if (!config?.url) return new Map();
    try {
      const { TripDescriptor, TripUpdate } = await rt();
      const feed = await fetchFeed(config.url);
      const out: Updates = new Map();
      for (const entity of feed.entity ?? []) {
        const tu = entity.tripUpdate;
        if (byTrip.has(tu?.trip?.tripId)) out.set(tu.trip.tripId, tu);
      }
      out.enums = { TripDescriptor, TripUpdate };
      return out;
    } catch (err) {
      console.warn('realtime', err);
      return new Map();
    }
  }

  // The next stop's row from a trip update, or -1 when the trip has not
  // started or has ended; predicted times go under their cells
  function fromUpdate(
    tu: Realtime,
    { TripUpdate }: Realtime,
    { table, col, stops, sched, shifts }: Place,
    now: number
  ): number {
    const { SKIPPED, NO_DATA } = TripUpdate.StopTimeUpdate.ScheduleRelationship;
    const parents = config!.parents;
    // By the stop ids the rows use: platforms under their station
    const byStop = new Map<string, Realtime>(
      (tu.stopTimeUpdate ?? [])
        .filter((u: Realtime) => u.stopId)
        .map((u: Realtime) => [parents[u.stopId] ?? u.stopId, u])
    );
    // The last known delay carries forward to later stops
    let delay: number | null = null;
    const shown: { row: number; time: number; skipped: boolean; delay: number | null }[] = [];
    sched.forEach((time, row) => {
      if (time == null) return;
      const u = byStop.get(stops[row]);
      let skipped = false;
      if (u) {
        if (u.scheduleRelationship === SKIPPED) skipped = true;
        else if (u.scheduleRelationship === NO_DATA) delay = null;
        else {
          const event = u.departure ?? u.arrival;
          if (event && Object.hasOwn(event, 'delay')) delay = event.delay;
          else if (event && Object.hasOwn(event, 'time')) {
            delay = nearDay(secondsOfDay(num(event.time)!, config!.tz), time) - time;
          }
        }
      }
      shown.push({ row, time, skipped, delay });
    });
    const ref = (time: number) => nearDay(now, time);
    const known = shown.find((p) => p.delay != null);
    // Left its first stop: a predicted time has passed, or feeds that drop
    // passed stops put the first stop, at the first known delay, in the past
    const started =
      shown.some((p) => p.delay != null && p.time + p.delay <= ref(p.time)) ||
      (known != null && shown[0].time + known.delay! <= ref(shown[0].time));
    const upcoming = shown.filter(
      (p) => p.skipped || (p.delay != null && p.time + p.delay >= ref(p.time) - 60)
    );
    for (const p of upcoming) {
      const el = cellAt(table, p.row, col);
      if (!el) continue;
      const tag = document.createElement('small');
      tag.className = 'rt';
      if (p.skipped) {
        tag.textContent = t('rt.skipped');
        tag.dataset.state = 'late';
      } else {
        const late = Math.round(p.delay! / 60);
        const clock = clockText(p.time + p.delay! + (shifts?.[p.row] ?? 0) * 60, config!.fmt);
        tag.textContent = late === 0 ? t('rt.on_time') : `${clock} (${late > 0 ? '+' : ''}${late})`;
        tag.dataset.state = late > 1 ? 'late' : 'ontime';
      }
      el.append(tag);
      marked.add(el);
    }
    if (!started) return -1;
    return upcoming.find((p) => !p.skipped && p.time + p.delay! >= ref(p.time))?.row ?? -1;
  }

  pollWhileShown(body, async () => {
    if (!config) await load();
    if (!config || !byTrip.size) return;
    const live = await updates();
    const now = Date.now() / 1000;
    const today = dayOf(now, config.tz);
    const seconds = secondsOfDay(now, config.tz);
    clear();
    for (const [trip, places] of byTrip) {
      const tu = live.get(trip);
      for (const place of places) {
        const { table, col, sched, runs } = place;
        let row: number;
        if (!tu) row = scheduledNext(sched, runs, today, seconds);
        else if (tu.trip.scheduleRelationship === live.enums.TripDescriptor.ScheduleRelationship.CANCELED) {
          for (const el of sched.map((_, r) => cellAt(table, r, col))) {
            if (!el) continue;
            mark(el, 'canceled');
            el.title = t('rt.canceled');
          }
          continue;
        } else row = fromUpdate(tu, live.enums, place, seconds);
        const el = row >= 0 ? cellAt(table, row, col) : undefined;
        if (el) mark(el, 'next');
      }
    }
    for (const table of body.querySelectorAll('table.timetable')) {
      const key = keyOf(table);
      if (!key) continue;
      key.hidden = !table.querySelector('td.next');
      // The list shows while any of its entries does
      const list = key.parentElement;
      if (list) list.hidden = ![...list.children].some((li) => !(li as HTMLElement).hidden);
    }
    // The first pass scrolls the tables to their trips
    if (!scrolled) {
      scrolled = true;
      scrollTables(body);
    }
    // Each pass is announced, for marks that scroll to running trips
    (body as HTMLElement).dataset.live = '1';
    body.dispatchEvent(new Event('live-times'));
  });
}
