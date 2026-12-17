import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import type { RouteData } from '../../schema/site-data';
import { fareCharts, zoneFares } from '../src/fares/chart';
import { text, type PlainText } from '../src/i18n';
import { TIMETABLE_TEXT } from '../src/islands/keys';
import { routeMapData } from '../src/islands/route-map-data';
import { timetableHtml } from '../src/islands/timetable-html';
import { bookingViews } from '../src/views/booking';
import { routeTimetable } from '../src/views/route-timetable';
import { stopNumbers } from '../src/views/timetable';

// The route files and settings of the parity fixtures.
const DIR = join(import.meta.dirname, 'fixtures', 'timetable-parity');

interface Fixture {
  header: { today: number; days: number; feedFirst: string | null; marked: string[]; fares: { v2: boolean } };
  groups: { key: string; timezone: string; network: string; data: RouteData }[];
}

function fixture(name: string): Fixture {
  const [header, ...groups] = readFileSync(join(DIR, `${name}.jsonl`), 'utf8')
    .trim()
    .split('\n')
    .map((line) => JSON.parse(line));
  return { header, groups };
}

function build(page: PlainText, name: string, key: string) {
  const { header, groups } = fixture(name);
  const group = groups.find((g) => g.key === key)!;
  const built = routeTimetable(page, group.data, group.timezone, header.today, {
    lang: 'en',
    defaultLang: 'en',
    readings: [],
    format: '12h',
    days: header.days,
    feedFirst: header.feedFirst,
    marked: new Set(header.marked),
  })!;
  return { header, group, built };
}

function html(page: PlainText, name: string, key: string): string {
  const { header, group, built } = build(page, name, key);
  const zones = zoneFares(group.data, header.fares.v2, group.network);
  return timetableHtml(page, {
    key,
    title: key,
    badge: key,
    colors: ['112233', 'FFFFFF', '112233'],
    state: null,
    charts: zones ? fareCharts(page, zones, (id) => id) : [],
    chartsBy: 'Fares',
    faresPage: true,
    bookings: bookingViews(page, built.data.flex?.bookingRules, built.bookings, '12h'),
    map: true,
    days: built.days,
    live: true,
  });
}

const en = text('en');

describe('timetableHtml', () => {
  it('anchors days and tables under the route', () => {
    const out = html(en, 'branching', '4');
    expect(out).toContain('id="r-4-daily"');
    expect(out).toContain('id="r-4-daily-1"');
    expect(out).toContain('<details class="day" open>');
    expect(out).toContain('class="route-maps"');
    expect(out).toContain('data-num="1"');
  });

  it('marks amenities with icons and lists them in the legend', () => {
    const out = html(en, 'amenities', '7');
    expect(out).toContain('<use href="#i-bike"/>');
    expect(out).toMatch(/<li><svg class="icon"[^>]*><use href="#i-bike"\/><\/svg>: Bikes allowed<\/li>/);
  });

  it('lists booking rules and marks their cells', () => {
    const out = html(en, 'flex', 'dial-a-ride');
    expect(out).toContain('Booking</h4>');
    expect(out).toMatch(/<sup>b1?<\/sup>/);
  });

  it('draws the zone fare chart', () => {
    const out = html(en, 'fares-zone-v1', 'line');
    expect(out).toContain('class="fare-chart"');
    expect(out).toContain('href="fares/"');
  });

  it('escapes feed text', () => {
    const { built } = build(en, 'branching', '4');
    const day = { ...built.days[0], name: '<b>' };
    const out = timetableHtml(en, {
      key: '4',
      title: '"x"',
      badge: '4',
      colors: ['112233', 'FFFFFF', '112233'],
      state: null,
      charts: [],
      chartsBy: '',
      faresPage: false,
      bookings: [],
      map: false,
      days: [day],
      live: false,
    });
    expect(out).toContain('&lt;b&gt;');
    expect(out).not.toContain('<b>');
  });
});

describe('routeMapData', () => {
  it('numbers the tables stops and ranks ends first', () => {
    const { built } = build(en, 'branching', '4');
    const map = routeMapData(built.data, built.tables, stopNumbers(built.tables), ['112233', 'FFFFFF'], 'https://rt/vp');
    expect(map.lines.length).toBeGreaterThan(0);
    expect(map.stops.map((s) => s[2])).toEqual([...map.stops.map((s) => s[2])].sort((a, b) => a - b));
    const ends = map.stops.filter((s) => s[4]).map((s) => s[5]);
    expect(Math.max(...ends)).toBeLessThan(ends.length);
    expect(map.rt).toEqual({ url: 'https://rt/vp', routes: ['R'], trips: expect.any(Array) });
  });

  it('draws a shape at its longitude and latitude', () => {
    const { built } = build(en, 'branching', '4');
    // Google's example polyline: (38.5, -120.2), (40.7, -120.95), (43.252, -126.453).
    const data = {
      ...built.data,
      shapes: ['_p~iF~ps|U_ulLnnqC_mqNvxq`@'],
      trips: { ...built.data.trips, shape: built.data.trips.id.map(() => 0) },
    };
    const map = routeMapData(data, built.tables, stopNumbers(built.tables), null, null);
    expect(map.lines[0][0]).toEqual([-120.2, 38.5]);
  });
});

describe('the island strings', () => {
  it('cover every key the island shows on the fixtures', () => {
    const used = new Set<string>();
    const recording: PlainText = { locale: 'en', t: (key, vars) => (used.add(key), en.t(key, vars)) };
    for (const name of readdirSync(DIR).map((file) => file.replace('.jsonl', ''))) {
      for (const group of fixture(name).groups) html(recording, name, group.key);
    }
    const listed = new Set([...TIMETABLE_TEXT.keys, ...TIMETABLE_TEXT.plurals]);
    expect([...used].filter((key) => !listed.has(key))).toEqual([]);
  });
});
