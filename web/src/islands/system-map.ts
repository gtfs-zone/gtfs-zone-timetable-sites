// A feed page's system map: every route's lines (map.json), drawn and handled
// by the shared lines map, with mode chips, transfer stops and live vehicles.
// Its spot and view narrow the page's route list. A click on a line or on
// vehicles of one route opens it; on several, narrows the list to them.
// SystemMap.astro renders its markup and config (SystemMapConfig).

import type { MapData } from '../../../schema/site-data';
import { boundsOf, FONT, ink, newMap, onTheme, paper, quietBasemap } from './basemap';
import { channel } from './channel';
import { lineColor } from './colors';
import { LABELS_LAYER, lineLabels } from './line-labels';
import { type Items, linesMap, sameItems } from './lines-map';
import { maplibre } from './maplibre';
import { narrowRoutes } from './route-list';
import { modeFilter, type SystemMapConfig, systemData, systemGeojson } from './system-data';
import { whenNear } from './text';
import { type Drawer, type Vehicle, vehicleDrawer, vehiclePoller } from './vehicles';

/** Fired on document when the map opens a route; vehicles are the clicked ones, if any. */
export const ROUTE_OPEN = 'route-open';
export type RouteOpenDetail = { key: string; vehicles?: string[] };

/** Opens a route: its anchor as the hash, and a ROUTE_OPEN event for the list to act on. */
export function openRoute(key: string, vehicles?: string[]): void {
  if (location.hash !== `#r-${key}`) location.hash = `r-${key}`;
  const detail: RouteOpenDetail = { key, ...(vehicles && { vehicles }) };
  document.dispatchEvent(new CustomEvent(ROUTE_OPEN, { detail }));
}

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return (await res.json()) as T;
}

export async function initSystemMap(el: HTMLElement): Promise<void> {
  const config = JSON.parse(el.dataset.config!) as SystemMapConfig;
  const [L, map] = await Promise.all([maplibre(), getJson<MapData>(config.src)]);
  const data = systemData(map, config.routes, config.lang);
  if (!data.lines.length) return;
  const bounds = boundsOf(L, data.lines.flatMap((l) => l.c));
  const m = newMap(L, el.querySelector<HTMLElement>('.system-map')!, bounds, {
    fitBoundsOptions: { padding: 30 },
  });
  m.addControl(new L.NavigationControl({ showCompass: false }), 'top-right');
  const modes = [...new Set(data.routes.map((r) => r.mode))];
  const enabled = new Set(modes);
  const withLines = new Set(data.lines.flatMap((l) => l.r));

  const spot = channel<Items>(null, sameItems);
  const view = channel<Items>(null, sameItems);
  narrowRoutes(spot, view, (i) => data.routes[+i].key);
  const drawLabels = lineLabels(m, data.routes, data.lines);

  const lines = linesMap(m, {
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
      openRoute(data.routes[+i].key);
      return true;
    },
    listed: () => new Set([...withLines].filter((i) => enabled.has(data.routes[i].mode)).map(String)),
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
    for (const id of filtered) if (m.getLayer(id)) m.setFilter(id, filter);
    spot.set(null);
    vehicles?.refresh();
  };

  // Line colors depend on the basemap, so the GeoJSON is rebuilt per style
  const draw = () => {
    const geo = systemGeojson(data, lineColor);
    quietBasemap(m);
    m.addSource('lines', { type: 'geojson', data: geo.lines });
    m.addSource('transfers', { type: 'geojson', data: geo.stops });
    lines.draw();
    drawLabels();
    m.addLayer({
      id: 'sys-transfers',
      type: 'circle',
      source: 'transfers',
      minzoom: 13,
      paint: { 'circle-radius': 4, 'circle-color': paper(), 'circle-stroke-color': ink(), 'circle-stroke-width': 1.5 },
    });
    m.addLayer({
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
  m.once('load', () => {
    draw();
    if (config.vehicles) {
      const byId = new Map<string, number>();
      data.routes.forEach((r, i) => r.ids.forEach((id) => byId.set(id, i)));
      const routeOf = (v: Vehicle) => {
        const i = v.routeId == null ? undefined : byId.get(v.routeId);
        return i == null || !enabled.has(data.routes[i].mode) ? null : i;
      };
      const routesOf = (vs: Vehicle[]) => [...new Set(vs.map((v) => routeOf(v)!))].sort((a, b) => a - b);
      vehicles = vehiclePoller(el, config.vehicles).add(
        vehicleDrawer(m, {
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
            openRoute(
              data.routes[routes[0]].key,
              vs.map((v) => v.id)
            );
          },
          status: el.querySelector<HTMLElement>('.map-live'),
        })
      );
    }
  });
  onTheme(m, draw);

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

/** Starts each system map on the page once it comes near the viewport. */
export function initSystemMaps(): void {
  for (const el of document.querySelectorAll<HTMLElement>('.system[data-config]')) {
    whenNear(el, () => void initSystemMap(el).catch((err: unknown) => console.warn('system map', err)));
  }
}
