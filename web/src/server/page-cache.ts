// Rendered pages kept while the data they read is unchanged: each entry holds
// the ETag of every data path read during its render, except that a site's
// files are stood for by its index.json, whose hash covers all of them.
import { Lru } from './lru';
import { trackReads } from './reader';

interface CachedPage {
  status: number;
  headers: [string, string][];
  body: Uint8Array;
  deps: [string, string][];
}

/** The current ETag of a data path, "" when there is none. */
export type CurrentTag = (path: string) => Promise<string>;

export class PageCache {
  private pages: Lru<CachedPage>;

  constructor(
    maxBytes: number,
    private current: CurrentTag,
  ) {
    this.pages = new Lru(maxBytes);
  }

  get bytes(): number {
    return this.pages.bytes;
  }

  /** The page at `key` (its path, which carries its language), rendered by `render` unless cached and current. */
  async serve(key: string, render: () => Promise<Response>): Promise<Response> {
    const cached = this.pages.get(key);
    if (cached && (await this.fresh(cached))) {
      return respond(cached, 'HIT');
    }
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
      this.pages.delete(key);
      return rendered;
    }
    const { response, body } = rendered;
    let tracked = [...deps];
    if (index && indexTag) {
      tracked = [[index.path, indexTag], ...tracked.filter(([path]) => !path.startsWith(index.prefix))];
    }
    const page: CachedPage = { status: response.status, headers: [...response.headers], body, deps: tracked };
    this.pages.set(key, page, body.byteLength + 64 * page.deps.length);
    return respond(page, 'MISS');
  }

  private async fresh(page: CachedPage): Promise<boolean> {
    try {
      const tags = await Promise.all(page.deps.map(([path]) => this.current(path)));
      return tags.every((tag, i) => tag === page.deps[i][1]);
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

function respond(page: CachedPage, state: 'HIT' | 'MISS'): Response {
  const headers = new Headers(page.headers);
  headers.set('X-Page-Cache', state);
  return new Response(page.body.slice(), { status: page.status, headers });
}
