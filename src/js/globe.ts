// The root page's globe: every site's route lines from routes.pmtiles (feature
// property f = the site's slug) over the OpenFreeMap basemap, filtered to the
// catalog search's results. Lines
// from stop positions (feature property s = 0) and of expired routes (e = 1)
// show only when their toggle is on.

import { isDark, type MapLibre, maplibreWithPmtiles } from './maplibre';
import { whenNear } from './text';

const STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
};
const styleUrl = () => (isDark() ? STYLES.dark : STYLES.light);

/** Slugs of the sites the layer shows; null shows every site. */
export type GlobeFilter = string[] | null;
export const GLOBE_FILTER = 'globefilter';

function lineFilter(found: GlobeFilter, noShapes: boolean, expired: boolean): unknown {
  const parts: unknown[] = [];
  if (found) parts.push(['in', ['get', 'f'], ['literal', found]]);
  if (!noShapes) parts.push(['==', ['get', 's'], 1]);
  if (!expired) parts.push(['!=', ['get', 'e'], 1]);
  return ['all', ...parts];
}

function addRoutes(map: MapLibre, url: string, filter: unknown): void {
  map.setProjection({ type: 'globe' });
  map.addSource('routes', { type: 'vector', url: `pmtiles://${url}` });
  map.addLayer({
    id: 'routes',
    type: 'line',
    source: 'routes',
    'source-layer': 'routes',
    filter,
    layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-color': ['get', 'c'],
      'line-width': ['interpolate', ['linear'], ['zoom'], 0, 0.7, 6, 1.2, 10, 2, 14, 3],
    },
  });
}

async function initGlobe(el: HTMLElement, filter: () => GlobeFilter): Promise<void> {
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
    lineFilter(filter(), noShapes?.checked ?? false, expired?.checked ?? false);
  const refilter = () => {
    if (map.getLayer('routes')) map.setFilter('routes', current());
  };
  const draw = () => addRoutes(map, url, current());
  map.once('style.load', draw);
  document.addEventListener('themechange', () => {
    map.once('style.load', draw);
    map.setStyle(styleUrl(), { diff: false });
  });
  document.addEventListener(GLOBE_FILTER, refilter);
  noShapes?.addEventListener('change', refilter);
  expired?.addEventListener('change', refilter);
}

export function initGlobes(): void {
  // The search's latest results, kept until the map loads
  let found: GlobeFilter = null;
  document.addEventListener(GLOBE_FILTER, (e) => {
    found = (e as CustomEvent<GlobeFilter>).detail;
  });
  for (const el of document.querySelectorAll<HTMLElement>('.globe')) {
    whenNear(el, () => void initGlobe(el, () => found));
  }
}
