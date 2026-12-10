// Marks in a route card's timetables from its maps: a picked vehicle's trip
// column, with a legend entry under its table naming the vehicle, or a picked
// stop's row. Marks stay until the next pick, a click on no map item, or the
// route closes.

import { liveConfig, type LiveConfig } from './live-times';
import { showAgo } from './realtime';
import { t } from './text';
import { type Drawer, statusLine, type Vehicle, type VehicleParts } from './vehicles';

export interface Marks {
  /** Marks the trips of these vehicles, by id, and scrolls to the first. */
  vehicles(ids: string[]): void;
  /** Marks the rows of these stops, by number, and scrolls to the first. */
  stops(nums: number[]): void;
  clear(): void;
  /** Marked stop numbers. */
  marked(): number[];
  /** A vehicle's headsign and stop from the timetables. */
  describe(v: Vehicle): VehicleParts;
  /** Takes each vehicle poll. */
  update(list: Vehicle[]): void;
  failed(): void;
  /** A map's vehicle drawer, ringing the marked vehicles. */
  addDrawer(d: Drawer): void;
  /** Runs fn when the stop marks change. */
  onStops(fn: () => void): void;
}

// A row's stop as the timetable names it: "num. name", without the rail and notes
function rowStop(th: HTMLElement): string {
  const stop = th.querySelector('.stop')?.cloneNode(true) as HTMLElement | undefined;
  if (!stop) return '';
  for (const el of stop.querySelectorAll('.rail, small, svg, details')) el.remove();
  const name = (stop.textContent ?? '').trim();
  return th.dataset.num ? `${th.dataset.num}. ${name}` : name;
}

// The head cell over a table column in each head row, from its colspans;
// only cells over that column alone
function headCells(table: HTMLTableElement, col: number): HTMLTableCellElement[] {
  const out: HTMLTableCellElement[] = [];
  for (const row of table.tHead?.rows ?? []) {
    let at = 0;
    for (const cell of [...row.cells].slice(1)) {
      if (col < at + cell.colSpan) {
        if (cell.colSpan === 1) out.push(cell);
        break;
      }
      at += cell.colSpan;
    }
  }
  return out;
}

// The headsign over a table column, from the colspans of its "to" row
function columnHeadsign(table: HTMLTableElement, col: number): string {
  const cells = table.tHead?.querySelector<HTMLTableRowElement>('tr.to')?.cells;
  if (!cells) return '';
  let at = 0;
  for (const cell of [...cells].slice(1)) {
    at += cell.colSpan;
    if (col < at) return (cell.textContent ?? '').trim();
  }
  return '';
}

// Scrolls a table's box sideways at once so cell is in its middle; at once,
// so a smooth page scroll started with it does not cancel it
function scrollAcross(cell: Element): void {
  const box = cell.closest('.overflow-x-auto');
  if (!box) return;
  const c = cell.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  box.scrollLeft += c.left - b.left - (b.width - c.width) / 2;
}

/**
 * Scrolls each timetable of a card sideways to its first trip running now,
 * once the card is loaded and live times have marked them; with page, the
 * page scrolls to the first timetable that has one, else to the first
 * timetable.
 */
export function scrollToRunning(card: Element, page: boolean): void {
  const run = () => {
    let first: Element | null = null;
    for (const table of card.querySelectorAll('table.timetable')) {
      const next = table.querySelector('td.next');
      if (!next) continue;
      first ??= table;
      scrollAcross(next);
    }
    first ??= card.querySelector('table.timetable');
    if (page) first?.closest('[data-table]')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  const el = card as HTMLElement;
  // An accordion body still loading says so with route-loaded
  if (card.querySelector('.route-loading')) {
    card.addEventListener('route-loaded', () => scrollToRunning(card, page), { once: true });
  } else if (!card.querySelector('.rt-data') || el.dataset.live) run();
  else card.addEventListener('live-times', run, { once: true });
}

const cards = new WeakMap<Element, Marks>();
// Vehicles to mark in a route body once it is loaded, by the id of its details
const pending = new Map<string, string[]>();

/** Marks the trips of these vehicles in the route opened by details id, now or once loaded. */
export function markOnOpen(id: string, ids: string[]): void {
  const body = document.getElementById(id)?.querySelector('.route-body');
  const marks = body && cards.get(body);
  pending.delete(id);
  if (marks) marks.vehicles(ids);
  else pending.set(id, ids);
}

/** The marks of a route card, made on first use. */
export function cardMarks(card: Element): Marks {
  const known = cards.get(card);
  if (known) return known;
  let config: LiveConfig | null = null;
  liveConfig(card).then(
    (c) => {
      config = c;
      render();
    },
    () => undefined
  );
  const tables = () => [...card.querySelectorAll<HTMLTableElement>('table.timetable')];
  const drawers: Drawer[] = [];
  let list: Vehicle[] = [];
  let vehicleIds: string[] = [];
  let stopNums: number[] = [];
  // Scroll to the first mark on the next render that marks something
  let scroll = false;
  const stopFns: (() => void)[] = [];
  // What a render added, removed by the next
  const tinted: Element[] = [];
  const added: Element[] = [];
  const shown: HTMLElement[] = [];

  // Each place a trip has a column: table, its live.json entry and column
  const places = (trip: string) =>
    !config
      ? []
      : config.tables.flatMap((data, i) => {
          const col = data.trips.indexOf(trip);
          const table = tables()[i];
          return col >= 0 && table?.tBodies[0] ? [{ table, data, col }] : [];
        });

  const describe = (v: Vehicle): VehicleParts => {
    const [place] = v.tripId ? places(v.tripId) : [];
    if (!place || !config) return {};
    const { table, data, col } = place;
    const row = v.stopId ? data.stops.indexOf(config.parents[v.stopId] ?? v.stopId) : -1;
    const th = row >= 0 ? table.tBodies[0].rows[row]?.cells[0] : undefined;
    const headsign = columnHeadsign(table, col);
    return { head: headsign ? t('map.to', { headsign }) : null, stop: th ? rowStop(th) : null };
  };

  // The legend list under a table, made or shown if needed
  const legendOf = (table: HTMLTableElement): HTMLElement | null => {
    const holder = table.closest('[data-table]');
    if (!holder) return null;
    let ul = holder.querySelector<HTMLElement>(':scope > ul');
    if (!ul) {
      ul = document.createElement('ul');
      ul.className = 'text-sm text-base-content/70';
      holder.append(ul);
      added.push(ul);
    } else {
      ul.hidden = false;
      shown.push(ul);
    }
    return ul;
  };

  const legendEntry = (v: Vehicle, stop: string | null): HTMLLIElement => {
    const li = document.createElement('li');
    li.className = 'trip-key';
    const swatch = document.createElement('span');
    swatch.className = 'mark-swatch';
    swatch.setAttribute('aria-hidden', 'true');
    const label = document.createElement('strong');
    label.textContent = t('map.vehicle', { label: v.label });
    li.append(swatch, label);
    if (stop) {
      const line = document.createElement('span');
      line.textContent = statusLine(v, stop);
      li.append(line);
    }
    if (v.ts) {
      const line = document.createElement('span');
      line.className = 'vehicle-ago';
      line.dataset.ts = String(v.ts);
      showAgo(line);
      li.append(line);
    }
    return li;
  };

  const unrender = () => {
    for (const el of tinted) el.classList.remove('mark');
    for (const el of added) el.remove();
    // A list shown for its entries hides again unless another entry shows
    for (const ul of shown) ul.hidden = ![...ul.children].some((li) => !(li as HTMLElement).hidden);
    tinted.length = added.length = shown.length = 0;
  };

  function render() {
    unrender();
    let first: Element | null = null;
    const tint = (els: (Element | undefined)[]) => {
      for (const el of els) {
        if (!el) continue;
        el.classList.add('mark');
        tinted.push(el);
      }
    };
    // Vehicles that left the feed lose their marks
    const live = vehicleIds.filter((id) => list.some((v) => v.id === id));
    if (list.length && live.length < vehicleIds.length) vehicleIds = live;
    for (const id of vehicleIds) {
      const v = list.find((x) => x.id === id);
      if (!v?.tripId || !config) continue;
      const parents = config.parents;
      for (const { table, data, col } of places(v.tripId)) {
        const body = [...table.tBodies[0].rows].map((r) => r.cells[col + 1]);
        tint([...headCells(table, col), ...body, ...[...table.tFoot?.rows ?? []].map((r) => r.cells[col + 1])]);
        const row = v.stopId ? data.stops.indexOf(parents[v.stopId] ?? v.stopId) : -1;
        first ??= body[row] ?? body[0] ?? null;
        const th = row >= 0 ? table.tBodies[0].rows[row]?.cells[0] : undefined;
        const li = legendEntry(v, th ? rowStop(th) : null);
        legendOf(table)?.append(li);
        added.push(li);
      }
    }
    for (const num of stopNums) {
      for (const table of tables()) {
        const th = table.querySelector(`th[data-num="${num}"]`);
        if (!th?.parentElement) continue;
        tint([...th.parentElement.children]);
        first ??= th;
      }
    }
    for (const d of drawers) d.mark(vehicleIds);
    if (scroll && first) {
      scroll = false;
      first.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    }
  }

  const set = (ids: string[], nums: number[]) => {
    vehicleIds = ids;
    stopNums = nums;
    scroll = ids.length > 0 || nums.length > 0;
    render();
    for (const fn of stopFns) fn();
  };

  const marks: Marks = {
    vehicles: (ids) => set(ids, []),
    stops: (nums) => set([], nums),
    clear: () => set([], []),
    marked: () => stopNums,
    describe,
    update(next) {
      list = next;
      render();
    },
    failed: () => undefined,
    addDrawer(d) {
      drawers.push(d);
      d.mark(vehicleIds);
    },
    onStops: (fn) => stopFns.push(fn),
  };
  cards.set(card, marks);
  const details = card.closest('details');
  details?.addEventListener('toggle', () => details.open || marks.clear());
  const ids = details && pending.get(details.id);
  if (ids) {
    pending.delete(details.id);
    marks.vehicles(ids);
  }
  return marks;
}
