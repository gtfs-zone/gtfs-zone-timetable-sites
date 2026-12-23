import { describe, expect, it } from 'vitest';

import type { MapData } from '../../schema/site-data';
import { modeFilter, stopName, type SystemRoute, systemData, systemGeojson } from '../src/islands/system-data';

// (38.5, -120.2), (40.7, -120.95), (43.252, -126.453)
const LINE = '_p~iF~ps|U_ulLnnqC_mqNvxq`@';

const MAP: MapData = {
  schema: 1,
  kind: 'map',
  routes: ['red', 'blue', 'gone'],
  lines: [
    { r: [0, 1], c: LINE },
    { r: [2], c: '' },
  ],
  stops: [[38.5, -120.2, [0, 1], 'S1']],
  names: { S1: 'Central' },
  translations: { fr: { 'stops.stop_name': { S1: 'Centrale' } }, de: { 'stops.stop_name': { '=Central': 'Zentrum' } } },
};

const route = (key: string, mode: string, color: string | null): SystemRoute => ({
  key,
  badge: key.toUpperCase(),
  title: `${key} line`,
  color,
  text: null,
  mode,
  ids: [key],
});
const ROUTES = [route('blue', 'bus', '#0000ff'), route('red', 'tram', 'FF0000')];

describe('systemData', () => {
  const data = systemData(MAP, ROUTES, 'en');

  it('orders routes as map.json does, by key', () => {
    expect(data.routes.map((r) => r.key)).toEqual(['red', 'blue', 'gone']);
    expect(data.routes[2]).toMatchObject({ badge: 'gone', title: 'gone', mode: '', color: null });
  });

  it('prefixes summary.json colors with #', () => {
    expect(data.routes[0].color).toBe('#FF0000');
    expect(data.routes[1].color).toBe('#0000ff');
  });

  it('decodes lines to [lon, lat] and drops empty ones', () => {
    expect(data.lines).toHaveLength(1);
    expect(data.lines[0].r).toEqual([0, 1]);
    expect(data.lines[0].c).toEqual([
      [-120.2, 38.5],
      [-120.95, 40.7],
      [-126.453, 43.252],
    ]);
  });

  it('gives stops as [lon, lat, name, routes]', () => {
    expect(data.stops).toEqual([[-120.2, 38.5, 'Central', [0, 1]]]);
  });

  it('rejects another schema or kind', () => {
    expect(() => systemData({ ...MAP, schema: 2 as 1 }, ROUTES, 'en')).toThrow();
    expect(() => systemData({ ...MAP, kind: 'route' as 'map' }, ROUTES, 'en')).toThrow();
  });
});

describe('stopName', () => {
  it('translates by stop_id, then by value, else the feed name', () => {
    expect(stopName(MAP, 'S1', 'fr')).toBe('Centrale');
    expect(stopName(MAP, 'S1', 'de')).toBe('Zentrum');
    expect(stopName(MAP, 'S1', 'ja')).toBe('Central');
  });
});

describe('systemGeojson', () => {
  it('tags lines and stops with their routes and modes', () => {
    const geo = systemGeojson(systemData(MAP, ROUTES, 'en'), (c) => c ?? 'ink');
    expect(geo.lines.features[0].properties).toEqual({ rs: ',0,1,', ms: ',tram,bus,', color: '#FF0000' });
    expect(geo.stops.features[0]).toMatchObject({
      properties: { name: 'Central', ms: ',tram,bus,' },
      geometry: { type: 'Point', coordinates: [-120.2, 38.5] },
    });
  });

  it("gives a line its index as the feature's id, for hover states", () => {
    const data = systemData(MAP, ROUTES, 'en');
    data.lines.push({ r: [2], c: [[1, 2], [3, 4]] });
    expect(systemGeojson(data, () => 'x').lines.features.map((f) => f.id)).toEqual([0, 1]);
  });

  it('draws a one-point line as a zero-length segment', () => {
    const data = systemData(MAP, ROUTES, 'en');
    data.lines[0].c = [[1, 2]];
    expect(systemGeojson(data, () => 'x').lines.features[0].geometry.coordinates).toEqual([
      [1, 2],
      [1, 2],
    ]);
  });

  it('filters by any enabled mode', () => {
    expect(modeFilter(new Set(['bus']))).toEqual(['any', ['in', ',bus,', ['get', 'ms']]]);
  });
});
