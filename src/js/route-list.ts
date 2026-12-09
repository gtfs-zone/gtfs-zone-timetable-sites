// A feed page's route list, narrowed to the system map's spot or view: only
// those routes' items show, with a status line, and a clear control for the
// spot.

import type { Channel } from './channel';
import type { Items } from './lines-map';
import { t } from './text';

export function narrowRoutes(spot: Channel<Items>, view: Channel<Items>, slugOf: (id: string) => string): void {
  const bar = document.querySelector<HTMLElement>('.route-filter');
  const status = bar?.querySelector<HTMLElement>('.route-filter-status');
  const clear = bar?.querySelector<HTMLButtonElement>('.route-filter-clear');
  const groups = [...document.querySelectorAll<HTMLElement>('.route-group')];
  const update = () => {
    const near = spot.get() ?? view.get();
    const keep = near && new Set(near.map((id) => `r-${slugOf(id)}`));
    for (const group of groups) {
      let any = false;
      for (const li of group.querySelectorAll('li')) {
        const id = li.querySelector('details.route-item')?.id;
        li.hidden = keep != null && !(id && keep.has(id));
        any ||= !li.hidden;
      }
      group.hidden = !any;
    }
    if (!bar || !status) return;
    bar.hidden = !near;
    if (near) status.textContent = t(spot.get() ? 'map.routes_here' : 'map.routes_in_view', { n: near.length });
    if (clear) clear.hidden = !spot.get();
  };
  spot.on(update);
  view.on(update);
  clear?.addEventListener('click', () => spot.set(null));
}
