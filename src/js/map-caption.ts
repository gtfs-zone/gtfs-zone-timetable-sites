// The hover caption and hit width shared by every map of route lines: the root
// globe (globe-pointer.ts, bundled into root.js) and a site's system map
// (templates/map.js, which imports the map-caption.js bundle of this module).
// A change here shows on both. The caption's look is `.map-cap` in input.css.

import type { MapLibre } from './maplibre';

/** Width in px of a line's invisible hit layer, at any zoom. */
export { ROUTE_HIT_WIDTH } from 'gtfs-zone-web-common/map/layer-specs';

// Names in the caption before "+n more"
const CAPTION_NAMES = 5;

export interface CaptionText {
  /** "+n more", for the names past CAPTION_NAMES. */
  more: (n: number) => string;
  /** What a click does over one line's name. */
  one: string;
  /** What a click does over several names. */
  many: string;
}

function span(className: string, text: string): HTMLSpanElement {
  const node = document.createElement('span');
  node.className = className;
  node.textContent = text;
  return node;
}

// The names a caption shows, so a move over the same lines leaves it alone
const shown = new WeakMap<HTMLElement, string>();

/** Shows names in cap, then what a click does; hides cap with none. */
export function showCaption(cap: HTMLElement | null, names: string[], text: CaptionText): void {
  if (!cap) return;
  const key = names.join('\n');
  if (shown.get(cap) === key) return;
  shown.set(cap, key);
  cap.hidden = !names.length;
  if (!names.length) return;
  const rest = names.length - CAPTION_NAMES;
  cap.replaceChildren(
    ...names.slice(0, rest > 1 ? CAPTION_NAMES : undefined).map((n) => span('map-cap-name', n)),
    ...(rest > 1 ? [span('map-cap-note', text.more(rest))] : []),
    span('map-cap-note', names.length === 1 ? text.one : text.many)
  );
}

/**
 * Calls hover with the pointer's point at most once a frame while it moves
 * over the map, and with null when it leaves.
 */
export function trackHover(map: MapLibre, hover: (point: { x: number; y: number } | null) => void): void {
  let frame = 0;
  map.on('mousemove', (e: { point: { x: number; y: number } }) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => hover(e.point));
  });
  map.on('mouseout', () => {
    cancelAnimationFrame(frame);
    hover(null);
  });
}
