import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import type { RouteData, RouteSummary } from '../../schema/site-data';
import { text } from '../src/i18n';
import { routeSection } from '../src/views/route';
import { translator } from '../src/views/site';

// The languages fixture's route file: French stop names, English ones in its translations.
const line = readFileSync(join(import.meta.dirname, 'fixtures', 'timetable-parity', 'languages.jsonl'), 'utf8').split('\n')[1];
const data = (JSON.parse(line) as { data: RouteData }).data;

const route: RouteSummary = {
  key: '1',
  ids: ['R1'],
  agency: 'a',
  shortName: '1',
  longName: 'Centre-ville',
  desc: '',
  type: 3,
  color: null,
  textColor: null,
  sortOrder: null,
  url: '',
  trips: 1,
  stops: 2,
  service: { start: '2026-01-01', end: '2026-12-31' },
};

describe('route section', () => {
  it('names stops from the route file translations', () => {
    // The summary carries no stop translations: they are in the route file.
    const section = routeSection(text('en'), route, data, 'America/Montreal', '12h', translator(undefined, 'en'), 'en');
    expect(section.stops.map((stop) => stop.name)).toEqual(['Central Station', 'City Hall']);
    expect(section.intro).toContain('Central Station');
  });

  it('keeps the feed names in the default language', () => {
    const section = routeSection(text('fr'), route, data, 'America/Montreal', '12h', translator(undefined, 'fr'), 'fr');
    expect(section.stops.map((stop) => stop.name)).toEqual(['Gare centrale', 'Hôtel de ville']);
  });

  it('keeps each language its own facts under one route file tag', () => {
    const tag = 'test/routes/1.json "1"';
    const en = routeSection(text('en'), route, data, 'America/Montreal', '12h', translator(undefined, 'en'), 'en', tag);
    const fr = routeSection(text('fr'), route, data, 'America/Montreal', '12h', translator(undefined, 'fr'), 'fr', tag);
    expect(en.stops.map((stop) => stop.name)).toEqual(['Central Station', 'City Hall']);
    expect(fr.stops.map((stop) => stop.name)).toEqual(['Gare centrale', 'Hôtel de ville']);
    expect(routeSection(text('en'), route, data, 'America/Montreal', '12h', translator(undefined, 'en'), 'en', tag)).toEqual(en);
  });

  it('lists a name once when several stops have it', () => {
    const twin: RouteData = {
      ...data,
      patterns: [...data.patterns, { ...data.patterns[0], stops: [1, 2] }],
      stops: { ...data.stops, id: [...data.stops.id, 'B2'], lat: [...data.stops.lat!, 45.52], lon: [...data.stops.lon!, -73.54], name: [...data.stops.name!, 'Hôtel de ville'] },
    };
    const section = routeSection(text('fr'), route, twin, 'America/Montreal', '12h', translator(undefined, 'fr'), 'fr');
    expect(section.stops.map((stop) => stop.name)).toEqual(['Gare centrale', 'Hôtel de ville']);
  });

  it('leaves out the stops of trips that never run', () => {
    const never: RouteData = {
      ...data,
      services: [...data.services, [20454, 20818, '0000000', [], []]],
      patterns: [...data.patterns, { ...data.patterns[0], stops: [0, 2] }],
      stops: { ...data.stops, id: [...data.stops.id, 'C'], lat: [...data.stops.lat!, 45.52], lon: [...data.stops.lon!, -73.54], name: [...data.stops.name!, 'Canonique'] },
      trips: {
        ...data.trips,
        direction: [0, 0],
        headsign: ['Hôtel de ville', 'Canonique'],
        id: ['r1', 'r2'],
        pattern: [0, 1],
        profile: [0, 0],
        service: [0, 1],
        start: [28800, 28800],
      },
    };
    const section = routeSection(text('fr'), route, never, 'America/Montreal', '12h', translator(undefined, 'fr'), 'fr');
    expect(section.stops.map((stop) => stop.name)).toEqual(['Gare centrale', 'Hôtel de ville']);
  });
});
