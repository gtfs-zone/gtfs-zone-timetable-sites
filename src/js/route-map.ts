// A route's map: its lines and numbered stops, inset maps where stops crowd,
// and its live vehicles. Hovering any of them widens it and names it in the
// map's caption; a click on stops or vehicles marks their rows or trips in
// the timetables, on the line scrolls them to the trips running now.

import {
  boundsOf,
  FONT,
  ink,
  type LngLat,
  newMap,
  onTheme,
  paper,
  quietBasemap,
} from './basemap';
import { DOT, dotText, lineColor, onColor } from './colors';
import { hits, onPointer, RANK_LABEL, RANK_LINE, RANK_STOP, setCaption } from './map-pointer';
import { type MapLibre, maplibre } from './maplibre';
import { LABELS_LAYER, lineLabels } from './line-labels';
import { cardMarks, type Marks, scrollToRunning } from './trip-marks';
import { LANG, t } from './text';
import { type Drawer, type Vehicle, vehicleDrawer, vehiclePoller } from './vehicles';

const SIZE = { radius: 8, end: 9, stroke: 2, tick: 2.5, text: 10, line: 4, casing: 7 };
// Inset maps per route at most; each is its own WebGL map
const MAX_INSETS = 3;
// Insets zoom in this far past the main map, so each shows at most 1/16 of its area
const INSET_ZOOM = 2;
// Hidden stops an inset must reveal to be shown
const MIN_REVEAL = 2;
// Centers of two numbered stops at least this far apart, as their icons collide
const MARK_GAP = 2 * (SIZE.radius + SIZE.stroke) + 2;

/** A stop: [lon, lat, number, name, 1 at an end, mark rank]. */
type Stop = [number, number, number, string, number, number];

/** A route page's .route-data, as build.route_data writes it. */
interface RouteData {
  lines: LngLat[][];
  stops: Stop[];
  color: string | null;
  text: string | null;
  rt?: { url: string; routes: string[]; trips: string[] };
}

function routeGeojson(data: RouteData) {
  const features: unknown[] = data.lines.map((c) => ({
    type: 'Feature',
    properties: { kind: 'line' },
    geometry: { type: 'LineString', coordinates: c.length > 1 ? c : [c[0], c[0]] },
  }));
  for (const [lon, lat, num, name, end, rank] of data.stops) {
    features.push({
      type: 'Feature',
      properties: { kind: 'stop', num, name, end, rank },
      geometry: { type: 'Point', coordinates: [lon, lat] },
    });
  }
  return { type: 'FeatureCollection', features };
}

function allCoords(data: RouteData): LngLat[] {
  return [...data.lines.flat(), ...data.stops.map((s): LngLat => [s[0], s[1]])];
}

// A filled circle with a stroke as a map image, drawn at twice the pixel size
function circleImage(radius: number, fill: string, stroke: string) {
  const scale = 2;
  const size = Math.ceil(2 * (radius + SIZE.stroke)) * scale;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  ctx.beginPath();
  ctx.arc(size / 2, size / 2, (radius + SIZE.stroke / 2) * scale, 0, 2 * Math.PI);
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.lineWidth = SIZE.stroke * scale;
  ctx.strokeStyle = stroke;
  ctx.stroke();
  return [ctx.getImageData(0, 0, size, size), { pixelRatio: scale }] as const;
}

// Every stop is a small white dot; a numbered mark covers it where it does
// not overlap a mark of lower rank, at every zoom
function addRouteLayers(map: MapLibre, data: RouteData): void {
  const color = lineColor(data.color);
  const text = onColor(color, data.text);
  const isLine = ['==', ['get', 'kind'], 'line'];
  const isStop = ['==', ['get', 'kind'], 'stop'];
  const isEnd = ['==', ['get', 'end'], 1];
  const layout = { 'line-join': 'round', 'line-cap': 'round' };
  for (const [id, image] of [
    ['stop-mark', circleImage(SIZE.radius, DOT, color)],
    ['stop-end', circleImage(SIZE.end, color, color)],
  ] as const) {
    if (map.hasImage(id)) map.removeImage(id);
    map.addImage(id, ...image);
  }
  map.addSource('route', { type: 'geojson', data: routeGeojson(data) });
  map.addLayer({ id: 'casing', type: 'line', source: 'route', filter: isLine, layout, paint: { 'line-color': paper(), 'line-width': SIZE.casing } });
  map.addLayer({ id: 'line', type: 'line', source: 'route', filter: isLine, layout, paint: { 'line-color': color, 'line-width': SIZE.line } });
  // Hovered lines twice as wide, as the lines map draws them
  map.addLayer({
    id: 'line-hover',
    type: 'line',
    source: 'route',
    filter: isLine,
    layout: { ...layout, visibility: 'none' },
    paint: { 'line-color': color, 'line-width': SIZE.line * 2 },
  });
  map.addLayer({
    id: 'stops',
    type: 'circle',
    source: 'route',
    filter: isStop,
    paint: { 'circle-radius': SIZE.tick, 'circle-color': DOT, 'circle-stroke-color': color, 'circle-stroke-width': 1.5 },
  });
  // A ring in the line color under hovered and marked stops
  map.addLayer({
    id: 'stop-ring',
    type: 'circle',
    source: 'route',
    filter: ['all', isStop, ['in', ['get', 'num'], ['literal', []]]],
    paint: { 'circle-radius': SIZE.end + SIZE.stroke + 3, 'circle-color': color, 'circle-opacity': 0.35 },
  });
  map.addLayer({
    id: 'stop-marks',
    type: 'symbol',
    source: 'route',
    filter: isStop,
    layout: {
      'symbol-sort-key': ['get', 'rank'],
      'icon-image': ['case', isEnd, 'stop-end', 'stop-mark'],
      'icon-padding': 1,
      'text-field': ['to-string', ['get', 'num']],
      'text-font': FONT,
      'text-size': SIZE.text,
      'text-padding': 0,
    },
    paint: { 'text-color': ['case', isEnd, text, dotText(color)] },
  });
  // End stops named where there is room
  map.addLayer({
    id: 'end-names',
    type: 'symbol',
    source: 'route',
    filter: ['all', isStop, isEnd],
    layout: {
      'text-field': ['get', 'name'],
      'text-font': FONT,
      'text-size': 12,
      'text-variable-anchor': ['left', 'right', 'top', 'bottom'],
      'text-radial-offset': 1.1,
      'text-justify': 'auto',
      'text-max-width': 10,
    },
    paint: { 'text-color': ink(), 'text-halo-color': paper(), 'text-halo-width': 1.5 },
  });
}

type StopProps = { num: number; name: string };

// Rings the stops by number on a map drawn by addRouteLayers
function ringStops(map: MapLibre, nums: number[]): void {
  if (!map.getLayer('stop-ring')) return;
  map.setFilter('stop-ring', ['all', ['==', ['get', 'kind'], 'stop'], ['in', ['get', 'num'], ['literal', nums]]]);
}

// Hover and click on a route map's stops and lines: stops are named and
// marked in the timetables, the line names the route and scrolls the
// timetables to its running trips
function pointerHandlers(map: MapLibre, card: Element, marks: Marks, title: string): void {
  let hovered: number[] = [];
  const ring = () => ringStops(map, [...new Set([...hovered, ...marks.marked()])]);
  marks.onStops(ring);
  const stopsAt = (point: { x: number; y: number }): StopProps[] =>
    [
      ...new Map<number, StopProps>(
        hits(map, point, ['stops'], 8).map((f) => [f.properties.num, f.properties])
      ).values(),
    ].sort((a, b) => a.num - b.num);
  onPointer(map, {
    rank: RANK_STOP,
    hover(point) {
      const stops = point ? stopsAt(point) : [];
      const nums = stops.map((s) => s.num);
      if (nums.join() !== hovered.join()) {
        hovered = nums;
        ring();
      }
      if (!stops.length) return null;
      return {
        names: stops.map((s) => `${s.num}. ${s.name}`),
        more: 'root.more',
        notes: [t('map.click_rows')],
      };
    },
    click(point) {
      const stops = stopsAt(point);
      if (!stops.length) return false;
      marks.stops(stops.map((s) => s.num));
      return true;
    },
    miss: () => marks.clear(),
  });
  // The line widens while it or its label is hovered; the label takes the
  // pointer over stops and vehicles under it
  let onLabel = false;
  let onLine = false;
  const widen = () => {
    if (map.getLayer('line-hover')) map.setLayoutProperty('line-hover', 'visibility', onLabel || onLine ? 'visible' : 'none');
  };
  const caption = (on: boolean) => (on ? { names: title ? [title] : [], notes: [t('map.click_timetable')] } : null);
  const open = (on: boolean) => {
    if (!on) return false;
    marks.clear();
    scrollToRunning(card, true);
    return true;
  };
  onPointer(map, {
    rank: RANK_LABEL,
    hover(point) {
      onLabel = point != null && hits(map, point, [LABELS_LAYER], 0).length > 0;
      widen();
      return caption(onLabel);
    },
    click: (point) => open(hits(map, point, [LABELS_LAYER], 0).length > 0),
  });
  onPointer(map, {
    rank: RANK_LINE,
    hover(point) {
      onLine = point != null && hits(map, point, ['line'], 4).length > 0;
      widen();
      return caption(onLine);
    },
    click: (point) => open(hits(map, point, ['line'], 4).length > 0),
  });
}

/* Insets */

// MapLibre's world size in pixels at zoom 0
const WORLD = 512;
const mercator = ([lon, lat]: LngLat): [number, number] => {
  const sin = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * WORLD, (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * WORLD];
};

interface View {
  zoom: number;
  project(c: LngLat): { x: number; y: number };
  unproject(p: [number, number]): LngLat;
}

// The view a w x h map gets when fitted to coords as newMap fits it (padding
// 30, max zoom 15), computed before the map exists: its zoom, and project and
// unproject between [lon, lat] and its pixels
function fitView(coords: LngLat[], w: number, h: number): View {
  const pts = coords.map(mercator);
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const zoom = Math.min(15, Math.log2(Math.min((w - 60) / (x1 - x0), (h - 60) / (y1 - y0))));
  const k = 2 ** zoom;
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  const project = (c: LngLat) => {
    const [x, y] = mercator(c);
    return { x: (x - cx) * k + w / 2, y: (y - cy) * k + h / 2 };
  };
  const unproject = ([px, py]: [number, number]): LngLat => {
    const x = (px - w / 2) / k + cx;
    const y = (py - h / 2) / k + cy;
    return [(x / WORLD) * 360 - 180, (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / WORLD))) * 180) / Math.PI];
  };
  return { zoom, project, unproject };
}

type Mark = { num: number; rank: number; x: number; y: number };

// Marks placed by rank, each MARK_GAP from those placed before it, as the
// stop-marks layer places them
function placeMarks<M extends Mark>(points: M[]): M[] {
  const placed: M[] = [];
  for (const s of [...points].sort((a, b) => a.rank - b.rank)) {
    if (placed.every((p) => Math.hypot(p.x - s.x, p.y - s.y) >= MARK_GAP)) placed.push(s);
  }
  return placed;
}

// Stops whose numbered marks do not fit on a view
function hiddenStops(view: View, data: RouteData): Stop[] {
  const shown = new Set(
    placeMarks(data.stops.map(([lon, lat, num, , , rank]) => ({ num, rank, ...view.project([lon, lat]) }))).map(
      (s) => s.num
    )
  );
  return data.stops.filter((s) => !shown.has(s[2]));
}

type Pick = { center: LngLat; coords: LngLat[]; first: number };

// Insets of w x h pixels at INSET_ZOOM past the main view, each placed where
// it reveals the most hidden stops; inside one, marks are placed by rank and
// MARK_GAP as on the map. Each is its center and the revealed stops' coords.
function pickInsets(view: View, data: RouteData, hidden: Stop[], w: number, h: number): Pick[] {
  const k = 2 ** INSET_ZOOM;
  const pad = SIZE.radius + SIZE.stroke;
  const stops = data.stops.map(([lon, lat, num, , , rank]) => {
    const p = view.project([lon, lat]);
    return { num, rank, coords: [lon, lat] as LngLat, x: p.x * k, y: p.y * k };
  });
  let left = new Set(hidden.map((s) => s[2]));
  const picks: Pick[] = [];
  while (picks.length < MAX_INSETS) {
    let best: typeof stops = [];
    for (const c of stops) {
      if (!left.has(c.num)) continue;
      const inside = stops.filter((s) => Math.abs(s.x - c.x) <= w / 2 - pad && Math.abs(s.y - c.y) <= h / 2 - pad);
      const revealed = placeMarks(inside).filter((s) => left.has(s.num));
      if (revealed.length > best.length) best = revealed;
    }
    if (best.length < MIN_REVEAL) break;
    left = new Set([...left].filter((num) => !best.some((s) => s.num === num)));
    const center = view.unproject([
      (Math.min(...best.map((s) => s.x)) + Math.max(...best.map((s) => s.x))) / 2 / k,
      (Math.min(...best.map((s) => s.y)) + Math.max(...best.map((s) => s.y))) / 2 / k,
    ]);
    picks.push({ center, coords: best.map((s) => s.coords), first: Math.min(...best.map((s) => s.num)) });
  }
  return picks.sort((a, b) => a.first - b.first);
}

const RANK: Record<string, number> = { city: 0, town: 1, village: 2, suburb: 3, neighbourhood: 4 };

// The largest place shown in the map's view, nearest coords first, from the
// basemap's place labels; "" when none is in view
function placeName(map: MapLibre, coords: LngLat[]): string {
  const cx = coords.reduce((a, c) => a + c[0], 0) / coords.length;
  const cy = coords.reduce((a, c) => a + c[1], 0) / coords.length;
  const kx = Math.cos((cy * Math.PI) / 180);
  const view = map.getBounds();
  const places = (map.querySourceFeatures('openmaptiles', { sourceLayer: 'place' }) as MapLibre[])
    .filter((f) => f.properties.class in RANK && f.geometry.type === 'Point' && view.contains(f.geometry.coordinates))
    .map((f) => {
      const [x, y] = f.geometry.coordinates;
      return {
        name: (f.properties[`name:${LANG}`] || f.properties.name) as string,
        rank: RANK[f.properties.class],
        dist: Math.hypot((x - cx) * kx, y - cy),
      };
    })
    .sort((a, b) => a.rank - b.rank || a.dist - b.dist);
  return places[0]?.name ?? '';
}

const letter = (i: number) => String.fromCharCode(65 + i);

// The area a map shows, as a closed ring
function viewRing(map: MapLibre): LngLat[] {
  const b = map.getBounds();
  const [w, s, e, n] = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
  return [[w, s], [e, s], [e, n], [w, n], [w, s]];
}

// Boxes on the main map around what each inset shows, lettered as the
// insets are; skipped until the route layers are on the current style
function drawBoxes(map: MapLibre, rings: (LngLat[] | undefined)[]): void {
  const features: unknown[] = [];
  rings.forEach((ring, i) => {
    if (!ring) return;
    features.push({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: ring } });
    features.push({ type: 'Feature', properties: { letter: letter(i) }, geometry: { type: 'Point', coordinates: ring[3] } });
  });
  const data = { type: 'FeatureCollection', features };
  const source = map.getSource('inset-boxes');
  if (source) {
    source.setData(data);
    return;
  }
  if (!map.getLayer('stops')) return;
  map.addSource('inset-boxes', { type: 'geojson', data });
  map.addLayer({
    id: 'inset-boxes',
    type: 'line',
    source: 'inset-boxes',
    filter: ['==', ['geometry-type'], 'LineString'],
    paint: { 'line-color': ink(), 'line-width': 1 },
  });
  map.addLayer({
    id: 'inset-letters',
    type: 'symbol',
    source: 'inset-boxes',
    filter: ['==', ['geometry-type'], 'Point'],
    layout: {
      'text-field': ['get', 'letter'],
      'text-font': FONT,
      'text-size': 12,
      'text-anchor': 'top-left',
      'text-offset': [0.3, 0.2],
      'text-allow-overlap': true,
      'text-ignore-placement': true,
    },
    paint: { 'text-color': ink(), 'text-halo-color': paper(), 'text-halo-width': 1.5 },
  });
}

type Figure = { fig: HTMLElement; cap: HTMLElement; name: HTMLElement; div: HTMLElement };

// Empty inset figures, each a letter and a place caption over a map div
function insetFigures(container: Element, n: number): Figure[] {
  return Array.from({ length: n }, () => {
    const fig = document.createElement('figure');
    fig.className = 'route-inset';
    const cap = document.createElement('figcaption');
    const name = document.createElement('span');
    name.textContent = ' ';
    cap.append(name);
    const div = document.createElement('div');
    div.className = 'route-inset-map';
    fig.append(cap, div);
    container.append(fig);
    return { fig, cap, name, div };
  });
}

type AddVehicles = (map: MapLibre, status?: HTMLElement | null) => Drawer | null;

// An inset map per pick in its figure; onView gets each inset's index and
// view ring whenever it settles, labelsOn(map) names the route on its lines,
// addVehicles(map) draws live vehicles on it and setup(map, cap) adds its
// pointer with its caption
function buildInsets(
  L: MapLibre,
  figs: Figure[],
  data: RouteData,
  picks: Pick[],
  zoom: number,
  onView: (i: number, ring: LngLat[]) => void,
  labelsOn: (map: MapLibre) => () => void,
  addVehicles: AddVehicles,
  setup: (map: MapLibre, cap: HTMLElement) => void
): void {
  picks.forEach((pick, i) => {
    const { cap, name, div } = figs[i];
    const tag = document.createElement('span');
    tag.className = 'route-inset-letter';
    tag.textContent = letter(i);
    cap.prepend(tag);
    const map = newMap(L, div, null, {
      center: pick.center,
      zoom: Math.min(17, zoom + INSET_ZOOM),
      attributionControl: false,
    });
    const drawLabels = labelsOn(map);
    let vehicles: Drawer | null = null;
    const draw = () => {
      quietBasemap(map);
      addRouteLayers(map, data);
      drawLabels();
      vehicles?.draw();
    };
    const mapCap = document.createElement('p');
    mapCap.className = 'map-cap';
    mapCap.hidden = true;
    div.append(mapCap);
    map.once('load', () => {
      draw();
      setup(map, mapCap);
      vehicles = addVehicles(map);
      map.once('idle', () => (name.textContent = placeName(map, pick.coords) || ' '));
      onView(i, viewRing(map));
    });
    map.on('moveend', () => onView(i, viewRing(map)));
    onTheme(map, draw);
  });
}

// Insets where stops are hidden on the main map, laid out before any map is
// made, so the main map never resizes: the insets column narrows it, so
// hidden stops are found again with the column in place. Returns the picks
// with their figures and the main map's zoom
function layoutInsets(holder: Element, data: RouteData): { picks: Pick[]; figs: Figure[]; zoom: number } {
  const main = holder.querySelector<HTMLElement>('.route-map')!;
  const coords = allCoords(data);
  if (hiddenStops(fitView(coords, main.clientWidth, main.clientHeight), data).length < MIN_REVEAL) {
    return { picks: [], figs: [], zoom: 0 };
  }
  const figs = insetFigures(holder.querySelector('.route-insets')!, MAX_INSETS);
  holder.classList.add('has-insets');
  const view = fitView(coords, main.clientWidth, main.clientHeight);
  const { clientWidth: w, clientHeight: h } = figs[0].div;
  const picks = pickInsets(view, data, hiddenStops(view, data), w, h);
  for (const f of figs.slice(picks.length)) f.fig.remove();
  if (!picks.length) holder.classList.remove('has-insets');
  return { picks, figs, zoom: view.zoom };
}

/** The route map, insets and vehicles of a route card (page or accordion body). */
export async function initRouteMap(card: Element): Promise<void> {
  const holder = card.querySelector('.route-maps');
  const data: RouteData = JSON.parse(card.querySelector('.route-data')?.textContent ?? '{"lines":[]}');
  if (!holder || !data.lines.length) return;
  const L = await maplibre();
  const { picks, figs, zoom } = layoutInsets(holder, data);
  const map = newMap(L, holder.querySelector<HTMLElement>('.route-map')!, boundsOf(L, allCoords(data)));
  map.addControl(new L.NavigationControl({ showCompass: false }), 'top-right');
  // The route's name along its lines
  const named = [{ badge: (holder as HTMLElement).dataset.badge ?? '', color: data.color, text: data.text }];
  const labelLines = data.lines.map((c) => ({ r: [0], c }));
  const labelsOn = (m: MapLibre) => lineLabels(m, named, labelLines);
  const drawLabels = labelsOn(map);
  const el = holder as HTMLElement;
  const marks = cardMarks(card);
  const setup = (m: MapLibre, cap: HTMLElement | null) => {
    setCaption(m, cap);
    pointerHandlers(m, card, marks, el.dataset.title ?? '');
  };
  // The route's one vehicle poll, drawn by a drawer per map and marked in the timetables
  let addVehicles: AddVehicles = () => null;
  if (data.rt) {
    const routes = new Set(data.rt.routes);
    const trips = new Set(data.rt.trips);
    const route = { color: data.color };
    const poller = vehiclePoller(holder, data.rt.url);
    poller.add(marks);
    const routeOf = (v: Vehicle) =>
      (v.routeId != null && routes.has(v.routeId)) || (v.tripId != null && trips.has(v.tripId)) ? route : null;
    addVehicles = (m, status = null) => {
      const drawer = poller.add(
        vehicleDrawer(m, {
          routeOf,
          describe: (v) => marks.describe(v),
          hint: () => 'map.click_rows',
          pick: (vs) => marks.vehicles(vs.map((v) => v.id)),
          status,
        })
      );
      marks.addDrawer(drawer);
      return drawer;
    };
  }
  let vehicles: Drawer | null = null;
  const rings: LngLat[][] = [];
  const draw = () => {
    quietBasemap(map);
    addRouteLayers(map, data);
    drawLabels();
    if (rings.length) drawBoxes(map, rings);
    vehicles?.draw();
  };
  map.once('load', () => {
    draw();
    setup(map, holder.querySelector<HTMLElement>('.route-main .map-cap'));
    vehicles = addVehicles(map, holder.querySelector<HTMLElement>('.map-live'));
  });
  onTheme(map, draw);
  buildInsets(
    L,
    figs,
    data,
    picks,
    zoom,
    (i, ring) => {
      rings[i] = ring;
      drawBoxes(map, rings);
    },
    labelsOn,
    addVehicles,
    setup
  );
}
