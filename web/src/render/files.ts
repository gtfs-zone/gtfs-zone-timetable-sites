// What the render step writes besides pages: the sitemaps, robots.txt and
// the IndexNow key file.
import type { PageEntry } from '../../../schema/site-data';
import { ROBOTS_TXT, sitemapFiles } from '../sitemap';
import { type ManifestPage, urlPath } from './plan';

/**
 * The URL paths with no page in the bucket after a run: those answered with
 * another status than 200, and those of `tried` that did not render and have
 * no entry in `pages`, so no stored copy either.
 */
export function absentPaths(pages: Record<string, ManifestPage>, tried: Iterable<string>): Set<string> {
  const absent = new Set(Object.keys(pages).filter((path) => pages[path].status !== 200));
  for (const path of tried) {
    if (!Object.hasOwn(pages, path)) absent.add(path);
  }
  return absent;
}

/**
 * The files by key. A page of pages.json with a path in `absent` is left out
 * of the sitemaps, with its other languages.
 */
export function siteFiles(
  pages: PageEntry[],
  today: Date,
  absent: Set<string>,
  indexnowKey: string,
): Map<string, string> {
  const listed = pages.filter((page) => !page.paths.some(([, path]) => absent.has(urlPath(path))));
  const files = sitemapFiles(listed, today);
  files.set('robots.txt', ROBOTS_TXT);
  files.set(`${indexnowKey}.txt`, indexnowKey);
  return files;
}
