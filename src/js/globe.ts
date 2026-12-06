// The root page's globe: every feed's route lines from routes.pmtiles over
// the OpenFreeMap basemap, filtered to the catalog search's results.

import { isDark, type MapLibre, maplibreWithPmtiles } from './maplibre';
import { whenNear } from './text';

const STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
};
const styleUrl = () => (isDark() ? STYLES.dark : STYLES.light);

/** Feed indexes into search.json the layer shows; null shows every feed. */
export type GlobeFilter = number[] | null;
export const GLOBE_FILTER = 'globefilter';

function lineFilter(found: GlobeFilter): unknown {
  return found ? ['in', ['get', 'f'], ['literal', found]] : true;
}

function addRoutes(map: MapLibre, url: string, found: GlobeFilter): void {
  map.setProjection({ type: 'globe' });
  map.addSource('routes', { type: 'vector', url: `pmtiles://${url}` });
  map.addLayer({
    id: 'routes',
    type: 'line',
    source: 'routes',
    'source-layer': 'routes',
    filter: lineFilter(found),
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
  const draw = () => addRoutes(map, url, filter());
  map.once('style.load', draw);
  document.addEventListener('themechange', () => {
    map.once('style.load', draw);
    map.setStyle(styleUrl(), { diff: false });
  });
  document.addEventListener(GLOBE_FILTER, () => {
    if (map.getLayer('routes')) map.setFilter('routes', lineFilter(filter()));
  });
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
