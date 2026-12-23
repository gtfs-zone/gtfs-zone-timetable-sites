// A map of lines that belong to items (the globe: feeds, a feed page's system
// map: routes), drawn and handled the same on both. Hovering lines or their
// labels widens the lines and names their items in the map's caption; a label
// takes the pointer over the lines under it; a click opens the item
// when it is the only one there, else sets the spot filter until the map
// moves; once some listed item has no line in view, the view filter holds the
// items with lines in view, or below a complete zoom the items whose boxes
// overlap the view. Both filters narrow the page's list.

import { ROUTE_HIT_WIDTH } from 'gtfs-zone-web-common/map/layer-specs';
import { paper } from './basemap';
import type { Channel } from './channel';
import { onPointer, RANK_LABEL, RANK_LINE, setCaption } from './map-pointer';
import type { MapLibre } from './maplibre';
import { t } from './text';

/** Item ids, sorted; null when the filter is off. */
export type Items = string[] | null;

export const sameItems = (a: Items, b: Items): boolean =>
  a === b || (a != null && b != null && a.join('\n') === b.join('\n'));

// Line width by zoom as [zoom, px, ...]: thin at a world view, the feed
// map's former 2.5 px from z10. Casing and hover scale it
const WIDTH = [0, 0.7, 6, 1.2, 10, 2.5];
const CASING = 1.8;
const HOVER = 2;
const width = (k: number, at: (px: number) => unknown = (px) => px) => [
  'interpolate',
  ['linear'],
  ['zoom'],
  ...WIDTH.map((v, i) => (i % 2 ? at(v * k) : v)),
];
// The hover layer draws every line at no width until its feature state is set:
// a filter or layout change would lay out every tile of the source again
const HOVER_WIDTH = width(HOVER, (px) => ['case', ['boolean', ['feature-state', 'hover'], false], px, 0]);

type Props = Record<string, unknown>;

export interface LinesOptions {
  /** Id of the lines layer; the others add -casing, -hover and -hit. */
  id: string;
  /** Its features have ids, for the hover state; those with the same id have the same items. */
  source: string;
  /** The vector tiles' layer, for a vector source. */
  sourceLayer?: string;
  /** Line color, as an expression. */
  color: unknown;
  /** Paint order of the lines, higher on top, as an expression; the source's order without. */
  sortKey?: unknown;
  /** Items a line belongs to, of those shown. */
  itemsOf(props: Props): string[];
  /** Names of ids for the caption; null while not known. */
  names(ids: string[]): string[] | null;
  /** Opens one item; false when it cannot be opened. */
  open(id: string): boolean | Promise<boolean>;
  /** The list's items that have lines; null when not known. */
  listed(): Set<string> | null;
  /** Whether lines at the map's zoom are all there (tiles drop none). */
  complete(): boolean;
  /** Where lines are not complete, the listed items whose boxes overlap the view; null when not known. */
  boxed?(): string[] | null;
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
}

export interface Lines {
  /** Adds the layers to the map's style, after the source. */
  draw(): void;
  /** Filters the lines, null for all. */
  setFilter(filter: unknown): void;
}

export function linesMap(map: MapLibre, o: LinesOptions): Lines {
  const casing = `${o.id}-casing`;
  const hover = `${o.id}-hover`;
  const hit = `${o.id}-hit`;
  let filter: unknown = null;
  // Items hovered through labels and through lines; labels win
  let hovered: string[] = [];
  let labelHovered: string[] = [];
  let lineHovered: string[] = [];
  // Feature ids drawn wide
  let wide = new Set<number>();
  // Feature ids of the lines in view by item; undefined when it may have changed
  let inView: Map<string, Set<number>> | undefined;
  // Whether the view filter is set from what is in view
  let settled = false;
  const changed = () => {
    inView = undefined;
    settled = false;
  };

  // Reads every line in view, so only once until the map changes
  const linesInView = () => {
    if (inView) return inView;
    inView = new Map();
    for (const f of map.queryRenderedFeatures({ layers: [hit] }) as { id: number; properties: Props }[]) {
      for (const item of o.itemsOf(f.properties)) {
        const ids = inView.get(item);
        if (ids) ids.add(f.id);
        else inView.set(item, new Set([f.id]));
      }
    }
    return inView;
  };

  // Only lines in view: an item can have tens of thousands of others
  const setHover = () => {
    if (!map.getLayer(hover)) return;
    const next = new Set(hovered.flatMap((item) => [...(linesInView().get(item) ?? [])]));
    const set = (id: number, on: boolean) =>
      map.setFeatureState(
        { source: o.source, ...(o.sourceLayer && { sourceLayer: o.sourceLayer }), id },
        { hover: on }
      );
    for (const id of wide) if (!next.has(id)) set(id, false);
    for (const id of next) if (!wide.has(id)) set(id, true);
    wide = next;
  };

  const draw = () => {
    // A new style's source has no feature states
    wide = new Set();
    changed();
    const layer = {
      source: o.source,
      ...(o.sourceLayer && { 'source-layer': o.sourceLayer }),
      type: 'line',
      ...(filter != null && { filter }),
    };
    const sort = o.sortKey != null && { 'line-sort-key': o.sortKey };
    const layout = { 'line-cap': 'round', 'line-join': 'round', ...sort };
    map.addLayer({ ...layer, id: casing, layout, paint: { 'line-color': paper(), 'line-width': width(CASING) } });
    map.addLayer({ ...layer, id: o.id, layout, paint: { 'line-color': o.color, 'line-width': width(1) } });
    map.addLayer({
      ...layer,
      id: hover,
      layout,
      paint: { 'line-color': o.color, 'line-width': HOVER_WIDTH },
    });
    map.addLayer({
      ...layer,
      id: hit,
      layout: { ...sort },
      paint: { 'line-color': 'transparent', 'line-width': ROUTE_HIT_WIDTH, 'line-opacity': 0 },
    });
    setHover();
  };

  const setFilter = (next: unknown) => {
    filter = next;
    changed();
    for (const id of [casing, o.id, hover, hit]) {
      if (map.getLayer(id)) map.setFilter(id, filter);
    }
    setHover();
  };

  // Topmost line's items first, as queryRenderedFeatures gives them
  const itemsAt = (features: { properties: Props }[]): string[] =>
    [...new Set(features.flatMap((f) => o.itemsOf(f.properties)))];
  // Items with lines in the whole view
  const inViewItems = (): string[] =>
    map.getLayer(hit) ? [...linesInView().keys()].sort() : [];
  // Items of the lines, or of the labels, under point
  const linesAt = (point: unknown): string[] =>
    map.getLayer(hit) ? itemsAt(map.queryRenderedFeatures(point, { layers: [hit] })) : [];
  const labelsAt = (point: unknown): string[] =>
    o.labels && map.getLayer(o.labels) ? itemsAt(map.queryRenderedFeatures(point, { layers: [o.labels] })) : [];

  const pick = async (ids: string[]) => {
    if (ids.length === 1 && (await o.open(ids[0]))) return;
    o.spot.set([...ids].sort());
  };
  setCaption(map, o.cap);
  // Hovered lines widen; their items are named once their names are known
  const hoverOn = (ids: string[]) => {
    const next = labelHovered.length ? labelHovered : lineHovered;
    if (next.join('\n') !== hovered.join('\n')) {
      hovered = next;
      setHover();
    }
    if (!ids.length) return null;
    const names = o.names(ids);
    if (!names) return { names: [], notes: [] };
    return { names, more: o.text.more, notes: [t(names.length === 1 ? o.text.clickOpen : o.text.clickList)] };
  };
  const clickOn = (ids: string[]) => {
    if (!ids.length) return false;
    void pick(ids);
    return true;
  };
  onPointer(map, {
    rank: RANK_LABEL,
    hover(point) {
      labelHovered = point ? labelsAt(point) : [];
      return hoverOn(labelHovered);
    },
    click: (point) => clickOn(labelsAt(point)),
  });
  onPointer(map, {
    rank: RANK_LINE,
    hover(point) {
      lineHovered = point ? linesAt(point) : [];
      return hoverOn(lineHovered);
    },
    click: (point) => clickOn(linesAt(point)),
    miss: () => o.spot.set(null),
  });
  map.on('movestart', () => o.spot.set(null));

  // The view filter is on once some listed item has no line in view: by the
  // rendered lines where the lines at this zoom are all there, else by boxes
  const viewItems = (): Items => {
    if (!map.getLayer(hit)) return null;
    const ids = o.complete() ? inViewItems() : (o.boxed?.() ?? null);
    if (!ids) return null;
    const shown = new Set(ids);
    const listed = o.listed();
    if (listed && [...listed].every((id) => shown.has(id))) return null;
    return ids.sort();
  };
  // After moves, tile loads and filter changes, not after a hover's repaint
  map.on('move', changed);
  map.on('sourcedata', (e: { sourceId?: string }) => {
    if (e.sourceId === o.source) changed();
  });
  map.on('idle', () => {
    if (settled) return;
    // While the list is not known, asked again at the next idle
    settled = o.listed() != null;
    if (hovered.length) setHover();
    o.view.set(viewItems());
  });

  return { draw, setFilter };
}
