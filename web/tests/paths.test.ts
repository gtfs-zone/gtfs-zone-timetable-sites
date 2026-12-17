import { describe, expect, it } from 'vitest';

import type { RootCountry, RootSite } from '../../schema/site-data';
import { countryLanguages, countryPath, picker, rootPath, sitePath, upToRoot } from '../src/paths';

function site(slug: string, languages?: string[]): RootSite {
  return { slug, title: slug, source: '', routes: 1, available: true, built: true, languages };
}

function country(sites: RootSite[]): RootCountry {
  return { key: 'be', subdivisions: [{ id: '', name: '', sites }] };
}

describe('paths', () => {
  it('ranks a country languages by sites, English on ties, then by code', () => {
    expect(countryLanguages(country([site('a', ['fr', 'nl']), site('b', ['nl', 'fr']), site('c', ['nl'])]))).toEqual(['nl', 'fr']);
    expect(countryLanguages(country([site('a', ['fr']), site('b', ['en'])]))).toEqual(['en', 'fr']);
    expect(countryLanguages(country([site('a', ['xx'])]))).toEqual(['en']);
  });

  it('lays out root, country and site pages', () => {
    expect(rootPath('en')).toBe('');
    expect(rootPath('fr')).toBe('lang/fr/');
    expect(countryPath('be', 'nl', ['nl', 'fr'])).toBe('countries/be/');
    expect(countryPath('be', 'fr', ['nl', 'fr'])).toBe('countries/be/fr/');
    expect(countryPath('be', 'ja', ['nl', 'fr'])).toBe('countries/be/');
    expect(sitePath(site('stib', ['fr', 'nl']), 'nl')).toBe('stib/nl/');
    expect(sitePath(site('stib', ['fr', 'nl']), 'fr')).toBe('stib/');
    expect(upToRoot('')).toBe('');
    expect(upToRoot('lang/fr/')).toBe('../../');
  });

  it('links each language, none for one', () => {
    expect(picker({ en: '' }, '', 'en')).toEqual([]);
    const links = picker({ en: '', fr: 'lang/fr/' }, '../../', 'fr');
    expect(links.map((l) => [l.code, l.href, l.url, l.current])).toEqual([
      ['en', '../../', 'https://globe.gtfs.zone/', false],
      ['fr', '../../lang/fr/', 'https://globe.gtfs.zone/lang/fr/', true],
    ]);
  });
});
