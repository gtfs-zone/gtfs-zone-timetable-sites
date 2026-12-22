// sitemap.xml, robots.txt and the IndexNow key file, answered by the page
// server from pages.json and its config.
import type { PageEntry } from '../../../schema/site-data';
import { ROBOTS_TXT, sitemapFiles } from '../sitemap';

export { pageListed, pageUrls, ROBOTS_TXT, SITEMAP_LIMITS, type SitemapLimits, sitemapFiles } from '../sitemap';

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
