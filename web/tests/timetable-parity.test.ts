// The island's timetables against the Python build's on a fixed date: each
// day's name, notes and tables as pages.day_views makes them. Expected output
// is written by scripts/timetable_parity.py: the sites fixtures under
// fixtures/timetable-parity/, larger feeds in TIMETABLE_PARITY_DIR when set.
import { createReadStream, existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { createInterface } from 'node:readline';

import { describe, expect, it } from 'vitest';

import type { RouteData } from '../../schema/site-data';
import { fareBadges, fareCharts, zoneFares } from '../src/fares/chart';
import { text, type UiLocale } from '../src/i18n';
import type { TimeFormat } from '../src/text/days';
import { routeTimetable } from '../src/views/route-timetable';
import type { CellView, DayView, TableView, TimeText } from '../src/views/timetable';

interface Header {
  feed: string;
  today: number;
  days: number;
  feedFirst: string | null;
  timeFormat: TimeFormat;
  lang: string;
  locale: UiLocale;
  defaultLang: string;
  readings: string[];
  marked: string[];
  fares: { v1: boolean; v2: boolean; error?: string };
  continued: number;
}

interface Group {
  key: string;
  timezone: string;
  data: RouteData;
  network: string;
  fareZones: Record<string, string>;
  fareCharts: unknown[];
  window: [string, number | null];
  days: Record<string, unknown>[];
}

const timeText = (time: TimeText | null) =>
  time === null ? null : `${time.text}${time.pm ? 'P' : ''}${time.days ? `${time.days > 0 ? '+' : ''}${time.days}` : ''}`;

const cellJson = (c: CellView) => [timeText(c.arrival), timeText(c.time), c.window ? c.window.map(timeText) : null, c.untimed, c.mark, c.booking];

/** strip.py's path syntax ("M20,0V100") as route-strip writes it ("M 20,0 L 20,100"). */
const stripPath = (d: string) =>
  d.replace(/^M(\d+),(\d+)V(\d+)$/, 'M $1,$2 L $1,$3').replace(/^M(\d+),(\d+)C(\d+,\d+) (\d+,\d+) (\d+,\d+)$/, 'M $1,$2 C $3 $4 $5');

function tableJson(view: TableView) {
  return {
    title: view.title,
    anchor: view.anchor,
    heads: view.heads.map((h) => [h.number, h.headsign, h.every, h.shaded, h.note, h.bikes, h.wheelchair]),
    headsigns: view.headsigns.map((s) => [s.text, s.span, s.shaded]),
    show: [view.showNumbers, view.showHeadsigns, view.showNotes, view.showAmenities],
    rows: view.rows.map((r) => [
      r.name,
      r.zone,
      r.google,
      r.paths,
      r.rail,
      r.dotX,
      r.solid,
      r.wheelchair,
      r.num,
      r.approx,
      r.code,
      r.platform,
      r.fareZone,
      r.reading,
      r.readingLang,
      r.unnamed,
      r.members,
    ]),
    cells: view.rows.map((r) => r.cells.map(cellJson)),
    legend: view.legend.map((k) => [k.icon, k.text, k.letter]),
    trips: view.trips,
    gutter: view.gutter,
    live: { trips: view.tripIds, stops: view.stopIds, sched: view.sched, shifts: view.shifts },
  };
}

const dayJson = (d: DayView) => ({
  anchor: d.anchor,
  name: d.name,
  notes: d.notes,
  valid: d.valid,
  first: d.first,
  last: d.last,
  trips: d.trips,
  runs: d.runs,
});

type Tally = Map<string, { count: number; examples: string[] }>;

function note(tally: Tally, kind: string, example: string): void {
  const entry = tally.get(kind) ?? { count: 0, examples: [] };
  tally.set(kind, entry);
  entry.count++;
  if (entry.examples.length < 3) entry.examples.push(example);
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

const LOOP = 'strip: loop lane (by design)';
const ROW_FIELDS = ['name', 'zone', 'google', 'paths', 'rail', 'dotX', 'solid', 'wheelchair', 'num', 'approx', 'code', 'platform', 'fareZone', 'reading', 'readingLang', 'unnamed', 'members'];

function compareTable(tally: Tally, where: string, built: TableView, expected: Record<string, any>): void {
  const own = tableJson(built);
  expected.rows = expected.rows.map((row: unknown[]) => row.map((value, i) => (i === 3 ? (value as string[]).map(stripPath) : value)));
  if (!same(own.rows.map((r) => r[0]), expected.rows.map((r: unknown[]) => r[0]))) {
    note(tally, 'table: stop rows', where);
    return;
  }
  if (own.trips !== expected.trips) {
    note(tally, 'table: column count', where);
    return;
  }
  // web-common draws a loop's return lane, which strip.py has not.
  const rail = new Set(['gutter', 'paths', 'rail', 'dotX']);
  const kind = (name: string) => (built.loop && rail.has(name.split(': ')[1]) ? LOOP : name);
  for (const key of ['title', 'anchor', 'heads', 'headsigns', 'show', 'cells', 'legend', 'gutter', 'live'] as const) {
    if (!same(own[key], expected[key])) note(tally, kind(`table: ${key}`), where);
  }
  ROW_FIELDS.forEach((field, i) => {
    if (!same(own.rows.map((r) => r[i]), expected.rows.map((r: unknown[]) => r[i]))) note(tally, kind(`row: ${field}`), where);
  });
}

async function readFeed(path: string): Promise<[Header, Group[]]> {
  const lines = createInterface({ input: createReadStream(path), crlfDelay: Infinity });
  let header: Header | null = null;
  const groups: Group[] = [];
  for await (const line of lines) {
    if (!line) continue;
    if (!header) header = JSON.parse(line) as Header;
    else groups.push(JSON.parse(line) as Group);
  }
  return [header!, groups];
}

/** Differences by kind between the island's days and the Python build's, for one feed. */
export async function compareFeed(path: string): Promise<{ header: Header; groups: number; tables: number; tally: Tally }> {
  const [header, groups] = await readFeed(path);
  const page = text(header.locale);
  const tally: Tally = new Map();
  let tables = 0;
  for (const group of groups) {
    const where = `${header.feed} ${group.key}`;
    const built = routeTimetable(page, group.data, group.timezone, header.today, {
      lang: header.lang,
      defaultLang: header.defaultLang,
      readings: header.readings,
      format: header.timeFormat,
      days: header.days,
      feedFirst: header.feedFirst,
      marked: new Set(header.marked),
      fareZones: new Map(Object.entries(group.fareZones)),
    });
    if (!built) {
      note(tally, 'no timetable', where);
      continue;
    }
    // Zone fares from the whole route file, the Python build's from the window's trips.
    const zones = header.fares.error ? null : zoneFares(group.data, header.fares.v2, group.network);
    const sorted = (entries: [string, string][]) => entries.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    const badges = sorted(zones ? [...fareBadges(page, zones)] : []);
    if (!same(badges, sorted(Object.entries(group.fareZones)))) note(tally, 'fares: zone badges', where);
    const stopName = (id: string) => built.source.place(id)?.name ?? id;
    const charts = zones ? fareCharts(page, zones, stopName).map((c) => [c.caption, c.note, c.heads, c.rows]) : [];
    if (!same(charts, group.fareCharts)) note(tally, 'fares: charts', where);
    if (built.window.state !== group.window[0] || built.window.stateDate !== group.window[1]) note(tally, 'window', where);
    if (built.days.length !== group.days.length) {
      note(tally, 'day count', where);
      continue;
    }
    built.days.forEach((day, i) => {
      const expected = group.days[i];
      const own = dayJson(day);
      for (const key of Object.keys(own) as (keyof typeof own)[]) {
        if (!same(own[key], expected[key])) note(tally, `day: ${key}`, `${where} ${i}`);
      }
      const expectedTables = expected.tables as Record<string, unknown>[];
      if (day.tables.length !== expectedTables.length) {
        note(tally, 'day: table count', `${where} ${i}`);
        return;
      }
      day.tables.forEach((table, j) => {
        tables++;
        compareTable(tally, `${where} ${day.anchor} ${j}`, table, expectedTables[j]);
      });
    });
  }
  return { header, groups: groups.length, tables, tally };
}

const FIXTURES = join(import.meta.dirname, 'fixtures', 'timetable-parity');
const files = (dir: string) =>
  readdirSync(dir)
    .filter((name) => name.endsWith('.jsonl'))
    .sort()
    .map((name) => join(dir, name));

describe('timetable parity with the Python build', () => {
  it.each(files(FIXTURES))('%s', async (path) => {
    const { tally } = await compareFeed(path);
    tally.delete(LOOP);
    expect(Object.fromEntries(tally)).toEqual({});
  });

  const dir = process.env.TIMETABLE_PARITY_DIR;
  it.runIf(dir && existsSync(dir))('the feeds in TIMETABLE_PARITY_DIR', { timeout: 600_000 }, async () => {
    for (const path of files(dir!)) {
      const { header, groups, tables, tally } = await compareFeed(path);
      console.log(`${header.feed}: ${groups} groups, ${tables} tables, ${header.continued} continuations to other routes left out`);
      for (const [kind, { count, examples }] of tally) console.log(`  ${kind}: ${count} (${examples.join('; ')})`);
    }
  });
});
