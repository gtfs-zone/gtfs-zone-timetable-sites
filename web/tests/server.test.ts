import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { describe, expect, it, vi } from 'vitest';

import { health } from '../src/server/health';
import { PageCache } from '../src/server/page-cache';
import { diskProxy, httpProxy } from '../src/server/proxy';
import { type DataDoc, recordRead } from '../src/server/reader';

describe('httpProxy', () => {
  function upstream(response: Response) {
    const fetch = vi.fn(async (_url: string | URL | Request, _init?: RequestInit) => response);
    return { fetch, proxy: httpProxy('https://bucket.test', fetch as unknown as typeof globalThis.fetch) };
  }

  it('passes the body and caching headers, not the encoding', async () => {
    const { fetch, proxy } = upstream(
      new Response('{"a":1}', {
        headers: {
          ETag: '"e"',
          'Cache-Control': 'max-age=60',
          'Content-Type': 'application/json',
          'Content-Encoding': 'gzip',
          'X-Amz-Request-Id': 'x',
        },
      }),
    );
    const response = await proxy(new Request('https://sites.test/_data/v1/root.json'), '/_data/v1/root.json');
    expect(fetch.mock.calls[0][0]).toBe('https://bucket.test/_data/v1/root.json');
    expect(response.status).toBe(200);
    expect(await response.text()).toBe('{"a":1}');
    expect(Object.fromEntries(response.headers)).toEqual({
      etag: '"e"',
      'cache-control': 'max-age=60',
      'content-type': 'application/json',
    });
  });

  it('forwards the validators and passes a 304 on', async () => {
    const { fetch, proxy } = upstream(new Response(null, { status: 304, headers: { ETag: '"e"' } }));
    const request = new Request('https://sites.test/_data/v1/root.json', { headers: { 'If-None-Match': '"e"', Cookie: 'c' } });
    const response = await proxy(request, '/_data/v1/root.json');
    const sent = new Headers(fetch.mock.calls[0][1]!.headers);
    expect(sent.get('if-none-match')).toBe('"e"');
    expect(sent.get('cookie')).toBeNull();
    expect(response.status).toBe(304);
    expect(response.headers.get('etag')).toBe('"e"');
  });

  it('forwards a range unencoded and passes the 206 with its range headers', async () => {
    const { fetch, proxy } = upstream(
      new Response('PMTiles', {
        status: 206,
        headers: {
          ETag: '"e"',
          'Accept-Ranges': 'bytes',
          'Content-Range': 'bytes 0-6/252618626',
          'Content-Length': '7',
          'Content-Type': 'application/vnd.pmtiles',
        },
      }),
    );
    const request = new Request('https://sites.test/_data/v1/routes.pmtiles', {
      headers: { Range: 'bytes=0-6', 'If-Range': '"e"' },
    });
    const response = await proxy(request, '/_data/v1/routes.pmtiles');
    const sent = new Headers(fetch.mock.calls[0][1]!.headers);
    expect(sent.get('range')).toBe('bytes=0-6');
    expect(sent.get('if-range')).toBe('"e"');
    expect(sent.get('accept-encoding')).toBe('identity');
    expect(response.status).toBe(206);
    expect(response.headers.get('content-range')).toBe('bytes 0-6/252618626');
    expect(response.headers.get('content-length')).toBe('7');
    expect(response.headers.get('accept-ranges')).toBe('bytes');
    expect(await response.text()).toBe('PMTiles');
  });

  it('passes a 416 on without a body', async () => {
    const { proxy } = upstream(new Response('bad', { status: 416, headers: { 'Content-Range': 'bytes */10' } }));
    const request = new Request('https://s.test/_data/x', { headers: { Range: 'bytes=20-' } });
    const response = await proxy(request, '/_data/x');
    expect(response.status).toBe(416);
    expect(response.headers.get('content-range')).toBe('bytes */10');
    expect(response.body).toBeNull();
  });

  it('answers 404 for missing, 502 for a bucket error, 405 for a POST', async () => {
    expect((await upstream(new Response('', { status: 404 })).proxy(new Request('https://s.test/_data/x'), '/_data/x')).status).toBe(404);
    expect((await upstream(new Response('', { status: 500 })).proxy(new Request('https://s.test/_data/x'), '/_data/x')).status).toBe(502);
    const post = new Request('https://s.test/_data/x', { method: 'POST' });
    expect((await upstream(new Response('')).proxy(post, '/_data/x')).status).toBe(405);
  });
});

describe('diskProxy', () => {
  it('serves files under the prefix with an ETag and 304', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'proxy-'));
    writeFileSync(join(dir, 'root.json'), '{}');
    const proxy = diskProxy(dir, '_data/v1/');
    const first = await proxy(new Request('https://s.test/_data/v1/root.json'), '/_data/v1/root.json');
    expect(first.status).toBe(200);
    expect(first.headers.get('content-type')).toBe('application/json');
    const etag = first.headers.get('etag')!;
    const again = new Request('https://s.test/_data/v1/root.json', { headers: { 'If-None-Match': etag } });
    expect((await proxy(again, '/_data/v1/root.json')).status).toBe(304);
    expect((await proxy(new Request('https://s.test/_data/v0/root.json'), '/_data/v0/root.json')).status).toBe(404);
    expect((await proxy(new Request('https://s.test/_data/v1/a/../b'), '/_data/v1/a/../b')).status).toBe(404);
  });

  it('serves byte ranges', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'proxy-'));
    writeFileSync(join(dir, 'routes.pmtiles'), '0123456789');
    const proxy = diskProxy(dir, '_data/v1/');
    const get = (range: string) =>
      proxy(new Request('https://s.test/_data/v1/routes.pmtiles', { headers: { Range: range } }), '/_data/v1/routes.pmtiles');
    const first = await get('bytes=2-4');
    expect(first.status).toBe(206);
    expect(first.headers.get('content-range')).toBe('bytes 2-4/10');
    expect(await first.text()).toBe('234');
    expect(await (await get('bytes=7-')).text()).toBe('789');
    expect(await (await get('bytes=-2')).text()).toBe('89');
    expect(await (await get('bytes=8-99')).text()).toBe('89');
    expect((await get('bytes=10-')).status).toBe(416);
    expect((await get('bytes=0-1,4-5')).status).toBe(200);
  });
});

describe('PageCache', () => {
  function setup() {
    const tags = new Map<string, string>([['root.json', '"r1"']]);
    const cache = new PageCache(1 << 20, async (path) => tags.get(path) ?? '');
    let renders = 0;
    const render = async () => {
      renders++;
      const etag = tags.get('root.json')!;
      recordRead('root.json', { value: {}, etag } as DataDoc);
      recordRead('x/fares.json', undefined);
      return new Response(`<p>${renders}</p>`, { headers: { 'Content-Type': 'text/html' } });
    };
    return { tags, cache, render, count: () => renders };
  }

  it('serves a page again while its data is unchanged', async () => {
    const { cache, render, count } = setup();
    const first = await cache.serve('/', render);
    expect(first.headers.get('x-page-cache')).toBe('MISS');
    const second = await cache.serve('/', render);
    expect(second.headers.get('x-page-cache')).toBe('HIT');
    expect(await second.text()).toBe('<p>1</p>');
    expect(count()).toBe(1);
  });

  it('renders again when a data ETag changes or a missing file appears', async () => {
    const { tags, cache, render, count } = setup();
    await cache.serve('/', render);
    tags.set('root.json', '"r2"');
    expect(await (await cache.serve('/', render)).text()).toBe('<p>2</p>');
    tags.set('x/fares.json', '"f"');
    await cache.serve('/', render);
    expect(count()).toBe(3);
  });

  it('keeps pages apart by path and caches no error', async () => {
    const { cache, render, count } = setup();
    await cache.serve('/', render);
    await cache.serve('/lang/de/', render);
    expect(count()).toBe(2);
    const missing = async () => new Response(null, { status: 404 });
    await cache.serve('/nope/', missing);
    await cache.serve('/nope/', missing);
    expect(cache.bytes).toBeGreaterThan(0);
    const again = await cache.serve('/nope/', missing);
    expect(again.headers.get('x-page-cache')).toBeNull();
    expect(again.body).toBeNull();
  });
});

describe('PageCache on a site page', () => {
  function setup() {
    const tags = new Map<string, string>([
      ['root.json', '"r1"'],
      ['x/index.json', '"i1"'],
      ['x/catalog.json', '"c1"'],
      ['x/routes/a.json', '"a1"'],
    ]);
    const asked: string[] = [];
    const cache = new PageCache(1 << 20, async (path) => {
      asked.push(path);
      return tags.get(path) ?? '';
    });
    let renders = 0;
    const render = async () => {
      renders++;
      for (const path of ['root.json', 'x/catalog.json', 'x/routes/a.json']) {
        recordRead(path, { value: {}, etag: tags.get(path)! } as DataDoc);
      }
      return new Response(`<p>${renders}</p>`, { headers: { 'Content-Type': 'text/html' } });
    };
    return { tags, asked, cache, render, count: () => renders };
  }

  it("checks the site's index.json and the files outside the site, not each site file", async () => {
    const { tags, asked, cache, render, count } = setup();
    await cache.serve('/x/fr/', render);
    asked.length = 0;
    expect((await cache.serve('/x/fr/', render)).headers.get('x-page-cache')).toBe('HIT');
    expect(asked.sort()).toEqual(['root.json', 'x/index.json']);
    tags.set('x/index.json', '"i2"');
    await cache.serve('/x/fr/', render);
    tags.set('root.json', '"r2"');
    await cache.serve('/x/fr/', render);
    expect(count()).toBe(3);
  });

  it('checks every file of a site without index.json', async () => {
    const { tags, asked, cache, render, count } = setup();
    tags.delete('x/index.json');
    await cache.serve('/x/', render);
    asked.length = 0;
    await cache.serve('/x/', render);
    expect(asked.sort()).toEqual(['root.json', 'x/catalog.json', 'x/routes/a.json']);
    tags.set('x/routes/a.json', '"a2"');
    await cache.serve('/x/', render);
    expect(count()).toBe(2);
  });
});

describe('health', () => {
  it('is up with root.json and down without it or on an error', async () => {
    const doc = { value: {}, etag: '"r"', hash: '' };
    expect((await health({ read: async () => doc })).status).toBe(200);
    expect((await health({ read: async () => undefined })).status).toBe(503);
    expect((await health({ read: async () => { throw new Error('x'); } })).status).toBe(503);
  });
});
