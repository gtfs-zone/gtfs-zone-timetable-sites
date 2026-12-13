// Sets each available feed row's status from today: expired once its service
// has ended, stale when its last update failed, expiring within
// EXPIRING_DAYS of its end, else ok.

export const EXPIRING_DAYS = 14;

export type Status = 'ok' | 'expiring' | 'stale' | 'expired';

const DAY_MS = 86_400_000;

/** Today as a UTC day number, from the browser's local date. */
function dayNumber(date: Date): number {
  return Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY_MS;
}

export function siteStatus(end: string, outcome: string | undefined, today: Date): Status {
  const daysLeft = Date.parse(`${end}T00:00:00Z`) / DAY_MS - dayNumber(today);
  if (daysLeft < 0) return 'expired';
  if (outcome && outcome !== 'ok') return 'stale';
  return daysLeft < EXPIRING_DAYS ? 'expiring' : 'ok';
}

const DOTS: Record<Status, string> = {
  ok: 'bg-success',
  expiring: 'bg-warning',
  stale: 'bg-warning',
  expired: 'bg-error',
};
const BADGES: Record<Status, string> = {
  ok: '',
  expiring: 'badge-warning',
  stale: 'badge-warning',
  expired: 'badge-error',
};

export function markRows(root: ParentNode, labels: Record<Status, string>, today: Date): void {
  for (const row of root.querySelectorAll<HTMLElement>('.feed-row[data-end]')) {
    const status = siteStatus(row.dataset.end!, row.dataset.outcome, today);
    const dot = row.querySelector<HTMLElement>('.status-dot');
    if (dot) {
      dot.classList.remove('bg-base-content/20');
      dot.classList.add(DOTS[status]);
      dot.title = labels[status];
      dot.firstElementChild!.textContent = labels[status];
    }
    const badge = row.querySelector<HTMLElement>('.status-badge');
    if (badge && BADGES[status]) {
      badge.classList.add(BADGES[status]);
      badge.textContent = labels[status];
      badge.hidden = false;
    }
  }
}

const labels = typeof document === 'undefined' ? null : document.getElementById('status-text');
if (labels) {
  markRows(document, JSON.parse(labels.textContent!) as Record<Status, string>, new Date());
}
