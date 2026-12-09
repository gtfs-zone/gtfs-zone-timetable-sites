// A map of lines that belong to items (the globe: feeds, a feed page's system
// map: routes), drawn and handled the same on both. Hovering lines or their
// labels widens the lines and names their items in the map's caption; a click opens the item
// when it is the only one there, else sets the spot filter until the map
// moves; once some listed item has no line in view, the view filter holds the
// items with lines in view. Both filters narrow the page's list.

import { ROUTE_HIT_WIDTH } from 'gtfs-zone-web-common/map/layer-specs';
import { paper } from './basemap';
import type { Channel } from './channel';
import { onClick, RANK_LINE } from './map-click';
import type { MapLibre } from './maplibre';
import { t } from './text';

/** Item ids, sorted; null when the filter is off. */
export type Items = string[] | null;

export const sameItems = (a: Items, b: Items): boolean =>
  a === b || (a != null && b != null && a.join('\n') === b.join('\n'));

// Item names in the caption before "+n more"
const CAPTION_NAMES = 5;
// Line width by zoom as [zoom, px, ...]: thin at a world view, the feed
// map's former 2.5 px from z10. Casing and hover scale it
const WIDTH = [0, 0.7, 6, 1.2, 10, 2.5];
const CASING = 1.8;
const HOVER = 2;
const width = (k: number) => [
  'interpolate',
  ['linear'],
  ['zoom'],
  ...WIDTH.map((v, i) => (i % 2 ? v * k : v)),
];

type Props = Record<string, unknown>;

export interface LinesOptions {
  /** Id of the lines layer; the others add -casing, -hover and -hit. */
  id: string;
  source: string;
  /** The vector tiles' layer, for a vector source. */
  sourceLayer?: string;
  /** Line color, as an expression. */
  color: unknown;
  /** Items a line belongs to, of those shown. */
  itemsOf(props: Props): string[];
  /** A filter matching the lines of any of ids. */
  match(ids: string[]): unknown;
  /** Names of ids for the caption; null while not known. */
  names(ids: string[]): string[] | null;
  /** Opens one item; false when it cannot be opened. */
  open(id: string): boolean | Promise<boolean>;
  /** The list's items that have lines; null when not known. */
  listed(): Set<string> | null;
  /** Whether lines at the map's zoom are all there (tiles drop none). */
  complete(): boolean;
  /** The map's caption, over its top left. */
  cap: HTMLElement | null;
  /** Caption keys: "+n more", and what a click on one item and on several does. */
  text: { more: string; clickOpen: string; clickList: string };
  /** Items at the clicked spot. */
  spot: Channel<Items>;
  /** Items with lines in view. */
  view: Channel<Items>;
  /** A label layer over the lines, hovered and clicked as they are. */
  labels?: string;
  /** Other layers whose features take the pointer. */
  pointer?: string[];
}

export interface Lines {
  /** Adds the layers to the map's style, after the source. */
  draw(): void;
  /** Filters the lines, null for all. */
  setFilter(filter: unknown): void;
}

function span(className: string, text: string): HTMLSpanElement {
  const node = document.createElement('span');
  node.className = className;
  node.textContent = text;
  return node;
}

const both = (a: unknown, b: unknown): unknown => (a == null ? b : ['all', a, b]);

export function linesMap(L: MapLibre, map: MapLibre, o: LinesOptions): Lines {
  const casing = `${o.id}-casing`;
  const hover = `${o.id}-hover`;
  const hit = `${o.id}-hit`;
  let filter: unknown = null;
  let hovered: string[] = [];

  const setHover = () => {
    if (!map.getLayer(hover)) return;
    map.setLayoutProperty(hover, 'visibility', hovered.length ? 'visible' : 'none');
    if (hovered.length) map.setFilter(hover, both(filter, o.match(hovered)));
  };

  const draw = () => {
    const layer = {
      source: o.source,
      ...(o.sourceLayer && { 'source-layer': o.sourceLayer }),
      type: 'line',
      ...(filter != null && { filter }),
    };
    const layout = { 'line-cap': 'round', 'line-join': 'round' };
    map.addLayer({ ...layer, id: casing, layout, paint: { 'line-color': paper(), 'line-width': width(CASING) } });
    map.addLayer({ ...layer, id: o.id, layout, paint: { 'line-color': o.color, 'line-width': width(1) } });
    map.addLayer({
      ...layer,
      id: hover,
      layout: { ...layout, visibility: 'none' },
      paint: { 'line-color': o.color, 'line-width': width(HOVER) },
    });
    map.addLayer({
      ...layer,
      id: hit,
      paint: { 'line-color': 'transparent', 'line-width': ROUTE_HIT_WIDTH, 'line-opacity': 0 },
    });
    setHover();
  };

  const setFilter = (next: unknown) => {
    filter = next;
    for (const id of [casing, o.id, hit]) {
      if (map.getLayer(id)) map.setFilter(id, filter);
    }
    setHover();
  };

  const itemsAt = (features: { properties: Props }[]): string[] =>
    [...new Set(features.flatMap((f) => o.itemsOf(f.properties)))].sort();
  // Items under point (lines and labels), or with lines in the whole view without one
  const at = (point?: unknown): string[] => {
    if (!map.getLayer(hit)) return [];
    if (point == null) return itemsAt(map.queryRenderedFeatures({ layers: [hit] }));
    const layers = o.labels && map.getLayer(o.labels) ? [hit, o.labels] : [hit];
    return itemsAt(map.queryRenderedFeatures(point, { layers }));
  };

  // The caption: the items' names, then what a click does
  let captioned = '';
  const caption = (ids: string[]) => {
    const names = ids.length ? o.names(ids) : [];
    // Before names are known, nothing is shown and the next move tries again
    const key = names ? ids.join('\n') : '';
    if (!o.cap || (key && key === captioned)) return;
    captioned = key;
    if (!names?.length) {
      o.cap.hidden = true;
      return;
    }
    const rest = names.length - CAPTION_NAMES;
    const note = 'block font-normal text-base-content/70';
    o.cap.replaceChildren(
      ...names.slice(0, rest > 1 ? CAPTION_NAMES : undefined).map((n) => span('block', n)),
      ...(rest > 1 ? [span(note, t(o.text.more, { n: rest }))] : []),
      span(note, t(names.length === 1 ? o.text.clickOpen : o.text.clickList))
    );
    o.cap.hidden = false;
  };

  // Hover, one hit test per frame
  let frame = 0;
  const pointAt = (point: { x: number; y: number }) => {
    const ids = at(point);
    const other = (o.pointer ?? []).filter((id) => map.getLayer(id));
    const onOther = other.length > 0 && map.queryRenderedFeatures(point, { layers: other }).length > 0;
    map.getCanvas().style.cursor = ids.length || onOther ? 'pointer' : '';
    if (ids.join('\n') !== hovered.join('\n')) {
      hovered = ids;
      setHover();
    }
    caption(ids);
  };
  map.on('mousemove', (e: { point: { x: number; y: number } }) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => pointAt(e.point));
  });
  map.on('mouseout', () => {
    cancelAnimationFrame(frame);
    hovered = [];
    setHover();
    caption([]);
  });

  const pick = async (ids: string[]) => {
    if (ids.length === 1 && (await o.open(ids[0]))) return;
    o.spot.set(ids);
  };
  onClick(L, map, RANK_LINE, (e) => {
    const ids = at(e.point);
    if (!ids.length) {
      o.spot.set(null);
      return null;
    }
    void pick(ids);
    return true;
  });
  map.on('movestart', () => o.spot.set(null));

  // The view filter is on once some listed item has no line in view, where
  // the lines at this zoom are all there
  const inView = (): Items => {
    if (!o.complete() || !map.getLayer(hit)) return null;
    const ids = at();
    const shown = new Set(ids);
    const listed = o.listed();
    if (listed && [...listed].every((id) => shown.has(id))) return null;
    return ids;
  };
  // After moves, tile loads and filter changes
  map.on('idle', () => o.view.set(inView()));

  return { draw, setFilter };
}
