// The pointer on a map: hovers and clicks go to its handlers by rank
// (vehicles, stops, labels, lines), the first that finds something takes it. What is
// hovered is named in the map's caption; there are no popups.

import type { MapLibre } from './maplibre';
import { t } from './text';

// Top of the map first, as the layers are drawn; stops over labels as in the
// GTFS editor (its interaction-handler.ts)
export const RANK_VEHICLE = 0;
export const RANK_STOP = 1;
export const RANK_LABEL = 2;
export const RANK_LINE = 3;

type Point = { x: number; y: number };

/** A caption: item names (past CAPTION_NAMES, "+n more" by the more key), then notes. */
export interface Caption {
  names: string[];
  more?: string;
  notes: string[];
}

export interface Handler {
  rank: number;
  /** Hovers point and gives what is there, or null; null clears the hover. */
  hover(point: Point | null): Caption | null;
  /** Takes a click at point; false when nothing is there. */
  click(point: Point): boolean;
  /** A click no handler took. */
  miss?(): void;
}

// Item names in the caption before "+n more"
const CAPTION_NAMES = 5;

type Pointer = { handlers: Handler[]; cap: HTMLElement | null; shown: string };
const pointers = new WeakMap<object, Pointer>();

function span(className: string, text: string): HTMLSpanElement {
  const node = document.createElement('span');
  node.className = className;
  node.textContent = text;
  return node;
}

function showCaption(p: Pointer, c: Caption | null): void {
  if (!p.cap) return;
  const key = c ? JSON.stringify(c) : '';
  if (key === p.shown) return;
  p.shown = key;
  if (!c || (!c.names.length && !c.notes.length)) {
    p.cap.hidden = true;
    return;
  }
  const rest = c.names.length - CAPTION_NAMES;
  const many = rest > 1 && c.more;
  const note = 'block font-normal text-base-content/70';
  p.cap.replaceChildren(
    ...c.names.slice(0, many ? CAPTION_NAMES : undefined).map((n) => span('block', n)),
    ...(many ? [span(note, t(c.more!, { count: rest }))] : []),
    ...c.notes.map((n) => span(note, n))
  );
  p.cap.hidden = false;
}

function pointerOf(map: MapLibre): Pointer {
  let p = pointers.get(map);
  if (p) return p;
  const own: Pointer = { handlers: [], cap: null, shown: '' };
  pointers.set(map, own);
  // One hit test per frame
  let frame = 0;
  const hover = (point: Point | null) => {
    let found: Caption | null = null;
    for (const h of own.handlers) {
      if (found) h.hover(null);
      else found = h.hover(point);
    }
    map.getCanvas().style.cursor = found ? 'pointer' : '';
    showCaption(own, found);
  };
  map.on('mousemove', (e: { point: Point }) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => hover(e.point));
  });
  map.on('mouseout', () => {
    cancelAnimationFrame(frame);
    hover(null);
  });
  map.on('click', (e: { point: Point }) => {
    for (const h of own.handlers) if (h.click(e.point)) return;
    for (const h of own.handlers) h.miss?.();
  });
  return own;
}

/** Adds a handler to the map's pointer, tried by rank (lowest first). */
export function onPointer(map: MapLibre, handler: Handler): void {
  const p = pointerOf(map);
  p.handlers.push(handler);
  p.handlers.sort((a, b) => a.rank - b.rank);
}

/** Sets the element the map's caption is written to. */
export function setCaption(map: MapLibre, cap: HTMLElement | null): void {
  pointerOf(map).cap = cap;
}

/** Features of the shown layers within pad pixels of point. */
export function hits(
  map: MapLibre,
  point: { x: number; y: number },
  layers: string[],
  pad = 6
): MapLibre[] {
  const shown = layers.filter((id) => map.getLayer(id));
  if (!shown.length) return [];
  return map.queryRenderedFeatures(
    [
      [point.x - pad, point.y - pad],
      [point.x + pad, point.y + pad],
    ],
    { layers: shown }
  );
}
