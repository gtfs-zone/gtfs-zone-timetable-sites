import { describe, expect, it } from 'vitest';

import type { CatalogFeed, CatalogView, NoSite } from '../../schema/site-data';
import { datasetDescription, feedPage, stubIndexable } from '../src/views/feed';
import { UI_LOCALES } from '../src/i18n';
import type { PageSet } from '../src/views/site';

const FEED: CatalogFeed = {
  feedId: 'f-0123456789',
  name: 'Test Transit',
  urls: { scheduled: ['https://x/g.zip'] },
  roleState: { scheduled: 'up' },
  state: 'up',
  countryCode: 'US',
  content: { state: 'ok' },
  rows: [{ rowId: 'tl:f-test', kind: 'scheduled', feedId: 'f-test', name: 'Test Transit', operatorName: '', catalog: 'transitland', licenseUrl: null, urls: {}, auth: null, check: null }],
  agencies: ['Test Transit'],
  agencyCount: 1,
};

function stub(noSite: NoSite, index = true): CatalogView {
  return {
    schema: 1,
    kind: 'catalog',
    site: {
      slug: 'test-transit',
      title: null,
      locality: null,
      locale: null,
      timeFormat: '24h',
      horizonDays: 28,
      index,
      map: 'maplibre',
      filtered: false,
      downloadUrl: 'https://x/g.zip',
      licenses: [],
      vehiclesUrl: null,
      tripUpdatesUrl: null,
      noSite,
    },
    feed: FEED,
    overlaps: [],
  };
}

const SET: PageSet = { lang: 'en', locale: 'en', prefix: '' };
function page(catalog: CatalogView) {
  return feedPage({ slug: 'test-transit', catalog, summary: null, routes: new Map(), costs: new Map(), faresPage: false }, undefined, [SET], SET);
}

describe('a stub feed page', () => {
  it('has the feed card and no timetables', () => {
    const view = page(stub({ reason: 'filtered' }));
    expect(view.built).toBe(false);
    expect(view.catalogOnly).toBe(true);
    expect(view.groups).toEqual([]);
    expect(view.timetable).toBeNull();
    expect(view.siteTitle).toBe('Test Transit');
    expect(view.feed?.reason).toBe('Timetables are not built for this feed yet.');
    expect(view.noindex).toBe(false);
  });

  it("says why its site failed from the stub's outcome", () => {
    const view = page(stub({ reason: 'failed', outcome: 'memory' }));
    expect(view.feed?.reason).toBe('No timetables: the last download was too large to process.');
  });

  it('stays out of the index when the stub says so', () => {
    expect(page(stub({ reason: 'filtered' }, false)).noindex).toBe(true);
  });
});

describe('stubIndexable', () => {
  const down = (since: string): CatalogView => {
    const view = stub({ reason: 'filtered' });
    return { ...view, feed: { ...FEED, state: 'down', since } };
  };

  it('leaves a feed down for over 90 days on the given day out of the index', () => {
    expect(stubIndexable(down('2026-01-01'), new Date('2026-03-01'))).toBe(true);
    expect(stubIndexable(down('2026-01-01T12:00:00Z'), new Date('2026-10-05'))).toBe(false);
  });

  it('follows the site index flag and needs a feed name', () => {
    expect(stubIndexable(stub({ reason: 'filtered' }, false), new Date('2026-03-01'))).toBe(false);
    const unnamed = stub({ reason: 'filtered' });
    expect(stubIndexable({ ...unnamed, feed: { ...FEED, name: ' ' } }, new Date('2026-03-01'))).toBe(false);
  });
});

// https://developers.google.com/search/docs/appearance/structured-data/dataset
describe("a Dataset's description", () => {
  const SHORT = 'Kochiの宿毛市のバス2路線の時刻表：各路線の運行日、始発と終発、停留所、GTFSフィード。';

  it('gains sentences only until it has 50 characters', () => {
    expect([...SHORT]).toHaveLength(47);
    expect(datasetDescription(SHORT, ['', '運行事業者は宿毛市です。', '余分。'], 'ja')).toBe(`${SHORT}運行事業者は宿毛市です。`);
    expect(datasetDescription('x'.repeat(50), ['More.'], 'en')).toBe('x'.repeat(50));
  });

  it.each(UI_LOCALES)('has at least 50 characters on a stub page in %s, whose own description stays', (locale) => {
    const catalog = stub({ reason: 'filtered' });
    const set: PageSet = { lang: locale, locale, prefix: '' };
    const feed = { ...FEED, name: '宿毛' };
    const view = feedPage(
      { slug: 'test-transit', catalog: { ...catalog, feed }, summary: null, routes: new Map(), costs: new Map(), faresPage: false },
      undefined,
      [set],
      set,
    );
    const { description } = view.jsonld[0] as { description: string };
    expect([...description].length).toBeGreaterThanOrEqual(50);
    expect(description.startsWith(view.description)).toBe(true);
  });
});
