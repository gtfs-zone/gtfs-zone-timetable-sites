// The page server's own routes (/_data/, /_health, robots.txt, sitemaps, the
// IndexNow key file, old slugs' redirects) and its page cache. Paths under _
// are not pages in Astro, so they are answered here.
import { randomBytes } from 'node:crypto';

import { defineMiddleware } from 'astro:middleware';

import type { PageEntry } from '../../schema/site-data';
import { pagesData, redirectsData, siteFiles } from './data';
import { currentConfig, DATA_PREFIX, dataReader } from './server/config';
import { health } from './server/health';
import { PageCache } from './server/page-cache';
import { PagesOnDisk } from './server/page-disk';
import { prewarmLoop, RenderQueue } from './server/prewarm';
import { type DataProxy, diskProxy, httpProxy } from './server/proxy';
import { aliasRedirect } from './server/redirects';
import { seoRoute } from './server/seo';
import { siteFaresPages } from './views/fares-paths';

// A hash of the render code, set by astro.config.mjs: pages on disk from other code are dropped.
declare const __RENDER_VERSION__: string | undefined;
// Set by astro.config.mjs: false in the render step's build, which renders
// pages one by one and must not cache, proxy or prewarm.
declare const __PAGE_SERVER__: boolean | undefined;

let proxy: DataProxy | undefined;
let pages: PageCache | undefined;

// Background renders are requests to this server carrying this header, so they
// go through Astro like any page; only this process knows the token.
const RENDER_HEADER = 'x-page-render';
const renderToken = randomBytes(16).toString('hex');

// How often pages.json is looked at for a change, after a prewarm.
const PREWARM_CHECK_MS = 60_000;

function selfOrigin(): string {
  const host = process.env.HOST;
  const local = !host || host === '0.0.0.0' || host === '::' || host === 'true' ? '127.0.0.1' : host;
  return `http://${local.includes(':') ? `[${local}]` : local}:${process.env.PORT || 4321}`;
}

function pageCache(config: ReturnType<typeof currentConfig>): PageCache {
  const current = async (path: string) => (await dataReader().read(path))?.etag ?? '';
  if (!config.pageCacheDir) return new PageCache(config.pageCacheBytes, current);
  const version = typeof __RENDER_VERSION__ === 'string' ? __RENDER_VERSION__ : 'unversioned';
  const disk = new PagesOnDisk(config.pageCacheDir, version, config.pageCacheDiskBytes);
  const origin = selfOrigin();
  const queue = new RenderQueue(async (key) => {
    const response = await fetch(`${origin}${key}`, { headers: { [RENDER_HEADER]: renderToken } });
    await response.arrayBuffer();
  });
  const cache = new PageCache(config.pageCacheBytes, current, {
    disk,
    revalidate: (key) => void queue.render(key, true),
  });
  void disk
    .open()
    .catch((error) => console.warn(`[pages] ${config.pageCacheDir}: ${error}`))
    .then(() => {
      if (!config.prewarm) return;
      return prewarmLoop({
        pages: async () => {
          const doc = await dataReader().read('pages.json');
          return doc && { etag: doc.etag, pages: (doc.value as { pages: PageEntry[] }).pages };
        },
        state: (key) => cache.state(key),
        queue,
        wait: () => new Promise((resolve) => setTimeout(resolve, PREWARM_CHECK_MS).unref()),
      });
    })
    .catch((error) => console.warn(`[pages] prewarm stopped: ${error}`));
  return cache;
}

async function renders(slug: string, path: string): Promise<boolean> {
  if (path.endsWith('fares/')) return (await siteFaresPages(slug)).length > 0;
  return (await siteFiles(slug)) !== undefined;
}

export const onRequest = defineMiddleware(async (context, next) => {
  if (context.isPrerendered || (typeof __PAGE_SERVER__ === 'boolean' && !__PAGE_SERVER__)) return next();
  const { pathname } = context.url;
  const config = currentConfig();
  // Made on the first request of any kind, so the first readiness probe starts
  // the prewarm. None under `astro dev`: a cached page would outlive an edit.
  if (!import.meta.env.DEV) pages ??= pageCache(config);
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
  if (method !== 'GET' || !pages) return next();
  if (context.request.headers.get(RENDER_HEADER) === renderToken) {
    return pages.render(pathname, () => next());
  }
  return pages.serve(pathname, () => next());
});
