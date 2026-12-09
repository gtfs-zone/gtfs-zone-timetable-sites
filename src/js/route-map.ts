// A route's map: its lines and numbered stops, inset maps where stops crowd,
// and its live vehicles.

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
import { flash, hits, onClick, popupLink, RANK_STOP } from './map-click';
import { type MapLibre, maplibre } from './maplibre';
import { lineLabels } from './line-labels';
import { liveConfig, type LiveConfig } from './live-times';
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
  map.addLayer({
    id: 'stops',
    type: 'circle',
    source: 'route',
    filter: isStop,
    paint: { 'circle-radius': SIZE.tick, 'circle-color': DOT, 'circle-stroke-color': color, 'circle-stroke-width': 1.5 },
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

// Each stop's number and name, with a link to its timetable row
function stopPopup(map: MapLibre, card: Element, stops: StopProps[]): HTMLElement {
  const root = document.createElement('div');
  root.className = 'map-popup-stops';
  for (const props of stops) {
    const item = document.createElement('div');
    const name = document.createElement('strong');
    name.textContent = `${props.num}. ${props.name}`;
    item.append(name);
    const row = card.querySelector(`th[data-num="${props.num}"]`);
    if (row) {
      item.append(
        popupLink(map, t('map.in_timetable'), () => {
          row.scrollIntoView({ behavior: 'smooth', block: 'center' });
          flash([row.parentElement!]);
        })
      );
    }
    root.append(item);
  }
  return root;
}

function stopHandlers(L: MapLibre, map: MapLibre, card: Element): void {
  onClick(L, map, RANK_STOP, (e) => {
    const found = hits(map, e.point, ['stops'], 8);
    if (!found.length) return null;
    const stops = [
      ...new Map<number, StopProps>(found.map((f) => [f.properties.num, f.properties])).values(),
    ].sort((a, b) => a.num - b.num);
    return { at: found[0].geometry.coordinates, content: stopPopup(map, card, stops) };
  });
  map.on('mouseenter', 'stops', () => (map.getCanvas().style.cursor = 'pointer'));
  map.on('mouseleave', 'stops', () => (map.getCanvas().style.cursor = ''));
}

// A row's stop as the stop popups name it: "num. name", without the rail and notes
function rowStop(th: HTMLElement): string {
  const stop = th.querySelector('.stop')?.cloneNode(true) as HTMLElement | undefined;
  if (!stop) return '';
  for (const el of stop.querySelectorAll('.rail, small, svg')) el.remove();
  const name = (stop.textContent ?? '').trim();
  return th.dataset.num ? `${th.dataset.num}. ${name}` : name;
}

// The headsign over a table column, from the colspans of its "to" row
function columnHeadsign(table: HTMLTableElement, col: number): string {
  const cells = table.tHead?.querySelector<HTMLTableRowElement>('tr.to')?.cells;
  if (!cells) return '';
  let at = 0;
  for (const cell of [...cells].slice(1)) {
    at += cell.colSpan;
    if (col < at) return (cell.textContent ?? '').trim();
  }
  return '';
}

// A route map vehicle's popup parts from the timetables its trip runs in:
// its headsign, the name of its stop, and a link that shows its column
function vehiclePlace(map: MapLibre, card: Element, config: LiveConfig | null, v: Vehicle) {
  const tables = card.querySelectorAll<HTMLTableElement>('table.timetable');
  const trip = v.tripId;
  const i = trip && config ? config.tables.findIndex((data) => data.trips.includes(trip)) : -1;
  const table = tables[i];
  if (!trip || !config || !table?.tBodies[0]) return {};
  const data = config.tables[i];
  const col = data.trips.indexOf(trip);
  const rows = [...table.tBodies[0].rows];
  const row = v.stopId ? data.stops.indexOf(config.parents[v.stopId] ?? v.stopId) : -1;
  const headsign = columnHeadsign(table, col);
  let head: HTMLElement | null = null;
  if (headsign) {
    head = document.createElement('div');
    head.textContent = t('map.to', { headsign });
  }
  const link = popupLink(map, t('map.in_timetable'), () => {
    const cells = rows.map((r) => r.cells[col + 1]);
    (cells[row] ?? cells[0])?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    flash(cells.filter(Boolean));
  });
  return { head, stop: row >= 0 && rows[row]?.cells[0] ? rowStop(rows[row].cells[0]) : null, link };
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
// view ring whenever it settles, labelsOn(map) names the route on its lines
// and addVehicles(map) draws live vehicles on it
function buildInsets(
  L: MapLibre,
  figs: Figure[],
  card: Element,
  data: RouteData,
  picks: Pick[],
  zoom: number,
  onView: (i: number, ring: LngLat[]) => void,
  labelsOn: (map: MapLibre) => () => void,
  addVehicles: AddVehicles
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
    map.once('load', () => {
      draw();
      stopHandlers(L, map, card);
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
  // The route's one vehicle poll, drawn by a drawer per map
  let addVehicles: AddVehicles = () => null;
  if (data.rt) {
    const routes = new Set(data.rt.routes);
    const trips = new Set(data.rt.trips);
    const route = { color: data.color };
    let config: LiveConfig | null = null;
    liveConfig(card).then(
      (c) => (config = c),
      () => undefined
    );
    const poller = vehiclePoller(holder, data.rt.url);
    const routeOf = (v: Vehicle) =>
      (v.routeId != null && routes.has(v.routeId)) || (v.tripId != null && trips.has(v.tripId)) ? route : null;
    addVehicles = (m, status = null) =>
      poller.add(vehicleDrawer(L, m, routeOf, (v) => vehiclePlace(m, card, config, v), status));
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
    stopHandlers(L, map, card);
    vehicles = addVehicles(map, holder.querySelector<HTMLElement>('.map-live'));
  });
  onTheme(map, draw);
  buildInsets(
    L,
    figs,
    card,
    data,
    picks,
    zoom,
    (i, ring) => {
      rings[i] = ring;
      drawBoxes(map, rings);
    },
    labelsOn,
    addVehicles
  );
}
