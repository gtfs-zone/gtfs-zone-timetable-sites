// MapLibre and pmtiles, loaded from jsdelivr on first use, and the page theme.

const MAPLIBRE = 'https://cdn.jsdelivr.net/npm/maplibre-gl@6.16.0/dist/';
const PMTILES = 'https://cdn.jsdelivr.net/npm/pmtiles@4.5.0/+esm';

// The page's theme, set by Base.astro, or the system's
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
    // Before the page's stylesheets, so their map rules win at equal specificity
    const own = document.querySelector('link[rel="stylesheet"]');
    if (own) own.before(css);
    else document.head.append(css);
    return import(`${MAPLIBRE}maplibre-gl.mjs`);
  })();
  return lib;
}

let withPmtiles: Promise<MapLibre> | undefined;
let pmtilesLib: any;
let protocol: any;
/** MapLibre with the `pmtiles://` protocol added. */
export function maplibreWithPmtiles(): Promise<MapLibre> {
  withPmtiles ??= (async () => {
    const [L, pmtiles] = await Promise.all([maplibre(), import(PMTILES)]);
    pmtilesLib = pmtiles;
    protocol = new pmtiles.Protocol();
    L.addProtocol('pmtiles', protocol.tile);
    return L;
  })();
  return withPmtiles;
}

/** The metadata of the archive a `pmtiles://${url}` source reads, from the
 * protocol's own copy so it is fetched once. */
export async function pmtilesMetadata(url: string): Promise<unknown> {
  await maplibreWithPmtiles();
  if (!protocol.get(url)) protocol.add(new pmtilesLib.PMTiles(url));
  return protocol.get(url).getMetadata();
}
