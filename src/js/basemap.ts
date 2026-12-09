// The OpenFreeMap basemap in the page theme, and new maps on it.

import { isDark, type MapLibre } from './maplibre';

const STYLES = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
};
export const styleUrl = (): string => (isDark() ? STYLES.dark : STYLES.light);
export const paper = (): string => (isDark() ? '#1d232a' : '#ffffff');
export const ink = (): string => (isDark() ? '#e5e7eb' : '#1f2937');
export const FONT = ['Noto Sans Bold'];

export type LngLat = [number, number];

// Maps with their draw functions, redrawn on the new basemap when the theme changes
const drawn: { map: MapLibre; draw: () => void }[] = [];
/** Calls draw on map's new basemap style after each theme change. */
export function onTheme(map: MapLibre, draw: () => void): void {
  drawn.push({ map, draw });
}
document.addEventListener('themechange', () => {
  for (const { map, draw } of drawn) {
    map.once('style.load', draw);
    map.setStyle(styleUrl(), { diff: false });
  }
});

export function boundsOf(L: MapLibre, coords: LngLat[]): MapLibre {
  const b = new L.LngLatBounds();
  for (const c of coords) b.extend(c);
  return b;
}

/** Drops basemap points of interest, which compete with stop numbers. */
export function quietBasemap(map: MapLibre): void {
  for (const layer of map.getStyle().layers) {
    if (layer['source-layer'] === 'poi') map.removeLayer(layer.id);
  }
}

/** A map on the basemap fitted to bounds, if given. The compact attribution
 * starts collapsed; MapLibre opens it on first load. */
export function newMap(
  L: MapLibre,
  container: HTMLElement,
  bounds: MapLibre | null,
  options: Record<string, unknown> = {}
): MapLibre {
  const map = new L.Map({
    container,
    style: styleUrl(),
    ...(bounds && { bounds }),
    fitBoundsOptions: { padding: 30, maxZoom: 15 },
    cooperativeGestures: true,
    attributionControl: { compact: true },
    ...options,
  });
  map.once('load', () => {
    const attrib = map.getContainer().querySelector('.maplibregl-ctrl-attrib');
    attrib?.classList.remove('maplibregl-compact-show');
    attrib?.removeAttribute('open');
  });
  return map;
}
