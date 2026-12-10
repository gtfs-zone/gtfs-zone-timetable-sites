// A feed page's system map: every route's lines (map.json), drawn and handled
// by the shared lines map, with mode chips, transfer stops and live vehicles.
// Its spot and view narrow the page's route list. A click on vehicles of one
// route opens it with their trips marked; of several, narrows the list to them.

import { boundsOf, FONT, ink, type LngLat, newMap, onTheme, paper, quietBasemap } from './basemap';
import { channel } from './channel';
import { lineColor } from './colors';
import { LABELS_LAYER, lineLabels } from './line-labels';
import { type Items, linesMap, sameItems } from './lines-map';
import { maplibre } from './maplibre';
import { narrowRoutes } from './route-list';
import { markOnOpen, scrollToRunning } from './trip-marks';
import { type Drawer, type Vehicle, vehicleDrawer, vehiclePoller } from './vehicles';

/** A route of map.json. */
export interface SystemRoute {
  slug: string;
  badge: string;
  title: string;
  color: string | null;
  text: string | null;
  mode: string;
  /** Its GTFS route_ids. */
  ids: string[];
}

/** map.json, as build.system_data writes it: shared by the page sets, no text. */
interface SharedData {
  routes: Omit<SystemRoute, 'badge' | 'title'>[];
  /** Lines with the indexes of the routes that run on them. */
  lines: { r: number[]; c: LngLat[] }[];
  /** Transfer stops: [lon, lat, route indexes]. */
  stops: [number, number, number[]][];
  rt?: string;
}

/** The page set's map-text.json, as build.system_text writes it, by map.json's indexes. */
interface SystemText {
  /** [badge, title] per route. */
  routes: [string, string][];
  /** A name per stop. */
  stops: string[];
}

/** map.json with the page set's text. */
interface SystemData {
  routes: SystemRoute[];
  lines: SharedData['lines'];
  /** Transfer stops: [lon, lat, name, route indexes]. */
  stops: [number, number, string, number[]][];
  rt?: string;
}

function withText(data: SharedData, text: SystemText): SystemData {
  return {
    ...data,
    routes: data.routes.map((r, i) => ({ ...r, badge: text.routes[i][0], title: text.routes[i][1] })),
    stops: data.stops.map(([lon, lat, owners], i) => [lon, lat, text.stops[i], owners]),
  };
}

const getJson = <T>(url: string): Promise<T> => fetch(url).then((r) => r.json() as Promise<T>);

function systemGeojson(data: SystemData) {
  const modes = (owners: number[]) =>
    `,${[...new Set(owners.map((i) => data.routes[i].mode))].join(',')},`;
  const features = data.lines.map((line) => ({
    type: 'Feature',
    properties: {
      rs: `,${line.r.join(',')},`,
      ms: modes(line.r),
      color: lineColor(data.routes[line.r[0]].color),
    },
    geometry: { type: 'LineString', coordinates: line.c.length > 1 ? line.c : [line.c[0], line.c[0]] },
  }));
  const stops = data.stops.map(([lon, lat, name, owners]) => ({
    type: 'Feature',
    properties: { name, ms: modes(owners) },
    geometry: { type: 'Point', coordinates: [lon, lat] },
  }));
  return {
    lines: { type: 'FeatureCollection', features },
    stops: { type: 'FeatureCollection', features: stops },
  };
}

function modeFilter(enabled: Set<string>): unknown {
  return ['any', ...[...enabled].map((m) => ['in', `,${m},`, ['get', 'ms']])];
}

/**
 * Opens a route's accordion item through the hash; with running, its
 * timetables scroll to the trips running now.
 */
export function openRoute(slug: string, openFromHash: () => void, running = true): void {
  if (location.hash === `#r-${slug}`) openFromHash();
  else location.hash = `r-${slug}`;
  const body = document.getElementById(`r-${slug}`)?.querySelector('.route-body');
  if (body && running) scrollToRunning(body, false);
}

export async function initSystemMap(el: HTMLElement, openFromHash: () => void): Promise<void> {
  const [L, shared, text] = await Promise.all([
    maplibre(),
    getJson<SharedData>(el.dataset.src!),
    getJson<SystemText>(el.dataset.text!),
  ]);
  const data = withText(shared, text);
  if (!data.lines.length) return;
  const bounds = boundsOf(L, data.lines.flatMap((l) => l.c));
  const map = newMap(L, el.querySelector<HTMLElement>('.system-map')!, bounds, {
    fitBoundsOptions: { padding: 30 },
  });
  map.addControl(new L.NavigationControl({ showCompass: false }), 'top-right');
  const modes = [...new Set(data.routes.map((r) => r.mode))];
  const enabled = new Set(modes);
  const withLines = new Set(data.lines.flatMap((l) => l.r));
  const open = (slug: string) => openRoute(slug, openFromHash);

  const spot = channel<Items>(null, sameItems);
  const view = channel<Items>(null, sameItems);
  narrowRoutes(spot, view, (i) => data.routes[+i].slug);
  const drawLabels = lineLabels(map, data.routes, data.lines);

  const lines = linesMap(L, map, {
    id: 'sys-lines',
    source: 'lines',
    color: ['get', 'color'],
    itemsOf: (p) =>
      String(p.rs)
        .split(',')
        .filter((i) => i && enabled.has(data.routes[+i].mode)),
    match: (ids) => ['any', ...ids.map((i) => ['in', `,${i},`, ['get', 'rs']])],
    names: (ids) => ids.map((i) => data.routes[+i].title),
    open: (i) => {
      open(data.routes[+i].slug);
      return true;
    },
    listed: () =>
      new Set(
        [...withLines].filter((i) => enabled.has(data.routes[i].mode)).map(String)
      ),
    complete: () => true,
    cap: el.querySelector('.map-cap'),
    text: { more: 'root.more', clickOpen: 'map.click_open', clickList: 'map.click_list' },
    spot,
    view,
    labels: LABELS_LAYER,
  });

  let vehicles: Drawer | null = null;
  const filtered = ['sys-transfers', 'sys-transfer-names', LABELS_LAYER];
  const showModes = () => {
    const filter = enabled.size < modes.length ? modeFilter(enabled) : null;
    lines.setFilter(filter);
    for (const id of filtered) if (map.getLayer(id)) map.setFilter(id, filter);
    spot.set(null);
    vehicles?.refresh();
  };

  // Line colors depend on the basemap, so the GeoJSON is rebuilt per style
  const draw = () => {
    const geo = systemGeojson(data);
    quietBasemap(map);
    map.addSource('lines', { type: 'geojson', data: geo.lines });
    map.addSource('transfers', { type: 'geojson', data: geo.stops });
    lines.draw();
    drawLabels();
    map.addLayer({
      id: 'sys-transfers',
      type: 'circle',
      source: 'transfers',
      minzoom: 13,
      paint: { 'circle-radius': 4, 'circle-color': paper(), 'circle-stroke-color': ink(), 'circle-stroke-width': 1.5 },
    });
    map.addLayer({
      id: 'sys-transfer-names',
      type: 'symbol',
      source: 'transfers',
      minzoom: 14,
      layout: {
        'text-field': ['get', 'name'],
        'text-font': FONT,
        'text-size': 11,
        'text-variable-anchor': ['left', 'right'],
        'text-radial-offset': 0.8,
        'text-optional': true,
      },
      paint: { 'text-color': ink(), 'text-halo-color': paper(), 'text-halo-width': 1.5 },
    });
    if (enabled.size < modes.length) showModes();
    vehicles?.draw();
  };
  map.once('load', () => {
    draw();
    if (data.rt) {
      const byId = new Map<string, number>();
      data.routes.forEach((r, i) => r.ids.forEach((id) => byId.set(id, i)));
      const routeOf = (v: Vehicle) => {
        const i = v.routeId == null ? undefined : byId.get(v.routeId);
        return i == null || !enabled.has(data.routes[i].mode) ? null : i;
      };
      const routesOf = (vs: Vehicle[]) => [...new Set(vs.map((v) => routeOf(v)!))].sort((a, b) => a - b);
      vehicles = vehiclePoller(el, data.rt).add(
        vehicleDrawer(map, {
          routeOf: (v) => {
            const i = routeOf(v);
            return i == null ? null : data.routes[i];
          },
          describe: (_, route) => ({ head: route.title }),
          hint: (vs) => (routesOf(vs).length === 1 ? 'map.click_open' : 'map.click_list'),
          pick(vs) {
            const routes = routesOf(vs);
            if (routes.length > 1) {
              spot.set(routes.map(String).sort());
              return;
            }
            // Marked after the hash change scrolls to the route, so the mark's scroll wins
            const slug = data.routes[routes[0]].slug;
            openRoute(slug, openFromHash, false);
            setTimeout(() => markOnOpen(`r-${slug}`, vs.map((v) => v.id)));
          },
          status: el.querySelector<HTMLElement>('.map-live'),
        })
      );
    }
  });
  onTheme(map, draw);

  // Mode chips come with the page, so the map's place is set before it loads.
  // Shown modes filled in the text color, hidden ones outlined, for contrast in both themes
  const chips = el.querySelector('.map-modes');
  const chipClass = (on: boolean) =>
    `btn btn-sm ${on ? 'border-base-content bg-base-content text-base-100' : 'btn-outline'}`;
  for (const button of chips?.children ?? []) {
    const mode = (button as HTMLElement).dataset.mode!;
    button.addEventListener('click', () => {
      if (enabled.has(mode) && enabled.size > 1) enabled.delete(mode);
      else enabled.add(mode);
      for (const b of chips!.children as HTMLCollectionOf<HTMLElement>) {
        const on = enabled.has(b.dataset.mode!);
        b.className = chipClass(on);
        b.setAttribute('aria-pressed', String(on));
      }
      showModes();
    });
  }
}
