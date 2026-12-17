// sitemap.xml, robots.txt and the IndexNow key file, answered by the page
// server from pages.json and its config.
import type { PageEntry } from '../../../schema/site-data';
import { BASE_URL } from '../paths';
import { downTooLong } from '../views/feed';

export interface SitemapLimits {
  urls: number;
  bytes: number;
}

// The protocol's caps per file; the byte slack covers the urlset's head and tail.
export const SITEMAP_LIMITS: SitemapLimits = { urls: 50_000, bytes: 50 * 2 ** 20 - 1024 };

const XML_HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n';
const URLSET =
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n';

function escape(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function pageUrl(path: string): string {
  return escape(encodeURI(`${BASE_URL}/${path}`));
}

/** Whether `page` is in the index on `today`: a stub down too long is not. */
export function pageListed(page: PageEntry, today: Date): boolean {
  return !page.downSince || !downTooLong(page.downSince, today);
}

/** A page's <url> element in each of its languages, each with every language and x-default as alternates. */
export function pageUrls(page: PageEntry): string[] {
  const alternates =
    page.paths.length < 2
      ? ''
      : [...page.paths, ['x-default', page.paths[0][1]]]
          .map(([lang, path]) => `<xhtml:link rel="alternate" hreflang="${escape(lang)}" href="${pageUrl(path)}"/>`)
          .join('');
  return page.paths.map(
    ([, path]) => `<url><loc>${pageUrl(path)}</loc><lastmod>${escape(page.lastmod)}</lastmod>${alternates}</url>\n`,
  );
}

interface Chunk {
  urls: string[];
  bytes: number;
  lastmod: string;
}

/**
 * The sitemap files by path from the site root, for the pages listed on
 * `today`: `sitemap.xml` alone, or past one file's limits an index over
 * `sitemaps/<n>.xml`.
 */
export function sitemapFiles(pages: PageEntry[], today: Date, limits = SITEMAP_LIMITS): Map<string, string> {
  const chunks: Chunk[] = [];
  let chunk: Chunk | undefined;
  for (const page of pages) {
    if (!pageListed(page, today)) continue;
    for (const url of pageUrls(page)) {
      const bytes = Buffer.byteLength(url);
      if (!chunk || chunk.urls.length >= limits.urls || chunk.bytes + bytes > limits.bytes) {
        chunk = { urls: [], bytes: 0, lastmod: '' };
        chunks.push(chunk);
      }
      chunk.urls.push(url);
      chunk.bytes += bytes;
      if (page.lastmod > chunk.lastmod) chunk.lastmod = page.lastmod;
    }
  }
  const urlset = (urls: string[]) => `${XML_HEAD}${URLSET}${urls.join('')}</urlset>\n`;
  if (chunks.length <= 1) {
    return new Map([['sitemap.xml', urlset(chunks[0]?.urls ?? [])]]);
  }
  const files = new Map<string, string>();
  const index = chunks.map((each, i) => {
    const path = `sitemaps/${i + 1}.xml`;
    files.set(path, urlset(each.urls));
    return `<sitemap><loc>${pageUrl(path)}</loc><lastmod>${each.lastmod}</lastmod></sitemap>\n`;
  });
  files.set(
    'sitemap.xml',
    `${XML_HEAD}<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${index.join('')}</sitemapindex>\n`,
  );
  return files;
}

export const ROBOTS_TXT = `User-agent: *\nAllow: /\nSitemap: ${BASE_URL}/sitemap.xml\n`;

let built: { pages: PageEntry[]; day: string; files: Map<string, string> } | undefined;

/** The sitemaps of `pages` on `today`, made again only when pages.json or the day changes. */
function sitemaps(pages: PageEntry[], today: Date): Map<string, string> {
  const day = today.toISOString().slice(0, 10);
  if (built?.pages !== pages || built.day !== day) {
    built = { pages, day, files: sitemapFiles(pages, today) };
  }
  return built.files;
}

export interface SeoOptions {
  indexnowKey?: string;
  /** pages.json's pages, the same array while the file is unchanged. */
  pages: () => Promise<PageEntry[] | undefined>;
  today?: Date;
}

/** The response for robots.txt, the IndexNow key file or a sitemap; undefined for any other path. */
export async function seoRoute(pathname: string, options: SeoOptions): Promise<Response | undefined> {
  const path = pathname.slice(1);
  if (path === 'robots.txt') {
    return text(ROBOTS_TXT, 'text/plain');
  }
  if (options.indexnowKey && path === `${options.indexnowKey}.txt`) {
    return text(options.indexnowKey, 'text/plain');
  }
  if (path !== 'sitemap.xml' && !/^sitemaps\/\d+\.xml$/.test(path)) {
    return undefined;
  }
  const pages = await options.pages();
  const body = pages && sitemaps(pages, options.today ?? new Date()).get(path);
  return body ? text(body, 'application/xml') : new Response('Not found', { status: 404 });
}

function text(body: string, type: string): Response {
  return new Response(body, { headers: { 'Content-Type': `${type}; charset=utf-8` } });
}
