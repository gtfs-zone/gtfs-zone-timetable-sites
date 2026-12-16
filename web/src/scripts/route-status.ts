// Sets each route section's badge from today: ended once its service has
// ended, starts when its service is later, expiring within EXPIRING_DAYS of
// its end.
import { EXPIRING_DAYS } from './status';

export type RouteState = '' | 'ended' | 'starts' | 'expiring';

const DAY_MS = 86_400_000;

function dayNumber(date: Date): number {
  return Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY_MS;
}

const isoDay = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / DAY_MS;

export function routeState(start: string, end: string, today: Date): RouteState {
  const now = dayNumber(today);
  if (isoDay(end) < now) return 'ended';
  if (isoDay(start) > now) return 'starts';
  return isoDay(end) - now < EXPIRING_DAYS ? 'expiring' : '';
}

export interface RouteStateText {
  locale: string;
  /** With `{date}`. */
  ended: string;
  starts: string;
  expiring: string;
}

const BADGES: Record<Exclude<RouteState, ''>, string> = {
  ended: 'badge-error',
  starts: 'badge-info',
  expiring: 'badge-warning',
};

export function markRoutes(root: ParentNode, text: RouteStateText, today: Date): void {
  const format = new Intl.DateTimeFormat(text.locale, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' });
  for (const section of root.querySelectorAll<HTMLElement>('.route[data-start][data-end]')) {
    const { start, end } = section.dataset;
    const state = routeState(start!, end!, today);
    const badge = section.querySelector<HTMLElement>('.route-state');
    if (!state || !badge) continue;
    const date = format.format(new Date(`${state === 'starts' ? start : end}T00:00:00Z`));
    badge.classList.add(BADGES[state]);
    badge.textContent = text[state].replace('{date}', date);
    badge.hidden = false;
  }
}

const data = typeof document === 'undefined' ? null : document.getElementById('route-state-text');
if (data) {
  markRoutes(document, JSON.parse(data.textContent!) as RouteStateText, new Date());
}
