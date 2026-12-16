// /_data/ through the page server, so the bucket's origin never reaches a page.
import { readFile, stat } from 'node:fs/promises';
import { extname, join } from 'node:path';

import { checkPath, USER_AGENT } from './reader';

export type DataProxy = (request: Request, pathname: string) => Promise<Response>;

const REQUEST_HEADERS = ['if-none-match', 'if-modified-since'];
const RESPONSE_HEADERS = ['etag', 'cache-control', 'content-type', 'last-modified'];

function notAllowed(): Response {
  return new Response(null, { status: 405, headers: { Allow: 'GET, HEAD' } });
}

function notFound(): Response {
  return new Response('Not found\n', { status: 404, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
}

/** Forwards GET and HEAD of `pathname` (under /_data/) to `origin`, with its caching headers and 304s. */
export function httpProxy(origin: string, fetchFn: typeof fetch = globalThis.fetch): DataProxy {
  return async (request, pathname) => {
    if (request.method !== 'GET' && request.method !== 'HEAD') return notAllowed();
    if (!pathname.startsWith('/_data/')) return notFound();
    const headers = new Headers({ 'User-Agent': USER_AGENT });
    for (const name of REQUEST_HEADERS) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    let upstream: Response;
    try {
      upstream = await fetchFn(`${origin}${pathname}`, { method: request.method, headers });
    } catch (error) {
      console.warn(`[data] proxy ${pathname}: ${String(error)}`);
      return new Response(null, { status: 502 });
    }
    if (upstream.status === 404 || upstream.status === 403) {
      await upstream.body?.cancel();
      return notFound();
    }
    if (upstream.status !== 200 && upstream.status !== 304) {
      await upstream.body?.cancel();
      return new Response(null, { status: 502 });
    }
    // fetch decodes the body, so Content-Encoding and Content-Length are not passed on.
    const out = new Headers();
    for (const name of RESPONSE_HEADERS) {
      const value = upstream.headers.get(name);
      if (value) out.set(name, value);
    }
    const body = upstream.status === 304 || request.method === 'HEAD' ? null : upstream.body;
    return new Response(body, { status: upstream.status, headers: out });
  };
}

const TYPES: Record<string, string> = {
  '.json': 'application/json',
  '.geojson': 'application/geo+json',
  '.pmtiles': 'application/octet-stream',
};

/** Serves `/${prefix}<path>` from `dir`, for `pnpm dev` without a bucket. */
export function diskProxy(dir: string, prefix: string): DataProxy {
  return async (request, pathname) => {
    if (request.method !== 'GET' && request.method !== 'HEAD') return notAllowed();
    const path = pathname.startsWith(`/${prefix}`) ? pathname.slice(prefix.length + 1) : '';
    try {
      checkPath(path);
    } catch {
      return notFound();
    }
    const file = join(dir, path);
    let info;
    try {
      info = await stat(file);
    } catch {
      return notFound();
    }
    if (!info.isFile()) return notFound();
    const etag = `"${Math.trunc(info.mtimeMs).toString(36)}-${info.size.toString(36)}"`;
    const headers = new Headers({
      ETag: etag,
      'Cache-Control': 'no-cache',
      'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream',
    });
    if (request.headers.get('if-none-match') === etag) {
      return new Response(null, { status: 304, headers });
    }
    const body = request.method === 'HEAD' ? null : await readFile(file);
    return new Response(body, { status: 200, headers });
  };
}
