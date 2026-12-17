// routeFacts against the facts web-common's day types and timetables give,
// over the parity fixtures' route files, and over every route file of the
// sites in ROUTE_FACTS_DIR (a DATA_DIR) when set.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { textSpan, typicalDay } from 'gtfs-zone-web-common/gtfs/day-types';
import { cellTime, routeDataSource, routeTimetables, serviceDayTypes, type Timetable } from 'gtfs-zone-web-common/gtfs/timetable';
import { describe, expect, it } from 'vitest';

import type { FeedSummary, RouteData } from '../../schema/site-data';
import { routeFacts, tripsReadAlike } from '../src/views/route-facts';
import { translatedData } from '../src/views/route-timetable';

function tripSpan(tables: Timetable[]): [number, number] | null {
  const starts: number[] = [];
  for (const table of tables) {
    for (const column of table.columns) {
      const headway = column.headway;
      if (headway) {
        const gap = headway.headwaySecs;
        const last = gap > 0 ? headway.start + Math.floor((headway.end - headway.start - 1) / gap) * gap : headway.start;
        starts.push(headway.start, Math.max(headway.start, last));
        continue;
      }
      for (const cell of column.cells) {
        const time = cell && (cellTime(cell) ?? cell.window?.[0] ?? null);
        if (time !== null && time !== undefined) {
          starts.push(time);
          break;
        }
      }
    }
  }
  return starts.length ? [Math.min(...starts), Math.max(...starts)] : null;
}

/** The facts from full timetables of each regular day type's typical day. */
function expected(data: RouteData, timezone: string) {
  const source = routeDataSource(data, timezone);
  const types = serviceDayTypes(source);
  const regular = types
    .filter((dayType) => dayType.regular)
    .map((dayType) => {
      const typical = typicalDay(dayType);
      const tables = routeTimetables(source, [
        { ...dayType, dates: [typical.date], tripIds: typical.tripIds, extra: [], missing: [], partial: new Map() },
      ]);
      return { weekdays: dayType.weekdays, trips: typical.tripIds.length, span: tripSpan(tables), tables };
    });
  const busiest = regular.reduce<(typeof regular)[number] | null>((best, entry) => (!best || entry.trips > best.trips ? entry : best), null);
  return {
    span: textSpan(source.services),
    regular: regular.map(({ weekdays, trips, span }) => ({ weekdays, trips, span })),
    exceptions: types.filter((dayType) => !dayType.regular).map((dayType) => dayType.dates),
    tables: [...(busiest?.tables ?? [])].sort((a, b) => b.columns.length - a.columns.length).map((table) => table.rows.map((row) => row.stopId)),
  };
}

function check(data: RouteData, timezone: string, lang: string): void {
  const translated = translatedData(data, lang);
  const { span, regular, exceptions, tables } = routeFacts(translated, timezone);
  expect({ span, regular, exceptions, tables }, `${data.key} ${lang}`).toEqual(expected(translated, timezone));
  if (tripsReadAlike(data, translated)) {
    expect(routeFacts(data, timezone), `${data.key} ${lang} alike`).toEqual(routeFacts(translated, timezone));
  }
}

const PARITY = join(import.meta.dirname, 'fixtures', 'timetable-parity');

describe('trips read alike', () => {
  const trips = (headsign: string[]) => ({ trips: { headsign } }) as unknown as RouteData;

  it('holds for a translation renaming each headsign', () => {
    expect(tripsReadAlike(trips(['Nord', 'Nord', 'Sud']), trips(['North', 'North', 'South']))).toBe(true);
  });

  it('fails when a translation merges, splits or empties headsigns', () => {
    expect(tripsReadAlike(trips(['Nord', 'Sud']), trips(['Away', 'Away']))).toBe(false);
    expect(tripsReadAlike(trips(['Nord', 'Nord']), trips(['North', 'Northbound']))).toBe(false);
    expect(tripsReadAlike(trips(['Nord', '']), trips(['North', 'South']))).toBe(false);
  });
});

describe('route facts', () => {
  for (const file of readdirSync(PARITY).filter((name) => name.endsWith('.jsonl'))) {
    it(`match the timetables of ${file}`, () => {
      const [head, ...groups] = readFileSync(join(PARITY, file), 'utf8').split('\n').filter(Boolean);
      const { lang } = JSON.parse(head) as { lang: string };
      for (const line of groups) {
        const group = JSON.parse(line) as { timezone?: string; data?: RouteData };
        if (group.data) check(group.data, group.timezone ?? 'UTC', lang);
      }
    });
  }

  const dir = process.env.ROUTE_FACTS_DIR;
  const slugs = dir && existsSync(dir) ? readdirSync(dir).filter((slug) => existsSync(join(dir, slug, 'summary.json'))) : [];
  for (const slug of slugs) {
    it(`match the timetables of every route of ${slug}`, () => {
      const summary = JSON.parse(readFileSync(join(dir!, slug, 'summary.json'), 'utf8')) as FeedSummary;
      for (const route of summary.routes) {
        const data = JSON.parse(readFileSync(join(dir!, slug, 'routes', `${route.key}.json`), 'utf8')) as RouteData;
        const timezone = summary.agencies.find((agency) => agency.id === route.agency)?.timezone ?? summary.agencies[0]?.timezone ?? 'UTC';
        for (const lang of new Set([summary.languages.default, ...Object.keys(data.translations ?? {})])) {
          check(data, timezone, lang);
        }
      }
    }, 600_000);
  }
});
