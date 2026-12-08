// The root page's globe: every site's route lines from routes.pmtiles (feature
// property f = the site's slug) over the OpenFreeMap basemap, filtered to the
// catalog search's results. Lines from stop positions (feature property s =
// 0) and of expired routes (e = 1) show only when their toggle is on. The
// pointer and view set the spot and view filters (globe-pointer.ts); the
// counts under the map follow the search.

import { ROUTE_HIT_WIDTH } from 'gtfs-zone-web-common/map/layer-specs';
import { loadCatalog, STOP_LINES } from './catalog';
import { type Matches, matches } from './feed-filters';
import { trackPointer } from './globe-pointer';
import { isDark, type MapLibre, maplibreWithPmtiles } from './maplibre';
import { t, whenNear } from './text';

const STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
};
const styleUrl = () => (isDark() ? STYLES.dark : STYLES.light);
const HIT_LAYER = 'routes-hit';

function lineFilter(found: Matches, noShapes: boolean, expired: boolean): unknown {
  const parts: unknown[] = [];
  if (found) {
    const slugs = found.found.map((i) => found.catalog.feeds[i].feedId).filter(Boolean);
    parts.push(['in', ['get', 'f'], ['literal', slugs]]);
  }
  if (!noShapes) parts.push(['==', ['get', 's'], 1]);
  if (!expired) parts.push(['!=', ['get', 'e'], 1]);
  return ['all', ...parts];
}

function addRoutes(map: MapLibre, url: string, filter: unknown): void {
  map.setProjection({ type: 'globe' });
  map.addSource('routes', { type: 'vector', url: `pmtiles://${url}` });
  const layer = { source: 'routes', 'source-layer': 'routes', filter, type: 'line' };
  map.addLayer({
    ...layer,
    id: 'routes',
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-color': ['get', 'c'],
      'line-width': ['interpolate', ['linear'], ['zoom'], 0, 0.7, 6, 1.2, 10, 2, 14, 3],
    },
  });
  map.addLayer({
    ...layer,
    id: HIT_LAYER,
    paint: { 'line-color': 'transparent', 'line-width': ROUTE_HIT_WIDTH, 'line-opacity': 0 },
  });
}

/** Per count key under the map, its count over the found feeds. */
function counts({ catalog, found }: NonNullable<Matches>): Record<string, number> {
  const n = { 'root.no_line': 0, 'root.stop_lines_only': 0, 'root.no_place': 0 };
  for (const i of found) {
    const lines = catalog.lines[i];
    if (!lines) n['root.no_line']++;
    else if (lines === STOP_LINES) n['root.stop_lines_only']++;
    if (!catalog.feeds[i].countryCode) n['root.no_place']++;
  }
  return n;
}

// The counts under a globe, set to the found feeds' or back to the build's
function initCounts(el: HTMLElement): (found: Matches) => void {
  const items = [...el.querySelectorAll<HTMLElement>('[data-count]')];
  const built = items.map((li) => [li.textContent, li.hidden] as const);
  return (found) => {
    const n = found && counts(found);
    items.forEach((li, i) => {
      if (n) {
        const count = n[li.dataset.count!] ?? 0;
        li.textContent = t(li.dataset.count!, { n: count });
        li.hidden = !count;
      } else {
        [li.textContent, li.hidden] = built[i];
      }
    });
  };
}

async function initGlobe(el: HTMLElement): Promise<void> {
  const L = await maplibreWithPmtiles();
  const url = new URL(el.dataset.src!, location.href).href;
  const map = new L.Map({
    container: el.querySelector('.area-map'),
    style: styleUrl(),
    center: [0, 25],
    zoom: 1.3,
    cooperativeGestures: true,
    attributionControl: { compact: true },
  });
  map.addControl(new L.NavigationControl({ visualizePitch: true }), 'top-right');
  const toggle = (name: string) => el.querySelector<HTMLInputElement>(`input[name=${name}]`);
  const noShapes = toggle('no-shapes');
  const expired = toggle('expired');
  const current = () =>
    lineFilter(matches.get(), noShapes?.checked ?? false, expired?.checked ?? false);
  const refilter = () => {
    for (const id of ['routes', HIT_LAYER]) {
      if (map.getLayer(id)) map.setFilter(id, current());
    }
  };
  const draw = () => addRoutes(map, url, current());
  map.once('style.load', draw);
  document.addEventListener('themechange', () => {
    map.once('style.load', draw);
    map.setStyle(styleUrl(), { diff: false });
  });
  matches.on(refilter);
  noShapes?.addEventListener('change', refilter);
  expired?.addEventListener('change', refilter);

  trackPointer(map, {
    layer: HIT_LAYER,
    cap: el.querySelector('.map-cap'),
    catalog: () => loadCatalog(el.dataset.search!),
    root: el.dataset.root ?? '',
  });
}

export function initGlobes(): void {
  for (const el of document.querySelectorAll<HTMLElement>('.globe')) {
    matches.on(initCounts(el));
    whenNear(el, () => void initGlobe(el));
  }
}
