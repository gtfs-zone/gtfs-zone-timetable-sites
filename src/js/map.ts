// The site pages' script, bundled into templates/map.js by `pnpm run
// build:js`: route maps, the system map, the route accordion and live times.

import { initFieldTooltipPortal } from 'gtfs-zone-web-common/util/tooltip-position';
import { initLiveTimes, openHashDay } from './live-times';
import { initRouteMap } from './route-map';
import { initSystemMap } from './system-map';
import { t, whenNear } from './text';

/* Route accordion on the site's index */

async function loadRoute(details: HTMLDetailsElement): Promise<void> {
  const body = details.querySelector<HTMLElement>('.route-body');
  if (!body || body.dataset.loaded) return;
  body.dataset.loaded = '1';
  try {
    const res = await fetch(body.dataset.src!);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    const content = doc.querySelector('[data-route-body]');
    if (!content) throw new Error('no route body');
    body.querySelector('.route-loading')?.remove();
    // Links in the route page are relative to it
    const base = new URL(body.dataset.src!, location.href);
    for (const a of content.querySelectorAll<HTMLAnchorElement>('a[href]')) {
      a.href = new URL(a.getAttribute('href')!, base).href;
    }
    for (const el of content.querySelectorAll<HTMLElement>('.rt-data')) {
      el.dataset.src = new URL(el.dataset.src!, base).href;
    }
    // Above the route-page button, which stays last
    const open = body.querySelector('.route-open');
    if (open) open.before(...content.childNodes);
    else body.append(...content.childNodes);
    if (body.querySelector('.route-data')) void initRouteMap(body);
    if (body.querySelector('.rt-data')) initLiveTimes(body);
    body.dispatchEvent(new Event('route-loaded'));
  } catch (err) {
    console.warn('route', err);
    const p = body.querySelector('.route-loading');
    if (p) {
      p.textContent = t('index.load_error');
      p.classList.remove('route-skeleton', 'skeleton');
    }
  }
}

function openFromHash(): void {
  const m = /^#r-(.+)$/.exec(location.hash);
  if (!m) return;
  const details = document.getElementById(`r-${decodeURIComponent(m[1])}`) as HTMLDetailsElement | null;
  if (!details) return;
  details.open = true;
  details.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

for (const details of document.querySelectorAll<HTMLDetailsElement>('details.route-item')) {
  details.addEventListener('toggle', () => details.open && void loadRoute(details));
}
addEventListener('hashchange', openFromHash);
addEventListener('hashchange', openHashDay);
openFromHash();

/* Start */

initFieldTooltipPortal();
for (const card of document.querySelectorAll('[data-route-body]')) {
  const holder = card.querySelector('.route-maps');
  if (holder) whenNear(holder, () => void initRouteMap(card));
  if (card.querySelector('.rt-data')) initLiveTimes(card);
}
const system = document.querySelector<HTMLElement>('.system');
if (system) whenNear(system, () => void initSystemMap(system, openFromHash));
