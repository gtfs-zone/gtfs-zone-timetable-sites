import { describe, expect, it, vi } from 'vitest';

import type { PageEntry } from '../../schema/site-data';
import { aliasRedirect } from '../src/server/redirects';
import { pageUrls, ROBOTS_TXT, seoRoute, sitemapFiles } from '../src/server/seo';

const TODAY = new Date('2026-12-17T12:00:00Z');

const PAGES: PageEntry[] = [
  { paths: [['en', ''], ['de', 'lang/de/']], lastmod: '2026-12-01' },
  { paths: [['fr', 'stm/'], ['en', 'stm/en/']], lastmod: '2026-12-10' },
  { paths: [['en', 'gone/']], lastmod: '2026-01-02', downSince: '2026-09-01' },
  { paths: [['en', 'flaky/']], lastmod: '2026-12-15', downSince: '2026-10-01' },
];

describe('sitemapFiles', () => {
  it('lists each page in each language with its lastmod and alternates, one file under the limits', () => {
    const files = sitemapFiles(PAGES, TODAY);
    expect([...files.keys()]).toEqual(['sitemap.xml']);
    const xml = files.get('sitemap.xml')!;
    expect(xml).toContain('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">');
    expect(xml).toContain(
      '<url><loc>https://sites.gtfs.zone/stm/en/</loc><lastmod>2026-12-10</lastmod>' +
        '<xhtml:link rel="alternate" hreflang="fr" href="https://sites.gtfs.zone/stm/"/>' +
        '<xhtml:link rel="alternate" hreflang="en" href="https://sites.gtfs.zone/stm/en/"/>' +
        '<xhtml:link rel="alternate" hreflang="x-default" href="https://sites.gtfs.zone/stm/"/></url>',
    );
    expect(xml).toContain('<loc>https://sites.gtfs.zone/</loc>');
    expect(xml).toContain('<url><loc>https://sites.gtfs.zone/flaky/</loc><lastmod>2026-12-15</lastmod></url>');
    expect(xml.match(/<url>/g)).toHaveLength(5);
  });

  it('leaves out a stub down for over 90 days', () => {
    expect(sitemapFiles(PAGES, TODAY).get('sitemap.xml')).not.toContain('/gone/');
    expect(sitemapFiles(PAGES, new Date('2026-11-29T00:00:00Z')).get('sitemap.xml')).toContain('/gone/');
  });

  it('splits past the limits into an index over child sitemaps', () => {
    const files = sitemapFiles(PAGES, TODAY, { urls: 2, bytes: 1 << 20 });
    expect([...files.keys()].sort()).toEqual(['sitemap.xml', 'sitemaps/1.xml', 'sitemaps/2.xml', 'sitemaps/3.xml']);
    const index = files.get('sitemap.xml')!;
    expect(index).toContain('<sitemapindex');
    expect(index).toContain('<sitemap><loc>https://sites.gtfs.zone/sitemaps/1.xml</loc><lastmod>2026-12-01</lastmod></sitemap>');
    expect(index).toContain('<sitemap><loc>https://sites.gtfs.zone/sitemaps/3.xml</loc><lastmod>2026-12-15</lastmod></sitemap>');
    const bytes = Buffer.byteLength(pageUrls(PAGES[0])[0]);
    expect(sitemapFiles(PAGES, TODAY, { urls: 100, bytes }).size).toBe(6);
  });

  it('encodes and escapes URLs', () => {
    const [url] = pageUrls({ paths: [['ja', 'tōkyō/']], lastmod: '2026-12-01' });
    expect(url).toContain('<loc>https://sites.gtfs.zone/t%C5%8Dky%C5%8D/</loc>');
  });
});

describe('seoRoute', () => {
  const options = { indexnowKey: 'abcd1234', pages: async () => PAGES, today: TODAY };

  it('serves robots.txt, the IndexNow key and the sitemaps, nothing else', async () => {
    const robots = await seoRoute('/robots.txt', options);
    expect(await robots!.text()).toBe(ROBOTS_TXT);
    expect(ROBOTS_TXT).toBe('User-agent: *\nAllow: /\nSitemap: https://sites.gtfs.zone/sitemap.xml\n');
    const key = await seoRoute('/abcd1234.txt', options);
    expect(await key!.text()).toBe('abcd1234');
    expect(key!.headers.get('content-type')).toBe('text/plain; charset=utf-8');
    const sitemap = await seoRoute('/sitemap.xml', options);
    expect(sitemap!.headers.get('content-type')).toBe('application/xml; charset=utf-8');
    expect(await sitemap!.text()).toContain('<urlset');
    expect((await seoRoute('/sitemaps/1.xml', options))!.status).toBe(404);
    expect(await seoRoute('/other.txt', options)).toBeUndefined();
    expect(await seoRoute('/stm/', options)).toBeUndefined();
  });

  it('answers 404 for the sitemap without pages.json', async () => {
    expect((await seoRoute('/sitemap.xml', { ...options, pages: async () => undefined }))!.status).toBe(404);
  });
});

describe('aliasRedirect', () => {
  const aliases = async () => ({ old: { to: 'new', paths: ['', 'fr/', 'fares/', 'fr/fares/'] } });

  it("sends an old slug's pages to the same page under the current slug", async () => {
    const renders = vi.fn(async () => true);
    const redirect = await aliasRedirect(new URL('https://s.test/old/fr/fares/?a=1'), { aliases, renders });
    expect(redirect!.status).toBe(301);
    expect(redirect!.headers.get('location')).toBe('/new/fr/fares/?a=1');
    expect(renders).toHaveBeenCalledWith('new', 'fr/fares/');
    expect((await aliasRedirect(new URL('https://s.test/old/'), { aliases, renders }))!.headers.get('location')).toBe('/new/');
    expect((await aliasRedirect(new URL('https://s.test/old'), { aliases, renders }))!.headers.get('location')).toBe('/new/');
  });

  it('leaves alone other paths and a target that does not render', async () => {
    const renders = async (_slug: string, path: string) => !path.endsWith('fares/');
    expect(await aliasRedirect(new URL('https://s.test/old/fares/'), { aliases, renders })).toBeUndefined();
    expect(await aliasRedirect(new URL('https://s.test/old/de/'), { aliases, renders })).toBeUndefined();
    expect(await aliasRedirect(new URL('https://s.test/new/'), { aliases, renders })).toBeUndefined();
    expect(await aliasRedirect(new URL('https://s.test/constructor/'), { aliases, renders })).toBeUndefined();
    expect(await aliasRedirect(new URL('https://s.test/'), { aliases, renders })).toBeUndefined();
  });
});
