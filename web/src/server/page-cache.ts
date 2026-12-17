// Rendered pages kept while the data they read is unchanged: each entry holds
// the ETag of every data path read during its render, except that a site's
// files are stood for by its index.json, whose hash covers all of them.
// Pages sit in memory and, with a PagesOnDisk, on disk across restarts.
import { Lru } from './lru';
import type { PagesOnDisk } from './page-disk';
import { trackReads } from './reader';

export interface CachedPage {
  status: number;
  headers: [string, string][];
  body: Uint8Array;
  deps: [string, string][];
}

/** The current ETag of a data path, "" when there is none. */
export type CurrentTag = (path: string) => Promise<string>;

export type PageState = 'fresh' | 'stale' | 'missing';

export interface PageCacheOptions {
  disk?: PagesOnDisk;
  /**
   * Renders `key` again off the request path. With it a stale page is served
   * as it is while this runs; without it the request waits for a new render.
   */
  revalidate?: (key: string) => void;
}

export class PageCache {
  private pages: Lru<CachedPage>;
  private disk?: PagesOnDisk;
  private revalidate?: (key: string) => void;

  constructor(
    maxBytes: number,
    private current: CurrentTag,
    options: PageCacheOptions = {},
  ) {
    this.pages = new Lru(maxBytes);
    this.disk = options.disk;
    this.revalidate = options.revalidate;
  }

  get bytes(): number {
    return this.pages.bytes;
  }

  /** The page at `key` (its path, which carries its language), rendered by `render` unless cached and current. */
  async serve(key: string, render: () => Promise<Response>): Promise<Response> {
    const cached = await this.lookup(key);
    if (cached) {
      if (await this.fresh(cached.deps)) return respond(cached, 'HIT');
      if (this.revalidate) {
        this.revalidate(key);
        return respond(cached, 'STALE');
      }
    }
    return this.render(key, render);
  }

  /** Renders the page at `key` now and keeps it, whatever is cached. */
  async render(key: string, render: () => Promise<Response>): Promise<Response> {
    const index = siteIndex(key);
    // Read before the render, so a change during it makes the next request render again.
    const indexTag = index ? await this.current(index.path).catch(() => '') : '';
    const deps = new Map<string, string>();
    // The body is read inside the tracked call: a page renders as its stream is pulled.
    const rendered = await trackReads(deps, async () => {
      const response = await render();
      if (response.status !== 200 || !response.headers.get('content-type')?.startsWith('text/html')) {
        return response;
      }
      return { response, body: new Uint8Array(await response.arrayBuffer()) };
    });
    if (rendered instanceof Response) {
      // Passed on untouched: Astro answers a page's bodiless 404 with the 404 page.
      await this.forget(key);
      return rendered;
    }
    const { response, body } = rendered;
    let tracked = [...deps];
    if (index && indexTag) {
      tracked = [[index.path, indexTag], ...tracked.filter(([path]) => !path.startsWith(index.prefix))];
    }
    const page: CachedPage = { status: response.status, headers: [...response.headers], body, deps: tracked };
    this.keep(key, page);
    if (this.disk) {
      await this.disk.write(key, page).catch((error) => console.warn(`[pages] ${key}: not written: ${error}`));
    }
    return respond(page, 'MISS');
  }

  /** Whether the page at `key` is cached and current, without reading its body from disk. */
  async state(key: string): Promise<PageState> {
    const deps = this.pages.get(key)?.deps ?? this.disk?.deps(key);
    if (!deps) return 'missing';
    return (await this.fresh(deps)) ? 'fresh' : 'stale';
  }

  private async lookup(key: string): Promise<CachedPage | undefined> {
    const page = this.pages.get(key);
    if (page || !this.disk) return page;
    const stored = await this.disk.read(key);
    if (stored) this.keep(key, stored);
    return stored;
  }

  private keep(key: string, page: CachedPage): void {
    this.pages.set(key, page, page.body.byteLength + 64 * page.deps.length);
  }

  private async forget(key: string): Promise<void> {
    this.pages.delete(key);
    await this.disk?.delete(key);
  }

  private async fresh(deps: [string, string][]): Promise<boolean> {
    try {
      const tags = await Promise.all(deps.map(([path]) => this.current(path)));
      return tags.every((tag, i) => tag === deps[i][1]);
    } catch {
      return false;
    }
  }
}

/** The index.json of the site a page path's first segment names, if it could name one. */
function siteIndex(key: string): { prefix: string; path: string } | undefined {
  const segment = /^\/([^/]+)\//.exec(key)?.[1];
  if (!segment) return undefined;
  let slug: string;
  try {
    slug = decodeURIComponent(segment);
  } catch {
    return undefined;
  }
  if (slug.includes('/') || slug.includes('\\') || slug === '.' || slug === '..') return undefined;
  return { prefix: `${slug}/`, path: `${slug}/index.json` };
}

function respond(page: CachedPage, state: 'HIT' | 'MISS' | 'STALE'): Response {
  const headers = new Headers(page.headers);
  headers.set('X-Page-Cache', state);
  return new Response(page.body.slice(), { status: page.status, headers });
}
