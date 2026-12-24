import { describe, expect, it } from 'vitest';

import type { FeedFares, FeedSummary, RouteData } from '../../schema/site-data';
import { fareBadges, fareCharts } from '../src/fares/chart';
import { routeFares } from '../src/fares/route';
import { FaresError, siteFares } from '../src/fares/site';
import { fareLines, fareSections, fareText, price, transferText } from '../src/fares/text';
import { text } from '../src/i18n';
import { clockLabel } from '../src/text/days';
import flatV1Json from './fixtures/fares-flat-v1.json';
import v2Json from './fixtures/fares-v2.json';
import zoneV1Json from './fixtures/fares-zone-v1.json';

// fares.json and summary.json of tests/fixtures/<name>, as `timetable-sites data` writes them.
type Fixture = { summary: FeedSummary; fares: FeedFares };
const flatV1 = flatV1Json as unknown as Fixture;
const v2 = v2Json as unknown as Fixture;
const zoneV1 = zoneV1Json as unknown as Fixture;

function fares({ summary, fares: data }: Fixture) {
  const names = new Map(summary.agencies.map((a) => [a.id, a.name]));
  return siteFares(data, summary, names);
}

const en = text('en');

describe('site fares', () => {
  it('groups v1 fares by agency, one per price', () => {
    const all = fares(flatV1)!;
    expect(all.groups.map((g) => g.name)).toEqual(['Test Transit']);
    expect(all.groups[0].fares.map((f) => [f.price, f.paymentMethod, f.transfers])).toEqual([
      [1.25, 0, { count: 0, duration: null }],
      [2, 0, { count: 1, duration: 3600 }],
    ]);
    expect(fareSections(en, all)).toEqual([
      {
        heading: '',
        lines: ['$1.25 paid on board, no free transfers', '$2.00 paid on board, 1 free transfer within 60 min'],
      },
    ]);
  });

  it('skips v1 fares whose rules name only other routes', () => {
    const fixture = structuredClone(flatV1);
    fixture.fares.v1!.rules = [
      ['local', 'R1', '', '', ''],
      ['express', 'GONE', '', '', ''],
    ];
    expect(fares(fixture)!.groups[0].fares.map((f) => f.price)).toEqual([1.25]);
  });

  it('lists only the prices of a network with a product per pair of stops', () => {
    const fixture = structuredClone(v2);
    const data = fixture.fares.v2!;
    const rule = data.legRules.find((row) => row[1] === 'bus' && !row[8])!;
    for (let i = 0; i < 501; i++) {
      data.products[`p${i}`] = [[`p${i}`, '', String(3 + (i % 2)), 'USD']];
      data.legRules.push(rule.with(6, `p${i}`) as typeof rule);
    }
    const bus = fares(fixture)!.groups.find((group) => group.name === 'Local Bus')!;
    expect(bus.fares.filter((f) => f.price >= 3).map((f) => [f.price, f.product])).toEqual([
      [3, ''],
      [4, ''],
    ]);
  });

  it('lists each payment method of v1 zone fares', () => {
    const all = fares(zoneV1)!;
    expect(all.groups[0].fares.map((f) => [f.price, f.paymentMethod])).toEqual([
      [190, 1],
      [200, 0],
      [280, 1],
      [300, 0],
    ]);
    expect(all.transfers).toEqual([]);
  });

  it('groups v2 products by network with every media, and their transfers', () => {
    const all = fares(v2)!;
    expect(all.groups.map((g) => g.name)).toEqual(['Commuter Rail', 'Local Bus']);
    expect(all.groups[1].fares.map((f) => [f.price, f.media, f.product])).toEqual([
      [1.7, ['Smart card'], 'Bus fare'],
      [2, ['Cash'], 'Bus fare'],
    ]);
    expect(all.groups[0].fares.at(-1)!.timeframe).toBe('peak');
    expect(all.transfers.map((rule) => transferText(en, rule))).toEqual([
      'Bus fare (Local Bus) to Peak rail fare / Zone 1 rail fare / Zone 2 rail fare (Commuter Rail, from Zone 1): free, within 120 min',
      'Bus fare (Local Bus) to Bus fare (Local Bus): both fares plus $1.70 with Smart card (Bus fare) / $2.00 with Cash (Bus fare), any number of transfers',
    ]);
  });

  it('falls back to the summary route groups without fares.json routes', () => {
    const fixture = structuredClone(v2);
    delete fixture.fares.routes;
    expect(fares(fixture)!.groups.map((g) => g.name)).toEqual(['Commuter Rail', 'Local Bus']);
  });

  it('raises on an unknown leg group', () => {
    const fixture = structuredClone(v2);
    fixture.fares.v2!.transferRules!.push(['missing', 'leg_bus', null, null, null, 0, '']);
    expect(() => fares(fixture)).toThrow(FaresError);
    expect(() => fares(fixture)).toThrow("leg_group_id 'missing' is not in");
  });

  it('is null without fares', () => {
    expect(siteFares({}, v2.summary, new Map())).toBeNull();
  });
});

describe('fare text', () => {
  it('names a fee-only transfer with its count and time limit', () => {
    const fee = { price: 0.7, currency: 'USD', paymentMethod: null, transfers: null, product: 'Subway transfer', media: [], timeframe: '' };
    const rule = { fromLegs: null, toLegs: null, count: 3, duration: 3600, fareTransferType: 2, fee: [fee] };
    expect(transferText(en, rule)).toBe(
      'any fare to any fare: $0.70 (Subway transfer) for both, up to 3 transfers, within 60 min',
    );
  });

  it('gives a timeframe its hours', () => {
    const fare = { price: 5, currency: 'USD', paymentMethod: null, transfers: null, product: 'Peak', media: [], timeframe: 'peak' };
    const frames = { peak: [[25200, 32400, 's'], [57600, null, 's']] as [number | null, number | null, string][] };
    expect(fareText(en, fare, false, frames, '12h')).toBe('$5.00 (Peak), 7:00 AM to 9:00 AM, 4:00 PM to 12:00 AM +1');
  });

  it('formats prices and clocks', () => {
    expect(price(168, 'JPY', 'ja')).toBe('￥168');
    expect(price(1, 'XXXX', 'en')).toBe('1 XXXX');
    expect(clockLabel(90000, '24h')).toBe('01:00 +1');
    expect(clockLabel(45000, '12h')).toBe('12:30 PM');
  });
});

/** Two trips over stops a, b, c in zones 1, 2, 3, one each way. */
function route(fares: RouteData['fares']): RouteData {
  return {
    schema: 1,
    kind: 'route',
    key: 'r',
    routes: [{ id: 'R', agency: 'A', shortName: 'R', longName: '', type: 3 }],
    services: [[0, 1, '1111111', [], []]],
    stops: { id: ['a', 'b', 'c'], name: ['A', 'B', 'C'], zone: ['1', '2', '3'] },
    patterns: [
      { stops: [0, 1, 2], profiles: [{ dep: [0, 60, 60] }] },
      { stops: [2, 1, 0], profiles: [{ dep: [0, 60, 60] }] },
    ],
    trips: { id: ['t1', 't2'], pattern: [0, 1], profile: [0, 0], start: [3600, 7200], service: [0, 0], direction: [0, 1] },
    fares,
  };
}

const attribute = (id: string, price: string) => ({
  id,
  agency: '',
  price,
  currency: 'USD',
  payment: 0,
  transfers: 0,
  transferDuration: null,
});

describe('routeFares', () => {
  it('is flat when every ride costs the same', () => {
    const fares = routeFares(route({ v1: { attributes: [attribute('f', '1.25')], rules: [['f', 'R', '', '', '']] } }), false, '', new Set(['A']));
    expect(fares.kind).toBe('flat');
    if (fares.kind === 'flat') {
      expect(fareLines(text('en'), fares.fares, {}, '12h')).toEqual(['$1.25, no free transfers']);
    }
  });

  it('is by stop when each zone holds one stop and the price differs', () => {
    const fares = routeFares(
      route({
        v1: {
          attributes: [attribute('near', '1'), attribute('far', '2')],
          rules: [
            ['near', '', '1', '2', ''],
            ['near', '', '2', '1', ''],
            ['near', '', '2', '3', ''],
            ['near', '', '3', '2', ''],
            ['far', '', '1', '3', ''],
            ['far', '', '3', '1', ''],
          ],
        },
      }),
      false,
      '',
      new Set(['A']),
    );
    expect(fares).toMatchObject({ kind: 'zones', named: false, byStop: true, zones: [] });
    if (fares.kind !== 'zones') return;
    const charts = fareCharts(text('en'), fares, (id) => `stop ${id}`);
    expect(charts).toHaveLength(1);
    expect(charts[0].heads).toEqual([`stop ${fares.labels[0]}`, `stop ${fares.labels[1]}`]);
    expect(charts[0].rows.map(([, cells]) => cells)).toEqual([['$1.00'], ['$2.00', '$1.00']]);
    expect(fareBadges(text('en'), fares).size).toBe(0);
  });

  it('raises on a rule naming an unknown fare', () => {
    expect(() =>
      routeFares(route({ v1: { attributes: [attribute('f', '1')], rules: [['g', '', '', '', '']] } }), false, '', new Set()),
    ).toThrow(FaresError);
  });

  it('has none without fares', () => {
    expect(routeFares(route(undefined), false, '', new Set())).toEqual({ kind: 'none' });
  });
});
