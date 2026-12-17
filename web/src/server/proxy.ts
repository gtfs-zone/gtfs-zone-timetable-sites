// /_data/ through the page server, so the bucket's origin never reaches a page.
import { readFile, stat } from 'node:fs/promises';
import { extname, join } from 'node:path';

import { checkPath, USER_AGENT } from './reader';

export type DataProxy = (request: Request, pathname: string) => Promise<Response>;

const REQUEST_HEADERS = ['if-none-match', 'if-modified-since', 'range', 'if-range'];
const RESPONSE_HEADERS = ['etag', 'cache-control', 'content-type', 'last-modified', 'accept-ranges'];
const RANGE_HEADERS = ['content-range', 'content-length'];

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
    // Byte offsets count the stored bytes: a range of a compressed body would
    // be decoded by fetch into bytes that match neither offset nor length.
    if (headers.has('range')) headers.set('accept-encoding', 'identity');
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
    const partial = upstream.status === 206 || upstream.status === 416;
    if (upstream.status !== 200 && upstream.status !== 304 && !partial) {
      await upstream.body?.cancel();
      return new Response(null, { status: 502 });
    }
    // fetch decodes a whole body, so its Content-Encoding and Content-Length are
    // not passed on; a range is asked for unencoded, so its length holds.
    const out = new Headers();
    for (const name of partial ? [...RESPONSE_HEADERS, ...RANGE_HEADERS] : RESPONSE_HEADERS) {
      const value = upstream.headers.get(name);
      if (value) out.set(name, value);
    }
    if (upstream.status === 304 || upstream.status === 416 || request.method === 'HEAD') {
      await upstream.body?.cancel();
      return new Response(null, { status: upstream.status, headers: out });
    }
    return new Response(upstream.body, { status: upstream.status, headers: out });
  };
}

const TYPES: Record<string, string> = {
  '.json': 'application/json',
  '.geojson': 'application/geo+json',
  '.pmtiles': 'application/octet-stream',
};

/** The inclusive bounds of a single `bytes=` range; null means the whole file (multiple ranges included). */
export function byteRange(header: string | null, size: number): [number, number] | 'unsatisfiable' | null {
  const match = header?.match(/^bytes=(\d*)-(\d*)$/);
  if (!match || (match[1] === '' && match[2] === '')) return null;
  let start: number;
  let end: number;
  if (match[1] === '') {
    start = Math.max(0, size - Number(match[2]));
    end = size - 1;
  } else {
    start = Number(match[1]);
    end = match[2] === '' ? size - 1 : Math.min(Number(match[2]), size - 1);
  }
  return start > end || start >= size ? 'unsatisfiable' : [start, end];
}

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
    headers.set('Accept-Ranges', 'bytes');
    const range = byteRange(request.headers.get('range'), info.size);
    if (range === 'unsatisfiable') {
      headers.set('Content-Range', `bytes */${info.size}`);
      return new Response(null, { status: 416, headers });
    }
    const whole = request.method === 'HEAD' ? null : await readFile(file);
    if (!range) return new Response(whole, { status: 200, headers });
    const [start, end] = range;
    headers.set('Content-Range', `bytes ${start}-${end}/${info.size}`);
    return new Response(whole?.subarray(start, end + 1) ?? null, { status: 206, headers });
  };
}
