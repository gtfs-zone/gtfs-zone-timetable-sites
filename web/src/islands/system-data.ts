// The system map's data: map.json (MapData) joined with the page's routes,
// stop names in the page set's language, and the GeoJSON drawn from it.
// Free of the DOM and MapLibre, so it is tested in node.

import { routeSortKey } from 'gtfs-zone-web-common/gtfs/route-sort';
import { decodePolyline } from 'gtfs-zone-web-common/util/polyline';
import { DATA_SCHEMA, type MapData } from '../../../schema/site-data';

type LngLat = [number, number];

/** A route as the system map shows it; the page renders these from summary.json. */
export interface SystemRoute {
  /** Route group key: map.json's `routes` entry and the list's `#r-<key>` anchor. */
  key: string;
  /** Short label on the line labels. */
  badge: string;
  /** Name in the caption. */
  title: string;
  /** `#rrggbb` or summary.json's `RRGGBB`, null for none (drawn in the basemap's ink). */
  color: string | null;
  /** Text on the badge, as color; null for black or white by contrast. */
  text: string | null;
  /** Mode the chips filter by. */
  mode: string;
  /** GTFS route_type, for the paint order; none for a route the page did not pass. */
  type?: number;
  /** GTFS route_ids, to match live vehicles. */
  ids: string[];
}

/** What SystemMap.astro passes the island, as JSON in data-config. */
export interface SystemMapConfig {
  /** URL of the site's map.json. */
  src: string;
  /** Routes, matched to map.json's by key. */
  routes: SystemRoute[];
  /** The page set's language, for stop names from map.json's translations. */
  lang: string;
  /** GTFS Realtime vehicle positions URL, for live vehicles. */
  vehicles?: string | null;
}

/** map.json ready to draw: routes by map.json's indexes, lines and stops as [lon, lat]. */
export interface SystemData {
  routes: SystemRoute[];
  /** `r`: the routes on a line, the topmost first. */
  lines: { r: number[]; c: LngLat[] }[];
  /** Each route's paint order, higher on top, by the GTFS editor's rule: its mode, then its number of lines. */
  keys: number[];
  /** Stops served by two or more routes: [lon, lat, name, route indexes]. */
  stops: [number, number, string, number[]][];
}

/** A stop's name in `lang` from map.json's translations, else the feed's own. */
export function stopName(map: MapData, stopId: string, lang: string): string {
  const name = map.names[stopId] ?? '';
  const rows = map.translations?.[lang]?.['stops.stop_name'];
  return rows?.[stopId] ?? rows?.[`=${name}`] ?? name;
}

// routes.txt colors come without the #
const hex = (color: string | null): string | null =>
  color && /^[0-9a-f]{6}$/i.test(color) ? `#${color}` : color;

/** Route indexes from the top of the map down; of two with the same key the later is on top. */
export function topFirst(owners: number[], keys: number[]): number[] {
  return [...owners].sort((a, b) => keys[b] - keys[a] || b - a);
}

/** Joins map.json with the page's routes; a route the page did not pass is named by its key. */
export function systemData(map: MapData, routes: SystemRoute[], lang: string): SystemData {
  if (map.schema !== DATA_SCHEMA || map.kind !== 'map') {
    throw new Error(`map.json: schema ${map.schema} ${map.kind}, want ${DATA_SCHEMA} map`);
  }
  const byKey = new Map(
    routes.map((r) => [r.key, { ...r, color: hex(r.color), text: hex(r.text) }])
  );
  const joined = map.routes.map(
    (key) => byKey.get(key) ?? { key, badge: key, title: key, color: null, text: null, mode: '', ids: [] }
  );
  const lines = map.lines.flatMap(({ r, c }) => {
    const points = decodePolyline(c);
    return points?.length ? [{ r, c: points }] : [];
  });
  const count = joined.map(() => 0);
  for (const line of lines) for (const i of line.r) count[i]++;
  const keys = joined.map((r, i) => routeSortKey(r.type, count[i]));
  return {
    routes: joined,
    lines: lines.map(({ r, c }) => ({ r: topFirst(r, keys), c })),
    keys,
    stops: map.stops.map(([lat, lon, owners, id]) => [lon, lat, stopName(map, id, lang), owners]),
  };
}

/** Comma-wrapped modes of routes, as ",bus,tram,", for mode filters. */
const modesOf = (data: SystemData, owners: number[]) =>
  `,${[...new Set(owners.map((i) => data.routes[i].mode))].join(',')},`;

/** The lines and transfer stops as GeoJSON, a line several routes share drawn as the top one; colorOf gives a route color, or ink for none. */
export function systemGeojson(data: SystemData, colorOf: (color: string | null) => string) {
  const features = data.lines.map((line, id) => ({
    type: 'Feature',
    id,
    properties: {
      rs: `,${line.r.join(',')},`,
      ms: modesOf(data, line.r),
      color: colorOf(data.routes[line.r[0]].color),
      sort: data.keys[line.r[0]],
    },
    geometry: { type: 'LineString', coordinates: line.c.length > 1 ? line.c : [line.c[0], line.c[0]] },
  }));
  const stops = data.stops.map(([lon, lat, name, owners]) => ({
    type: 'Feature',
    properties: { name, ms: modesOf(data, owners) },
    geometry: { type: 'Point', coordinates: [lon, lat] },
  }));
  return {
    lines: { type: 'FeatureCollection', features },
    stops: { type: 'FeatureCollection', features: stops },
  };
}

/** A filter for features of any enabled mode. */
export function modeFilter(enabled: Set<string>): unknown {
  return ['any', ...[...enabled].map((m) => ['in', `,${m},`, ['get', 'ms']])];
}
