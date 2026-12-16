// The page server's own routes (/_data/, /_health) and its page cache. Paths
// under _ are not pages in Astro, so they are answered here.
import { defineMiddleware } from 'astro:middleware';

import { currentConfig, DATA_PREFIX, dataReader } from './server/config';
import { health } from './server/health';
import { PageCache } from './server/page-cache';
import { type DataProxy, diskProxy, httpProxy } from './server/proxy';

let proxy: DataProxy | undefined;
let pages: PageCache | undefined;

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
  // A cached page would outlive an edit to its components under `astro dev`.
  if (context.request.method !== 'GET' || import.meta.env.DEV) return next();
  pages ??= new PageCache(config.pageCacheBytes, async (path) => (await dataReader().read(path))?.etag ?? '');
  return pages.serve(pathname, () => next());
});
