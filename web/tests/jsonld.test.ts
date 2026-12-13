import { describe, expect, it } from 'vitest';

import { jsonldScript } from '../src/jsonld';
import { BASE_URL } from '../src/paths';

describe('jsonld', () => {
  const trail = [
    { name: 'sites.gtfs.zone', path: '' },
    { name: 'Belgique </script>', path: 'countries/be/fr/' },
    { name: 'STIB', path: 'stib/' },
  ];

  it('writes the trail as a BreadcrumbList that parses, with URLs under the base URL', () => {
    const text = jsonldScript(trail);
    expect(text).not.toContain('<');
    const ld = JSON.parse(text);
    expect(ld['@type']).toBe('BreadcrumbList');
    expect(ld.itemListElement.map((item: { position: number }) => item.position)).toEqual([1, 2, 3]);
    expect(ld.itemListElement.map((item: { name: string }) => item.name)).toEqual(trail.map((c) => c.name));
    expect(ld.itemListElement.map((item: { item: string }) => item.item)).toEqual([
      `${BASE_URL}/`,
      `${BASE_URL}/countries/be/fr/`,
      `${BASE_URL}/stib/`,
    ]);
  });

  it('puts the BreadcrumbList first in one block with the other JSON-LD', () => {
    const site = { '@type': 'WebSite' };
    const dataset = { '@type': 'Dataset' };
    expect(JSON.parse(jsonldScript(trail.slice(0, 1), site)).map((x: { '@type': string }) => x['@type'])).toEqual([
      'BreadcrumbList',
      'WebSite',
    ]);
    expect(JSON.parse(jsonldScript(trail, [site, dataset]))).toHaveLength(3);
    expect(JSON.parse(jsonldScript([], site))).toEqual(site);
    expect(jsonldScript([])).toBe('');
  });
});
