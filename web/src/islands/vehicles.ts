// Live vehicles from a GTFS Realtime vehicle positions feed: one poll per
// feed, drawn on any number of maps.

import { ink } from './basemap';
import { lineColor } from './colors';
import { type Caption, hits, onPointer, RANK_VEHICLE } from './map-pointer';
import type { MapLibre } from './maplibre';
import { agoLine, fetchFeed, num, pollWhileShown, showStatus, trackStatus } from './realtime';
import { t } from './text';

type LngLat = [number, number];

export interface Vehicle {
  id: string;
  label: string;
  routeId?: string;
  tripId?: string;
  stopId: string | null;
  status: number;
  at: LngLat;
  bearing: number | null;
  ts: number;
}

/** A vehicle's route as a map draws it. */
export interface VehicleRoute {
  color?: string | null;
}

/** What names a vehicle: a line above its label and the name of its stop. */
export interface VehicleParts {
  head?: string | null;
  stop?: string | null;
}

/** Takes a vehicle poll's results. */
export interface Listener {
  update(list: Vehicle[], feedTs: number): void;
  failed(): void;
}

export interface Drawer extends Listener {
  /** Puts the vehicle layers on a new basemap style. */
  draw(): void;
  /** Rebuilds the vehicles after routeOf changes. */
  refresh(): void;
  /** Rings these vehicles as hovered ones are. */
  mark(ids: string[]): void;
}

/** Where a vehicle is relative to its stop, from currentStatus. */
export function statusLine(v: Vehicle, stop: string): string {
  return t(STATUS_TEXT[v.status] ?? STATUS_TEXT[2], { stop });
}

/** A vehicle's caption lines: names first, then notes. */
export function vehicleLines(v: Vehicle, parts: VehicleParts): Caption {
  const names = [...(parts.head ? [parts.head] : []), t('map.vehicle', { label: v.label })];
  const notes = [...(parts.stop ? [statusLine(v, parts.stop)] : []), ...(v.ts ? [agoLine(v.ts)] : [])];
  return { names, notes };
}

// Bearing in degrees from a to b
function bearingOf(a: LngLat, b: LngLat): number {
  const rad = Math.PI / 180;
  const [x1, y1, x2, y2] = [a[0] * rad, a[1] * rad, b[0] * rad, b[1] * rad];
  const y = Math.sin(x2 - x1) * Math.cos(y2);
  const x = Math.cos(y1) * Math.sin(y2) - Math.sin(y1) * Math.cos(y2) * Math.cos(x2 - x1);
  return (Math.atan2(y, x) / rad + 360) % 360;
}
// Metres between two points, flat-earth, fine for a poll's movement
function metres(a: LngLat, b: LngLat): number {
  const k = Math.cos((a[1] * Math.PI) / 180);
  return Math.hypot((b[0] - a[0]) * k, b[1] - a[1]) * 111_320;
}
// Movement below this between polls gives no bearing
const MIN_MOVE_M = 15;

// Vehicle layers after web-common's layer-manager.ts addVehicleLayers: a
// route-colored dot, or a route-colored arrow for vehicles with a bearing,
// both in a white ring then a dark ring, and a ring around the focused one
const byZoom = (...stops: unknown[]) => ['interpolate', ['linear'], ['zoom'], ...stops];
const FOCUSED = ['boolean', ['feature-state', 'focused'], false];
const VEHICLE_CASING = '#0f172a';
// Ring widths in pixels: white (web-common's dot stroke, focused and not) and dark
const VEHICLE_RINGS = { white: { focused: 3, normal: 1.5 }, dark: 1 };
// Sizes as [zoom, value, ...] stops: web-common's (full) and the ones this
// page drew before (floor; for the casing, the old dot's outer edge, white
// border included). Where vehicles crowd, full sizes shrink by the crowd
// scale, never below the floor
type SizeKind = 'casing' | 'arrow' | 'halo' | 'hit';
const VEHICLE_SIZE: Record<SizeKind, { full: number[]; floor: number[] }> = {
  casing: { full: [8, 7, 14, 9.5, 18, 13], floor: [10, 4.25, 12, 5.05, 15, 7.5, 18, 12] },
  arrow: { full: [8, 0.6, 14, 0.85, 18, 1.15], floor: [10, 0.3, 12, 0.36, 15, 0.6, 18, 1] },
  halo: { full: [8, 11, 14, 17, 18, 23], floor: [10, 9, 12, 10, 15, 13, 18, 20] },
  hit: { full: [8, 12, 14, 15, 18, 20], floor: [10, 10, 15, 14, 18, 20] },
};
const VEHICLE_ZOOMS = [
  ...new Set(
    Object.values(VEHICLE_SIZE).flatMap(({ full, floor }) =>
      [...full, ...floor].filter((_, i) => i % 2 === 0)
    )
  ),
].sort((a, b) => a - b);

// The value of [zoom, value, ...] stops at zoom z, linear between stops
function stopAt(stops: number[], z: number): number {
  if (z <= stops[0]) return stops[1];
  for (let i = 2; i < stops.length; i += 2) {
    if (z <= stops[i]) {
      return (
        stops[i - 1] +
        ((stops[i + 1] - stops[i - 1]) * (z - stops[i - 2])) / (stops[i] - stops[i - 2])
      );
    }
  }
  return stops[stops.length - 1];
}

// A vehicle size at zoom z: the full size times scale, never below the floor
function sizeAt(kind: SizeKind, scale: number, z: number): number {
  const { full, floor } = VEHICLE_SIZE[kind];
  return Math.max(stopAt(floor, z), stopAt(full, z) * scale);
}

// A vehicle size by zoom; out wraps each stop's value
function vehicleSize(kind: SizeKind, scale: number, out: (v: number) => unknown = (v) => v) {
  return byZoom(...VEHICLE_ZOOMS.flatMap((z) => [z, out(sizeAt(kind, scale, z))]));
}

// The widest arrow halo an icon-size can draw. MapLibre's SDF shader puts the
// halo edge at alpha (6 - width / size) / 8, smoothed by 0.105 / size; past
// this width the edge reaches alpha 0 and the halo fills the whole image square
const arrowHalo = (size: number, width: number) => Math.max(0, Math.min(width, 6 * size - 0.84));

type Rings = { white: number; dark: number };
// Every vehicle's rings by zoom, the same for dots and arrows: both shrink
// together to fit the widest halo the arrow can draw at that zoom.
// f({ white, dark }, z) gives each stop's value
function vehicleRings(scale: number, f: (r: Rings, z: number) => number) {
  const rings = (z: number, focused: boolean) => {
    const white = VEHICLE_RINGS.white[focused ? 'focused' : 'normal'];
    const total = white + VEHICLE_RINGS.dark;
    const fit = arrowHalo(sizeAt('arrow', scale, z), total) / total;
    return f({ white: white * fit, dark: VEHICLE_RINGS.dark * fit }, z);
  };
  return byZoom(
    ...VEHICLE_ZOOMS.flatMap((z) => [z, ['case', FOCUSED, rings(z, true), rings(z, false)]])
  );
}

// Each sized vehicle property at scale, as [layer, paint or layout, property, value]
function vehicleSizes(scale: number): [string, 'paint' | 'layout', string, unknown][] {
  return [
    ['vehicles-halo', 'paint', 'circle-radius', vehicleSize('halo', scale, (v) => ['case', FOCUSED, v, 0])],
    ['vehicles-casing', 'paint', 'circle-radius', vehicleSize('casing', scale)],
    [
      'vehicles-dot',
      'paint',
      'circle-radius',
      vehicleRings(scale, (r, z) => sizeAt('casing', scale, z) - r.white - r.dark),
    ],
    ['vehicles-dot', 'paint', 'circle-stroke-width', vehicleRings(scale, (r) => r.white)],
    ['vehicles-arrow-casing', 'layout', 'icon-size', vehicleSize('arrow', scale)],
    ['vehicles-arrow-casing', 'paint', 'icon-halo-width', vehicleRings(scale, (r) => r.white + r.dark)],
    ['vehicles-arrow', 'layout', 'icon-size', vehicleSize('arrow', scale)],
    ['vehicles-arrow', 'paint', 'icon-halo-width', vehicleRings(scale, (r) => r.white)],
    ['vehicles-hit', 'paint', 'circle-radius', vehicleSize('hit', scale)],
  ];
}

type Point = { type: 'Feature'; properties: Record<string, unknown>; geometry: { type: 'Point'; coordinates: LngLat } };
type Points = { type: 'FeatureCollection'; features: Point[] };

// How far to shrink vehicles where they crowd: the mean spacing between the
// vehicles in view over the full hit area's diameter d at this zoom, at most
// 1. Spacing is sqrt(area / count) over the area they occupy, the cells of a
// d-pixel grid holding a vehicle, so empty parts of the view do not count:
// sqrt(cells * d^2 / count) / d
function crowdScale(map: MapLibre, features: Point[]): number {
  const d = 2 * stopAt(VEHICLE_SIZE.hit.full, map.getZoom());
  const view = map.getBounds();
  const cells = new Set<string>();
  let n = 0;
  for (const f of features) {
    if (!view.contains(f.geometry.coordinates)) continue;
    const p = map.project(f.geometry.coordinates);
    cells.add(`${Math.floor(p.x / d)},${Math.floor(p.y / d)}`);
    n++;
  }
  return n ? Math.min(1, Math.sqrt(cells.size / n)) : 1;
}

// A north-pointing arrow as an SDF, so icon-color tints it: each pixel's
// alpha is MapLibre's encoding of its signed distance d to the outline,
// (6 - d) / 8 with d > 0 outside, so halos are even rings out to 6 pixels
function addArrowImage(map: MapLibre): void {
  if (map.hasImage('vehicle-arrow')) return;
  const size = 48;
  const shape: LngLat[] = [
    [size / 2, 6],
    [size - 10, size - 8],
    [size / 2, size - 16],
    [10, size - 8],
  ];
  const edges = shape.map((a, i) => [a, shape[(i + 1) % shape.length]] as const);
  const segmentDistance = (x: number, y: number, [[ax, ay], [bx, by]]: readonly [LngLat, LngLat]) => {
    const dx = bx - ax;
    const dy = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(x - ax - t * dx, y - ay - t * dy);
  };
  // Even-odd crossings of a ray to the right
  const inside = (x: number, y: number) =>
    edges.filter(
      ([[ax, ay], [bx, by]]) => ay > y !== by > y && x < ax + ((y - ay) * (bx - ax)) / (by - ay)
    ).length %
      2 ===
    1;
  const data = new Uint8ClampedArray(size * size * 4);
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      const x = px + 0.5;
      const y = py + 0.5;
      const d = Math.min(...edges.map((e) => segmentDistance(x, y, e))) * (inside(x, y) ? -1 : 1);
      data[(py * size + px) * 4 + 3] = Math.round((255 * (6 - d)) / 8);
    }
  }
  map.addImage('vehicle-arrow', { width: size, height: size, data }, { sdf: true });
}

function addVehicleLayers(map: MapLibre, data: Points, scale: number): void {
  addArrowImage(map);
  map.addSource('vehicles', { type: 'geojson', data, promoteId: 'id' });
  const size = Object.fromEntries(
    vehicleSizes(scale).map(([id, , prop, value]) => [`${id} ${prop}`, value])
  );
  map.addLayer({
    id: 'vehicles-halo',
    type: 'circle',
    source: 'vehicles',
    paint: {
      'circle-radius': size['vehicles-halo circle-radius'],
      'circle-color': ink(),
      'circle-opacity': 0.25,
      'circle-stroke-color': ink(),
      'circle-stroke-width': ['case', FOCUSED, 2, 0],
    },
  });
  // Dark casing under the dot: the dot's white stroke leaves its outer ring
  map.addLayer({
    id: 'vehicles-casing',
    type: 'circle',
    source: 'vehicles',
    filter: ['==', ['get', 'has_bearing'], false],
    paint: { 'circle-radius': size['vehicles-casing circle-radius'], 'circle-color': VEHICLE_CASING },
  });
  map.addLayer({
    id: 'vehicles-dot',
    type: 'circle',
    source: 'vehicles',
    filter: ['==', ['get', 'has_bearing'], false],
    paint: {
      'circle-radius': size['vehicles-dot circle-radius'],
      'circle-color': ['get', 'color'],
      'circle-stroke-color': '#ffffff',
      'circle-stroke-width': size['vehicles-dot circle-stroke-width'],
    },
  });
  // The arrow as the dot: a dark arrow with a dark halo out to both rings,
  // under the route-colored arrow with a white halo
  const arrowLayout = (id: string) => ({
    'icon-image': 'vehicle-arrow',
    'icon-size': size[`${id} icon-size`],
    'icon-rotate': ['get', 'bearing'],
    'icon-rotation-alignment': 'map',
    'icon-allow-overlap': true,
    'icon-ignore-placement': true,
  });
  for (const [id, color, halo] of [
    ['vehicles-arrow-casing', VEHICLE_CASING, VEHICLE_CASING],
    ['vehicles-arrow', ['get', 'color'], '#ffffff'],
  ] as const) {
    map.addLayer({
      id,
      type: 'symbol',
      source: 'vehicles',
      filter: ['==', ['get', 'has_bearing'], true],
      layout: arrowLayout(id),
      paint: { 'icon-color': color, 'icon-halo-color': halo, 'icon-halo-width': size[`${id} icon-halo-width`] },
    });
  }
  // The only layer clicks and hovers query, never smaller than a drawn vehicle
  map.addLayer({
    id: 'vehicles-hit',
    type: 'circle',
    source: 'vehicles',
    paint: { 'circle-radius': size['vehicles-hit circle-radius'], 'circle-color': 'transparent', 'circle-opacity': 0 },
  });
}

// Resizes the vehicle layers to scale
function setVehicleScale(map: MapLibre, scale: number): void {
  for (const [id, kind, prop, value] of vehicleSizes(scale)) {
    if (!map.getLayer(id)) continue;
    if (kind === 'paint') map.setPaintProperty(id, prop, value);
    else map.setLayoutProperty(id, prop, value);
  }
}

// Where a vehicle is relative to its stop, from currentStatus
const STATUS_TEXT = ['map.arriving_at', 'map.stopped_at', 'map.next_stop'];

/**
 * Polls url every POLL_MS while el is on screen and the tab is visible, and
 * passes each poll's vehicles to every drawer added: add(drawer) calls
 * drawer.update(list, ts) now if a poll has returned and after each poll,
 * drawer.failed() when one fails.
 */
export function vehiclePoller(el: Element, url: string): { add<D extends Listener>(drawer: D): D } {
  const drawers = new Set<Listener>();
  let list: Vehicle[] | null = null;
  let feedTs = 0;
  // Last position and bearing per vehicle, for feeds that send no bearing
  const last = new Map<string, { at: LngLat; bearing: number | null }>();
  pollWhileShown(el, async () => {
    let feed;
    try {
      feed = await fetchFeed(url);
    } catch (err) {
      for (const d of drawers) d.failed();
      throw err;
    }
    feedTs = num(feed.header?.timestamp) || Date.now() / 1000;
    const next: Vehicle[] = [];
    for (const entity of feed.entity ?? []) {
      const v = entity.vehicle;
      const pos = v?.position;
      if (!pos) continue;
      const id: string = v.vehicle?.id || entity.id;
      const at: LngLat = [pos.longitude, pos.latitude];
      const seen = last.get(id);
      let bearing: number | null = Object.hasOwn(pos, 'bearing') ? pos.bearing : null;
      if (bearing == null && seen) {
        bearing = metres(seen.at, at) >= MIN_MOVE_M ? bearingOf(seen.at, at) : seen.bearing;
      }
      if (!seen || metres(seen.at, at) >= MIN_MOVE_M) last.set(id, { at, bearing });
      next.push({
        id,
        label: v.vehicle?.label || id,
        routeId: v.trip?.routeId,
        tripId: v.trip?.tripId,
        stopId: v.stopId || null,
        // Unset means IN_TRANSIT_TO, as the spec defaults it
        status: Object.hasOwn(v, 'currentStatus') ? v.currentStatus : 2,
        at,
        bearing,
        ts: num(v.timestamp) || feedTs,
      });
    }
    list = next;
    for (const d of drawers) d.update(list, feedTs);
  });
  return {
    add(drawer) {
      drawers.add(drawer);
      if (list) drawer.update(list, feedTs);
      return drawer;
    },
  };
}

/** What a vehicle drawer is told. */
export interface VehicleOptions<R extends VehicleRoute> {
  /** A vehicle's route, or null to leave it off this map. */
  routeOf(v: Vehicle): R | null;
  /** What names a vehicle in the caption. */
  describe(v: Vehicle, route: R): VehicleParts;
  /** The caption's key for what a click on these vehicles does. */
  hint(vs: Vehicle[]): string;
  /** Opens the clicked vehicles. */
  pick(vs: Vehicle[]): void;
  /** The line that counts the vehicles drawn. */
  status?: HTMLElement | null;
}

/**
 * Draws a poller's vehicles on one map. Hovered vehicles get a ring and are
 * named in the map's caption; a click picks the vehicles under it.
 */
export function vehicleDrawer<R extends VehicleRoute>(map: MapLibre, o: VehicleOptions<R>): Drawer {
  const status = o.status ?? null;
  let list: Vehicle[] = [];
  // Ringed vehicles: hovered and marked
  let hovered: string[] = [];
  let marked: string[] = [];
  let ringed = new Set<string>();
  // The features last drawn and their crowd scale
  let shown: Points = { type: 'FeatureCollection', features: [] };
  let scale = 1;

  const features = (): Points => {
    const out: Point[] = [];
    for (const v of list) {
      const route = o.routeOf(v);
      if (!route) continue;
      const properties: Record<string, unknown> = {
        id: v.id,
        color: lineColor(route.color),
        has_bearing: v.bearing != null,
      };
      if (v.bearing != null) properties.bearing = v.bearing;
      out.push({ type: 'Feature', properties, geometry: { type: 'Point', coordinates: v.at } });
    }
    return { type: 'FeatureCollection', features: out };
  };
  // Sets the focused state of every ringed vehicle, or all of them again after a redraw
  const setRings = (all = false) => {
    const next = new Set([...hovered, ...marked]);
    if (!map.getSource('vehicles')) {
      ringed = next;
      return;
    }
    for (const id of ringed) {
      if (all || !next.has(id)) map.setFeatureState({ source: 'vehicles', id }, { focused: false });
    }
    for (const id of next) {
      if (all || !ringed.has(id)) map.setFeatureState({ source: 'vehicles', id }, { focused: true });
    }
    ringed = next;
  };
  const rescale = () => {
    const next = crowdScale(map, shown.features);
    if (next === scale) return;
    scale = next;
    setVehicleScale(map, scale);
  };
  const show = () => {
    shown = features();
    map.getSource('vehicles')?.setData(shown);
    rescale();
  };
  const draw = () => {
    addVehicleLayers(map, shown, scale);
    setRings(true);
  };
  const refresh = () => show();

  // The vehicles drawn at point
  const at = (point: { x: number; y: number }): Vehicle[] => {
    const ids = new Set(hits(map, point, ['vehicles-hit'], 4).map((f) => f.properties.id));
    return list.filter((v) => ids.has(v.id) && o.routeOf(v));
  };

  draw();
  onPointer(map, {
    rank: RANK_VEHICLE,
    hover(point) {
      const vs = point ? at(point) : [];
      const ids = vs.map((v) => v.id);
      if (ids.join('\n') !== hovered.join('\n')) {
        hovered = ids;
        setRings();
      }
      if (!vs.length) return null;
      const hint = t(o.hint(vs));
      if (vs.length > 1) {
        return { names: vs.map((v) => t('map.vehicle', { label: v.label })), more: 'root.more', notes: [hint] };
      }
      const lines = vehicleLines(vs[0], o.describe(vs[0], o.routeOf(vs[0])!));
      return { ...lines, notes: [...lines.notes, hint] };
    },
    click(point) {
      const vs = at(point);
      if (!vs.length) return false;
      o.pick(vs);
      return true;
    },
  });
  map.on('moveend', rescale);
  if (status) trackStatus(status);

  const update = (next: Vehicle[], feedTs: number) => {
    list = next;
    show();
    if (status) {
      status.dataset.n = String(shown.features.length);
      status.dataset.ts = String(feedTs);
      status.hidden = false;
      showStatus(status);
    }
  };
  const failed = () => {
    if (status) status.hidden = true;
  };
  const mark = (ids: string[]) => {
    marked = ids;
    setRings();
  };
  return { draw, refresh, update, failed, mark };
}
