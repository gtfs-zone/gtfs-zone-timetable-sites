// A route map's data from its route file and timetables: the shapes (or stop
// sequences) of the trips in the tables, and the numbered stops with their
// ends and draw ranks, as maps/geo.py's route_data made them. Free of the DOM.
import { endpointThreshold } from 'gtfs-zone-web-common/gtfs/route-strip';
import type { Timetable } from 'gtfs-zone-web-common/gtfs/timetable';
import { decodePolyline } from 'gtfs-zone-web-common/util/polyline';

import type { RouteData } from '../../../schema/site-data';
import type { LngLat } from './basemap';

/** A stop: [lon, lat, number, name, 1 at an end, mark rank]. */
export type MapStop = [number, number, number, string, number, number];

export interface RouteMapData {
  lines: LngLat[][];
  stops: MapStop[];
  /** #rrggbb, null for none. */
  color: string | null;
  text: string | null;
  /** Live vehicles: the feed's route ids behind the route, and its trip ids when few enough. */
  rt?: { url: string; routes: string[]; trips: string[] };
}

/** Trip ids matched to vehicles at most; past this, route ids alone. */
const MAX_RT_TRIPS = 400;

/** Stop ids in table order, and the stops where enough trips start or end to count as an end. */
function tableStops(tables: Timetable[]): Set<string> {
  const stops = new Set<string>();
  const starts = new Map<string, number>();
  const ends = new Map<string, number>();
  let trips = 0;
  for (const table of tables) {
    for (const row of table.rows) stops.add(row.stopId);
    for (const column of table.columns) {
      const served = table.rows.filter((_, k) => column.cells[k]).map((row) => row.stopId);
      if (!served.length) continue;
      trips++;
      starts.set(served[0], (starts.get(served[0]) ?? 0) + 1);
      ends.set(served[served.length - 1], (ends.get(served[served.length - 1]) ?? 0) + 1);
    }
  }
  const threshold = endpointThreshold(trips);
  return new Set([...stops].filter((id) => Math.max(starts.get(id) ?? 0, ends.get(id) ?? 0) >= threshold));
}

/**
 * The map of a route's tables: lines from the shapes of their trips, or the
 * stop sequences of trips without one; numbered stops (`numbers`) in number
 * order, ranked ends first, then stops with exact times, then by number.
 */
export function routeMapData(
  data: RouteData,
  tables: Timetable[],
  numbers: ReadonlyMap<string, number>,
  colors: [string, string] | null,
  vehicles: string | null,
): RouteMapData {
  const index = new Map(data.stops.id.map((id, i) => [id, i]));
  const tripIndex = new Map(data.trips.id.map((id, i) => [id, i]));
  const point = (id: string): LngLat | null => {
    const i = index.get(id);
    const lat = i === undefined ? null : data.stops.lat?.[i];
    const lon = i === undefined ? null : data.stops.lon?.[i];
    return lat === null || lat === undefined || lon === null || lon === undefined ? null : [lon, lat];
  };
  const tripIds = [...new Set(tables.flatMap((table) => table.columns.map((column) => column.tripId)))];

  const shapes = new Set<number>();
  const sequences = new Set<number>();
  for (const id of tripIds) {
    const i = tripIndex.get(id);
    if (i === undefined) continue;
    const shape = data.trips.shape?.[i] ?? -1;
    if (shape >= 0 && data.shapes?.[shape]) shapes.add(shape);
    else sequences.add(data.trips.pattern[i]);
  }
  const lines: LngLat[][] = [];
  for (const shape of shapes) {
    const points = decodePolyline(data.shapes![shape]);
    if (points?.length) lines.push(points.map(([lat, lon]): LngLat => [lon, lat]));
  }
  for (const pattern of sequences) {
    const path = data.patterns[pattern].stops.map((stop) => point(data.stops.id[stop])).filter((p): p is LngLat => p !== null);
    if (path.length) lines.push(path);
  }

  const ends = tableStops(tables);
  const exact = new Set(tables.flatMap((table) => table.rows.filter((row) => row.exact).map((row) => row.stopId)));
  const name = (id: string) => (data.stops.name?.[index.get(id) ?? -1] ?? '').split(/\s+/).filter(Boolean).join(' ');
  const numbered = [...numbers].sort((a, b) => a[1] - b[1]);
  const stops: MapStop[] = [];
  const ids: string[] = [];
  for (const [id, num] of numbered) {
    const at = point(id);
    if (!at) continue;
    stops.push([at[0], at[1], num, name(id), ends.has(id) ? 1 : 0, 0]);
    ids.push(id);
  }
  const order = stops
    .map((_, i) => i)
    .sort((a, b) => stops[b][4] - stops[a][4] || Number(exact.has(ids[b])) - Number(exact.has(ids[a])) || stops[a][2] - stops[b][2]);
  order.forEach((i, rank) => (stops[i][5] = rank));

  const out: RouteMapData = {
    lines,
    stops,
    color: colors ? `#${colors[0]}` : null,
    text: colors ? `#${colors[1]}` : null,
  };
  if (vehicles) {
    out.rt = {
      url: vehicles,
      routes: [...new Set(data.routes.map((route) => route.id))].sort(),
      trips: tripIds.length <= MAX_RT_TRIPS ? tripIds : [],
    };
  }
  return out;
}
