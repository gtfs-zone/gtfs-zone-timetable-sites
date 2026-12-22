import { describe, expect, it } from 'vitest';

import type { PageEntry } from '../../schema/site-data';
import { renderConfig } from '../src/render/config';
import { absentPaths, siteFiles } from '../src/render/files';
import type { ManifestPage } from '../src/render/plan';
import { INDEXNOW_KEY, ROBOTS_TXT } from '../src/sitemap';

const TODAY = new Date('2026-12-20T00:00:00Z');

const PAGES: PageEntry[] = [
  { paths: [['en', ''], ['fr', 'lang/fr/']], lastmod: '2026-12-01' },
  { paths: [['fr', 'stib/'], ['nl', 'stib/nl/']], lastmod: '2026-12-01' },
  { paths: [['fr', 'stib/fares/'], ['nl', 'stib/nl/fares/']], lastmod: '2026-12-01' },
];

const page = (status: number): ManifestPage => ({ build: 'b1', status, inputs: {} });

describe('absentPaths', () => {
  it('names pages answered with an error and pages that never rendered, not ones with a stored copy', () => {
    const pages = { '/': page(200), '/stib/': { ...page(200), build: '' }, '/stib/fares/': page(404) };
    expect([...absentPaths(pages, ['/', '/stib/', '/stib/fares/', '/new/'])].sort()).toEqual(['/new/', '/stib/fares/']);
  });
});

describe('siteFiles', () => {
  it('writes the sitemap, robots.txt and the IndexNow key file', () => {
    const files = siteFiles(PAGES, TODAY, new Set(), 'k1234567');
    expect([...files.keys()].sort()).toEqual(['k1234567.txt', 'robots.txt', 'sitemap.xml']);
    expect(files.get('k1234567.txt')).toBe('k1234567');
    expect(files.get('robots.txt')).toBe(ROBOTS_TXT);
    expect(files.get('sitemap.xml')!.match(/<url>/g)).toHaveLength(6);
  });

  it('leaves a page with an absent path out of the sitemap in every language', () => {
    const sitemap = siteFiles(PAGES, TODAY, new Set(['/stib/nl/fares/']), 'k1234567').get('sitemap.xml')!;
    expect(sitemap).toContain('/stib/nl/</loc>');
    expect(sitemap).not.toContain('fares');
  });

  it('writes the same bytes for the same pages, on another day too', () => {
    const files = siteFiles(PAGES, TODAY, new Set(), 'k1234567');
    expect(siteFiles(PAGES, new Date('2026-12-21T00:00:00Z'), new Set(), 'k1234567')).toEqual(files);
  });
});

describe('the IndexNow key', () => {
  it("is INDEXNOW_KEY, else the pipeline's default", () => {
    expect(renderConfig({ INDEXNOW_KEY: 'k1234567' }).indexnowKey).toBe('k1234567');
    expect(renderConfig({}).indexnowKey).toBe(INDEXNOW_KEY);
  });
});
