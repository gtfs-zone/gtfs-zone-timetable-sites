import { describe, expect, it } from 'vitest';

import type { SourcesData } from '../../schema/site-data';
import { sourcesView } from '../src/views/sources';

const DATA: SourcesData = {
  schema: 1,
  kind: 'sources',
  generated: '2026-11-23',
  feeds: 5,
  catalogs: { ntd: { feeds: 2 }, mobilitydatabase: { feeds: 4 } },
  listings: [
    { catalogs: ['mobilitydatabase', 'ntd'], feeds: 1, levels: { current: 1 } },
    { catalogs: ['mobilitydatabase'], feeds: 4, levels: { realtime: 1, neverUp: 2, current: 1 } },
  ],
};

describe('sources view', () => {
  it('orders catalogs by feeds and splits them by reach and level', () => {
    const view = sourcesView(DATA);
    expect(view.order.map((c) => c.short)).toEqual(['MDB', 'NTD']);
    const [mdb, ntd] = view.reach;
    expect(mdb.total).toBe(5);
    expect(mdb.segments).toEqual([
      { catalogs: 1, feeds: 4, width: 80 },
      { catalogs: 2, feeds: 1, width: 20 },
    ]);
    expect(ntd.segments).toEqual([{ catalogs: 2, feeds: 1, width: 20 }]);
    const [first, second] = view.listings;
    expect([first.feeds, first.listed, first.current]).toEqual([4, [true, false], 0.25]);
    expect(first.levels.map((x) => [x.key, x.width])).toEqual([
      ['realtime', 25],
      ['neverUp', 50],
      ['current', 25],
    ]);
    expect([second.listed, second.current]).toEqual([[true, true], 1]);
    expect(view.accounting).toEqual([]);
  });

  it('accounts for every entry by reason group, most first', () => {
    const view = sourcesView({
      ...DATA,
      catalogs: {
        ntd: { feeds: 2, read: 10, kept: 6, excluded: { 'spec:gbfs': 1, noUrl: 3 } },
        mobilitydatabase: { feeds: 4, read: 5, kept: 5 },
      },
    });
    const [mdb, ntd] = view.accounting;
    expect(mdb.segments).toEqual([{ key: 'kept', entries: 5, width: 50 }]);
    expect(ntd.segments.map((s) => [s.key, s.entries, s.width])).toEqual([
      ['kept', 6, 60],
      ['notGtfs', 1, 10],
      ['noUrl', 3, 30],
    ]);
    expect(ntd.reasons).toEqual([
      { key: 'noUrl', spec: '', group: 'noUrl', entries: 3 },
      { key: 'spec', spec: 'GBFS', group: 'notGtfs', entries: 1 },
    ]);
  });

  it('is empty without data', () => {
    const view = sourcesView({ ...DATA, feeds: 0, catalogs: {}, listings: [] });
    expect([view.order, view.reach, view.listings, view.accounting]).toEqual([[], [], [], []]);
  });
});
