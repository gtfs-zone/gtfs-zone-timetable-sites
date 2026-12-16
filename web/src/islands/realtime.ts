// GTFS Realtime feeds: the decoder from jsdelivr, polling while shown, and
// "updated ... ago" lines.

import { LANG, t } from './text';

const RT_LIB = 'https://cdn.jsdelivr.net/npm/gtfs-realtime-bindings@2.2.0/+esm';
// Same CORS proxy as rt-viewer; most feeds send no CORS headers
const PROXY = 'https://cors.gtfs.zone/';
// rt.gtfs.zone sends its own CORS headers
const viaProxy = (url: string) => (new URL(url).hostname === 'rt.gtfs.zone' ? url : PROXY + url);
const POLL_MS = 30_000;

// The decoder's transit_realtime namespace, typed loosely: it is not bundled.
export type Realtime = any;
let rtLib: Promise<Realtime> | undefined;
export const rt = (): Promise<Realtime> =>
  (rtLib ??= import(RT_LIB).then((m) => (m.default ?? m).transit_realtime));

/** A protobuf long as a number; null when unset. */
export function num(v: unknown): number | null {
  if (v == null) return null;
  if (typeof v === 'number') return v;
  const long = v as { toNumber?: () => number };
  return typeof long.toNumber === 'function' ? long.toNumber() : Number(v);
}

/** The decoded FeedMessage at url. */
export async function fetchFeed(url: string): Promise<Realtime> {
  const { FeedMessage } = await rt();
  const res = await fetch(viaProxy(url), { cache: 'no-store' });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return FeedMessage.decode(new Uint8Array(await res.arrayBuffer()));
}

/** Calls fn every POLL_MS while el is on screen and the tab is visible. */
export function pollWhileShown(el: Element, fn: () => Promise<void>): void {
  let visible = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let running = false;
  async function tick() {
    clearTimeout(timer);
    if (!visible || document.hidden || running) return;
    running = true;
    try {
      await fn();
    } catch (err) {
      console.warn('realtime', err);
    }
    running = false;
    timer = setTimeout(tick, POLL_MS);
  }
  new IntersectionObserver((entries) => {
    visible = entries.some((e) => e.isIntersecting);
    void tick();
  }).observe(el);
  document.addEventListener('visibilitychange', () => void tick());
}

// Status lines say how long ago their feed was updated, rewritten every second
const statuses = new Set<HTMLElement>();
const ago = new Intl.RelativeTimeFormat(LANG, { numeric: 'auto' });
function agoText(seconds: number): string {
  if (seconds < 60) return ago.format(-Math.max(0, Math.round(seconds)), 'second');
  if (seconds < 3600) return ago.format(-Math.floor(seconds / 60), 'minute');
  return ago.format(-Math.floor(seconds / 3600), 'hour');
}

/** Writes a status line from its data-n vehicles and data-ts feed time. */
export function showStatus(el: HTMLElement): void {
  const live = t('map.live', { count: +el.dataset.n! });
  el.textContent = t('map.updated', { live, ago: agoText(Date.now() / 1000 - +el.dataset.ts!) });
}

/** Keeps a status line's "ago" current. */
export function trackStatus(el: HTMLElement): void {
  statuses.add(el);
}

/** A vehicle's "Position ... ago" line for its position time ts. */
export const agoLine = (ts: number): string => t('map.position_ago', { ago: agoText(Date.now() / 1000 - ts) });

/** Writes a "Position ... ago" line from its data-ts. */
export function showAgo(el: HTMLElement): void {
  el.textContent = agoLine(+el.dataset.ts!);
}

setInterval(() => {
  for (const el of statuses) if (!el.hidden) showStatus(el);
  for (const el of document.querySelectorAll<HTMLElement>('.vehicle-ago')) showAgo(el);
}, 1000);
