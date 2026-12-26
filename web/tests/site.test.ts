import { describe, expect, it } from 'vitest';

import type { CatalogView, FeedSummary } from '../../schema/site-data';
import { text } from '../src/i18n';
import { dataSource, pageSets, placeLabel, siteAlternates, siteTitle, withLocality } from '../src/views/site';

const agency = (id: string, name: string, routes: number) => ({ id, name, url: `https://${id}.example`, phone: '', timezone: '', lang: '', routes });

function summary(fields: Partial<FeedSummary> = {}): FeedSummary {
  return {
    schema: 1,
    kind: 'summary',
    slug: 's',
    sha256: '',
    languages: { default: 'ja', offered: ['ja', 'en'], readings: [], unknown: [] },
    feedInfo: null,
    service: null,
    agencies: [agency('t', '東京都交通局', 6)],
    counts: { routes: 6, trips: 1, stops: 1 },
    place: { locality: null, region: 'Tokyo', country: 'Japan', countryCode: 'JP', lat: null, lon: null },
    fares: { v1: true, v2: false },
    lines: '',
    routes: [],
    translations: { en: { 'agency.agency_name': { t: 'Toei' } } },
    ...fields,
  };
}

function catalog(site: Partial<CatalogView['site']> = {}): CatalogView {
  return {
    schema: 1,
    kind: 'catalog',
    site: {
      slug: 's',
      title: null,
      locality: null,
      locale: null,
      timeFormat: '24h',
      horizonDays: 28,
      index: true,
      map: 'maplibre',
      filtered: false,
      downloadUrl: 'https://example.org/gtfs.zip',
      licenses: [],
      vehiclesUrl: null,
      tripUpdatesUrl: null,
      ...site,
    },
    feed: null,
    overlaps: [],
  };
}

describe('site views', () => {
  it('makes a page set per offered language, the default at the root', () => {
    expect(pageSets(summary(), catalog())).toEqual([
      { lang: 'ja', locale: 'ja', prefix: '' },
      { lang: 'en', locale: 'en', prefix: 'en/' },
    ]);
    // A pinned locale replaces the default, as build.page_sets does.
    expect(pageSets(summary(), catalog({ locale: 'en' })).map((s) => s.lang)).toEqual(['en']);
    const zh = summary({ languages: { default: 'zh-Hant', offered: ['zh-Hant'], readings: [], unknown: [] } });
    expect(pageSets(zh, catalog())).toEqual([{ lang: 'zh-Hant', locale: 'en', prefix: '' }]);
  });

  it('titles a site by its agencies in the page set language', () => {
    expect(siteTitle(text('ja'), summary(), catalog(), 'ja')).toBe('東京都交通局');
    expect(siteTitle(text('en'), summary(), catalog(), 'en')).toBe('Toei');
    expect(siteTitle(text('en'), summary(), catalog({ title: 'Configured' }), 'en')).toBe('Configured');
    const many = summary({ agencies: ['a', 'b', 'c', 'd', 'e'].map((id, i) => agency(id, id.toUpperCase(), 5 - i)) });
    expect(siteTitle(text('en'), many, catalog(), 'en')).toBe('A, B, C, and 2 others');
    expect(siteTitle(text('en'), summary({ agencies: [] }), catalog(), 'en')).toBe('s');
  });

  it('labels the place less what the title names', () => {
    expect(placeLabel(summary(), 'Toei', null)).toBe('Tokyo');
    expect(placeLabel(summary(), 'Tokyo Metro', null)).toBe('');
    expect(placeLabel(summary(), 'Toei', 'Shinjuku')).toBe('Shinjuku, Tokyo');
    expect(placeLabel(null, 'Toei', null)).toBe('');
    expect(withLocality('BC Transit', 'Quesnel')).toBe('BC Transit, Quesnel');
    expect(withLocality('Quesnel Transit', 'Quesnel')).toBe('Quesnel Transit');
  });

  it('links each page set of a page', () => {
    const sets = pageSets(summary(), catalog());
    expect(siteAlternates('s', sets, 'fares/', '../../', 'en').map((a) => [a.code, a.href, a.url, a.current])).toEqual([
      ['ja', '../../fares/', 'https://globe.gtfs.zone/s/fares/', false],
      ['en', '../../en/fares/', 'https://globe.gtfs.zone/s/en/fares/', true],
    ]);
  });

  it('credits the publisher, else the first agency', () => {
    expect(dataSource(summary(), catalog(), 'en')).toEqual({
      publisher: 'Toei',
      publisherUrl: 'https://t.example',
      downloadUrl: 'https://example.org/gtfs.zip',
      licenses: [],
      catalogLinks: [],
      dataUrl: '',
    });
  });

  it('links the data index page of a catalog feed', () => {
    const view = catalog();
    view.feed = { feedId: 'f-a b', name: '', urls: {}, roleState: {}, state: 'up', rows: [] };
    expect(dataSource(summary(), view, 'en').dataUrl).toBe('https://gtfs.zone/data/feed/?id=f-a%20b');
  });
});
