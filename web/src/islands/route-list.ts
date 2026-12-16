// A feed page's route list, narrowed to the system map's spot or view: only
// those routes' items (`[data-route-key]`) show, a `.route-group` with none
// left hides, and the `.route-filter` bar gives a status line and a clear
// control for the spot.

import type { Channel } from './channel';
import type { Items } from './lines-map';
import { t } from './text';

export function narrowRoutes(spot: Channel<Items>, view: Channel<Items>, keyOf: (id: string) => string): void {
  const bar = document.querySelector<HTMLElement>('.route-filter');
  const status = bar?.querySelector<HTMLElement>('.route-filter-status');
  const clear = bar?.querySelector<HTMLButtonElement>('.route-filter-clear');
  const items = [...document.querySelectorAll<HTMLElement>('[data-route-key]')];
  const groups = [...document.querySelectorAll<HTMLElement>('.route-group')];
  const update = () => {
    const near = spot.get() ?? view.get();
    const keep = near && new Set(near.map(keyOf));
    for (const item of items) item.hidden = keep != null && !keep.has(item.dataset.routeKey!);
    for (const group of groups) {
      const own = group.querySelectorAll<HTMLElement>('[data-route-key]');
      group.hidden = own.length > 0 && [...own].every((item) => item.hidden);
    }
    if (!bar || !status) return;
    bar.hidden = !near;
    if (near) status.textContent = t(spot.get() ? 'map.routes_here' : 'map.routes_in_view', { count: near.length });
    if (clear) clear.hidden = !spot.get();
  };
  spot.on(update);
  view.on(update);
  clear?.addEventListener('click', () => spot.set(null));
}
