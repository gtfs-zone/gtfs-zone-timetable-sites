// A feed page's timetable island: opening a route section (its timetable
// button, a `#r-<key>` hash, or a `route-open` event from the system map)
// fetches its route file once and builds, for the window from today in the
// browser, its day sections and tables, fare charts, booking rules, route
// map and live times. TimetableIsland.astro renders its config and strings.
import { todayIn } from 'gtfs-zone-web-common/gtfs/day-types';
import { isoDate, runsOn, type ServiceDates } from 'gtfs-zone-web-common/gtfs/service-rule';

import type { RouteData } from '../../../schema/site-data';
import { fareBadges, fareCharts, zoneFares } from '../fares/chart';
import type { PlainText } from '../i18n';
import { longDate } from '../i18n/format';
import { bookingViews } from '../views/booking';
import { routeTimetable, type RouteTimetable, type TimetableConfig } from '../views/route-timetable';
import { stopNumbers } from '../views/timetable';
import { dotText } from './colors';
import { initLiveTimes, type LiveTable, openHashDay, setLiveConfig } from './live-times';
import { initRouteMap } from './route-map';
import { routeMapData } from './route-map-data';
import { ROUTE_OPEN, type RouteOpenDetail } from './route-open';
import { t, whenNear } from './text';
import { timetableHtml } from './timetable-html';
import { cardMarks } from './trip-marks';

const DATA_SCHEMA = 1;

function readConfig(): TimetableConfig | null {
  const el = document.getElementById('timetable-config');
  return el ? (JSON.parse(el.textContent ?? 'null') as TimetableConfig) : null;
}

/** Per platform stop, the station the rows use. */
function stopParents(data: RouteData): Record<string, string> {
  const out: Record<string, string> = {};
  data.stops.id.forEach((id, i) => {
    let at = i;
    for (let parent = data.stops.parent?.[at]; parent !== null && parent !== undefined; parent = data.stops.parent?.[at]) at = parent;
    if (at !== i) out[id] = data.stops.id[at];
  });
  return out;
}

/** For each column trip, whether it or a trip with the same times runs on a day: the dates its day type's representative stands for. */
function columnRuns(built: RouteTimetable): (tripId: string) => ((day: number) => boolean) | null {
  const { data, source } = built;
  const trips = data.trips;
  const keyOf = (i: number) =>
    JSON.stringify([
      trips.pattern[i],
      trips.profile[i],
      trips.start[i],
      trips.direction[i],
      trips.headsign?.[i] ?? '',
      trips.shortName?.[i] ?? '',
      data.frequencies?.[String(i)] ?? null,
    ]);
  const byKey = new Map<string, Set<ServiceDates>>();
  const keys = new Map<string, string>();
  trips.id.forEach((id, i) => {
    const key = keyOf(i);
    keys.set(id, key);
    byKey.set(key, (byKey.get(key) ?? new Set()).add(source.services[trips.service[i]]));
  });
  return (tripId) => {
    const services = byKey.get(keys.get(tripId) ?? '');
    return services ? (day) => [...services].some((service) => runsOn(service, day)) : null;
  };
}

/** Builds one route's island into its mount from the fetched route file. */
function build(mount: HTMLElement, data: RouteData, config: TimetableConfig, text: PlainText): void {
  const timezone = mount.dataset.tz || 'UTC';
  const colors: [string, string] = [mount.dataset.color ?? '1F2937', mount.dataset.text ?? 'FFFFFF'];
  const zones = config.fares ? zoneFares(data, config.fares === 'v2', mount.dataset.network ?? '') : null;
  const built = routeTimetable(text, data, timezone, todayIn(timezone, new Date()), {
    lang: config.lang,
    defaultLang: config.defaultLang,
    readings: config.readings,
    format: config.timeFormat,
    days: config.horizonDays,
    feedFirst: config.feedFirst,
    marked: new Set(config.marked),
    fareZones: zones ? fareBadges(text, zones) : undefined,
  });
  if (!built) return;
  const { window, days } = built;
  const live = Boolean(config.tripUpdates) || !window.state;
  const stopName = (id: string) => built.source.place(id)?.name ?? id;
  const map = config.map ? routeMapData(built.data, built.tables, stopNumbers(built.tables), colors, config.vehicles) : null;
  mount.innerHTML = timetableHtml(text, {
    key: mount.dataset.timetableMount!,
    title: mount.dataset.title ?? '',
    badge: mount.dataset.badge ?? '',
    colors: [...colors, dotText(`#${colors[0]}`).slice(1)],
    state:
      window.state && window.stateDate !== null
        ? { kind: window.state, date: longDate(isoDate(window.stateDate), config.locale) }
        : null,
    charts: zones ? fareCharts(text, zones, stopName) : [],
    chartsBy: zones ? t(zones.byStop ? 'fare.by_stop' : 'fare.by_zone') : '',
    faresPage: config.faresPage,
    bookings: bookingViews(text, built.data.flex?.bookingRules, built.bookings, config.timeFormat),
    map: Boolean(map?.lines.length),
    days,
    live,
  });
  if (live) {
    const runs = columnRuns(built);
    const tables: LiveTable[] = days.flatMap((day) =>
      day.tables.map((table) => ({
        trips: table.tripIds,
        stops: table.stopIds,
        sched: table.sched,
        shifts: table.shifts,
        runs: table.tripIds.map((id) => (id ? runs(id) : null)),
      })),
    );
    setLiveConfig(mount, { url: config.tripUpdates, tz: timezone, fmt: config.timeFormat, tables, parents: stopParents(data) });
    initLiveTimes(mount);
  }
  const holder = mount.querySelector('.route-maps');
  if (map && holder) whenNear(holder, () => void initRouteMap(mount, map));
}

export function initTimetables(): void {
  const config = readConfig();
  if (!config) return;
  const text: PlainText = { locale: config.locale, t: t as PlainText['t'] };
  const mounts = new Map(
    [...document.querySelectorAll<HTMLElement>('[data-timetable-mount]')].map((el) => [el.dataset.timetableMount!, el]),
  );
  const loads = new Map<string, Promise<void>>();

  const load = (key: string, mount: HTMLElement): Promise<void> => {
    let loading = loads.get(key);
    if (!loading) {
      mount.setAttribute('aria-busy', 'true');
      loading = fetch(mount.dataset.src!)
        .then((res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.json() as Promise<RouteData>;
        })
        .then((data) => {
          if (data.schema !== DATA_SCHEMA || data.kind !== 'route') throw new Error(`unexpected route file ${data.schema} ${data.kind}`);
          build(mount, data, config, text);
        })
        .catch((err: unknown) => {
          console.warn('timetable', err);
          loads.delete(key);
          const p = document.createElement('p');
          p.className = 'text-error';
          p.textContent = t('index.load_error');
          mount.replaceChildren(p);
        })
        .finally(() => mount.removeAttribute('aria-busy'));
      loads.set(key, loading);
    }
    return loading;
  };

  const buttons = (key: string) => document.querySelectorAll<HTMLElement>(`[data-timetable="${CSS.escape(key)}"]`);
  const show = (key: string, mount: HTMLElement, open: boolean) => {
    mount.hidden = !open;
    for (const button of buttons(key)) button.setAttribute('aria-expanded', String(open));
  };

  /** Opens a route's island; `target` is an element id inside it to scroll to once built. */
  const open = async (key: string, target: string | null, vehicles?: string[]): Promise<void> => {
    const mount = mounts.get(key);
    if (!mount) return;
    show(key, mount, true);
    await load(key, mount);
    if (target) {
      const el = document.getElementById(target);
      if (el && mount.contains(el)) {
        openHashDay();
        el.scrollIntoView({ block: 'start' });
      }
    }
    if (vehicles?.length) cardMarks(mount).vehicles(vehicles);
  };

  // `#r-<key>`, or an anchor inside a route's island (`#r-<key>-<day>`).
  const fromHash = () => {
    const id = decodeURIComponent(location.hash.slice(1));
    if (!id.startsWith('r-')) return;
    const exact = id.slice(2);
    if (mounts.has(exact)) {
      void open(exact, null);
      return;
    }
    const key = [...mounts.keys()].filter((k) => exact.startsWith(`${k}-`)).sort((a, b) => b.length - a.length)[0];
    if (key) void open(key, id);
  };

  for (const [key, mount] of mounts) {
    for (const button of buttons(key)) {
      button.setAttribute('aria-expanded', 'false');
      button.addEventListener('click', (event) => {
        // A second click closes it; the first sets the hash, which opens it.
        if (!mount.hidden) {
          event.preventDefault();
          show(key, mount, false);
        } else if (location.hash === `#r-${key}`) {
          event.preventDefault();
          void open(key, null);
        }
      });
    }
  }
  document.addEventListener(ROUTE_OPEN, (event) => {
    const { key, vehicles } = (event as CustomEvent<RouteOpenDetail>).detail;
    void open(key, null, vehicles);
  });
  addEventListener('hashchange', fromHash);
  fromHash();
}
