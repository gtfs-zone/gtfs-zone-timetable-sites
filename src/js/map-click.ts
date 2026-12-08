// Clicks on a map: one handler and one popup per map, tried by rank.

import type { MapLibre } from './maplibre';

export const RANK_VEHICLE = 0;
export const RANK_STOP = 1;
export const RANK_LINE = 2;

/** What a click handler found: a popup's place and content, or true to take
 * the click without a popup. */
export type Hit =
  | true
  | {
      at: unknown;
      content: Node;
      options?: Record<string, unknown>;
      opened?: (popup: MapLibre) => void;
    };
type Handler = (e: MapLibre) => Hit | null;

const clickers = new WeakMap<object, { handlers: { rank: number; handle: Handler }[]; popup: MapLibre }>();

/**
 * Adds handle(e) to the map's click handlers, tried by rank (lowest first):
 * the first returning a hit takes the click, and one with content shows it in
 * the map's single popup (and passes the popup to hit.opened).
 */
export function onClick(L: MapLibre, map: MapLibre, rank: number, handle: Handler): void {
  let c = clickers.get(map);
  if (!c) {
    const own = { handlers: [] as { rank: number; handle: Handler }[], popup: null as MapLibre };
    c = own;
    clickers.set(map, own);
    map.on('click', (e: MapLibre) => {
      own.popup?.remove();
      own.popup = null;
      for (const { handle } of own.handlers) {
        const hit = handle(e);
        if (!hit) continue;
        if (hit !== true) {
          own.popup = new L.Popup({ offset: 10, maxWidth: '18rem', ...hit.options })
            .setLngLat(hit.at)
            .setDOMContent(hit.content)
            .addTo(map);
          hit.opened?.(own.popup);
        }
        return;
      }
    });
  }
  c.handlers.push({ rank, handle });
  c.handlers.sort((a, b) => a.rank - b.rank);
}

export const closePopup = (map: MapLibre): void => clickers.get(map)?.popup?.remove();

/** Features of layers within pad pixels of point; none while a new basemap style loads. */
export function hits(
  map: MapLibre,
  point: { x: number; y: number },
  layers: string[],
  pad = 6
): MapLibre[] {
  if (!layers.every((id) => map.getLayer(id))) return [];
  return map.queryRenderedFeatures(
    [
      [point.x - pad, point.y - pad],
      [point.x + pad, point.y + pad],
    ],
    { layers }
  );
}

/** Highlights timetable rows or cells for 2 s. */
export function flash(els: Element[]): void {
  for (const el of els) el.classList.add('hl');
  setTimeout(() => els.forEach((el) => el.classList.remove('hl')), 2000);
}

/** A popup link that runs fn and closes the popup. */
export function popupLink(map: MapLibre, text: string, fn: () => void): HTMLParagraphElement {
  const p = document.createElement('p');
  const a = document.createElement('a');
  a.className = 'link';
  a.href = '#';
  a.textContent = text;
  a.addEventListener('click', (e) => {
    e.preventDefault();
    closePopup(map);
    fn();
  });
  p.append(a);
  return p;
}
