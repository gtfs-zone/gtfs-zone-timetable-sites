// The page server's own routes (/_data/, /_health, robots.txt, sitemaps, the
// IndexNow key file, old slugs' redirects) and its page cache. Paths under _
// are not pages in Astro, so they are answered here.
import { defineMiddleware } from 'astro:middleware';

import { pagesData, redirectsData, siteFiles } from './data';
import { currentConfig, DATA_PREFIX, dataReader } from './server/config';
import { health } from './server/health';
import { PageCache } from './server/page-cache';
import { type DataProxy, diskProxy, httpProxy } from './server/proxy';
import { aliasRedirect } from './server/redirects';
import { seoRoute } from './server/seo';
import { siteFaresPages } from './views/fares-paths';

let proxy: DataProxy | undefined;
let pages: PageCache | undefined;

async function renders(slug: string, path: string): Promise<boolean> {
  if (path.endsWith('fares/')) return (await siteFaresPages(slug)).length > 0;
  return (await siteFiles(slug)) !== undefined;
}

export const onRequest = defineMiddleware(async (context, next) => {
  if (context.isPrerendered) return next();
  const { pathname } = context.url;
  const config = currentConfig();
  if (pathname.startsWith('/_data/')) {
    proxy ??= config.dataOrigin ? httpProxy(config.dataOrigin) : diskProxy(config.dataDir, DATA_PREFIX);
    return proxy(context.request, pathname);
  }
  if (pathname === '/_health' || pathname === '/_health/') {
    return health(dataReader());
  }
  const { method } = context.request;
  if (method !== 'GET' && method !== 'HEAD') return next();
  const route =
    (await seoRoute(pathname, { indexnowKey: config.indexnowKey, pages: pagesData })) ??
    (await aliasRedirect(context.url, { aliases: redirectsData, renders }));
  if (route) return route;
  // A cached page would outlive an edit to its components under `astro dev`.
  if (method !== 'GET' || import.meta.env.DEV) return next();
  pages ??= new PageCache(config.pageCacheBytes, async (path) => (await dataReader().read(path))?.etag ?? '');
  return pages.serve(pathname, () => next());
});
