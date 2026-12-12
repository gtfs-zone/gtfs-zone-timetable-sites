// MapLibre and pmtiles, loaded from jsdelivr on first use, and the page theme.

const MAPLIBRE = 'https://cdn.jsdelivr.net/npm/maplibre-gl@6.16.0/dist/';
const PMTILES = 'https://cdn.jsdelivr.net/npm/pmtiles@4.5.0/+esm';

// The page's theme, set by base.html, or the system's
const prefersDark = matchMedia('(prefers-color-scheme: dark)');
export const isDark = (): boolean => {
  const theme = document.documentElement.dataset.theme;
  return theme ? theme === 'dark' : prefersDark.matches;
};

// MapLibre's module and its objects, typed loosely: it is not bundled.
export type MapLibre = any;
let lib: Promise<MapLibre> | undefined;
export function maplibre(): Promise<MapLibre> {
  lib ??= (async () => {
    const css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = `${MAPLIBRE}maplibre-gl.css`;
    // Before the page's stylesheet, so its map rules win at equal specificity
    const own = document.querySelector('link[rel="stylesheet"][href$="style.css"]');
    if (own) own.before(css);
    else document.head.append(css);
    const L = await import(`${MAPLIBRE}maplibre-gl.mjs`);
    // MapLibre parses tiles on one worker outside Safari; half the cores, up to 4
    L.setWorkerCount(Math.min(Math.max(Math.floor(navigator.hardwareConcurrency / 2), 1), 4));
    return L;
  })();
  return lib;
}

let withPmtiles: Promise<MapLibre> | undefined;
/** MapLibre with the `pmtiles://` protocol added. */
export function maplibreWithPmtiles(): Promise<MapLibre> {
  withPmtiles ??= (async () => {
    const [L, pmtiles] = await Promise.all([maplibre(), import(PMTILES)]);
    L.addProtocol('pmtiles', new pmtiles.Protocol().tile);
    return L;
  })();
  return withPmtiles;
}
