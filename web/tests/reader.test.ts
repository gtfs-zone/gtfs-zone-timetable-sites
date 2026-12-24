import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, describe, expect, it, vi } from 'vitest';

import { DATA_SCHEMA } from '../../schema/site-data';
import { dataUrl, rootData, siteData, siteFiles, siteSlugs } from '../src/data';
import { DATA_PREFIX, serverConfig, setDataReader } from '../src/server/config';
import { Lru } from '../src/server/lru';
import { checkPath, diskReader, httpReader, sha256, trackReads } from '../src/server/reader';

const BASE = 'https://bucket.test/_data/v1/';

interface Doc {
  body: string;
  etag?: string;
}

/** A bucket: documents by path, answering conditional GETs, counting requests. */
function fakeBucket(docs: Record<string, Doc | number>) {
  const requests: { path: string; ifNoneMatch: string | null }[] = [];
  const fetch = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
    const url = new URL(String(input));
    const path = url.pathname.replace('/_data/v1/', '');
    const ifNoneMatch = new Headers(init?.headers).get('if-none-match');
    requests.push({ path, ifNoneMatch });
    const doc = docs[path];
    if (doc === undefined) return new Response('no', { status: 404 });
    if (typeof doc === 'number') return new Response('err', { status: doc });
    if (doc.etag && ifNoneMatch === doc.etag) return new Response(null, { status: 304 });
    return new Response(doc.body, { status: 200, headers: doc.etag ? { ETag: doc.etag } : {} });
  });
  return { fetch: fetch as unknown as typeof globalThis.fetch, requests, docs };
}

describe('Lru', () => {
  it('drops the least recently used past its bytes', () => {
    const lru = new Lru<string>(10);
    lru.set('a', 'a', 4);
    lru.set('b', 'b', 4);
    lru.get('a');
    lru.set('c', 'c', 4);
    expect(lru.get('b')).toBeUndefined();
    expect(lru.get('a')).toBe('a');
    expect(lru.get('c')).toBe('c');
    expect(lru.bytes).toBe(8);
  });

  it('keeps nothing larger than itself', () => {
    const lru = new Lru<string>(10);
    lru.set('a', 'a', 11);
    expect(lru.size).toBe(0);
  });
});

describe('checkPath', () => {
  it.each(['', '/root.json', 'a/../b', 'a//b', './a', 'a\\b'])('rejects %j', (path) => {
    expect(() => checkPath(path)).toThrow();
  });

  it('takes a nested path', () => {
    expect(() => checkPath('mbta/routes/red.json')).not.toThrow();
  });
});

describe('httpReader', () => {
  it('serves from memory within max age, then revalidates with the ETag', async () => {
    const bucket = fakeBucket({ 'root.json': { body: '{"a":1}', etag: '"e1"' } });
    let now = 0;
    const reader = httpReader({ base: BASE, fetch: bucket.fetch, maxAge: 1000, now: () => now });
    expect(await reader.read('root.json')).toEqual({ value: { a: 1 }, etag: '"e1"', hash: sha256('{"a":1}') });
    now = 500;
    await reader.read('root.json');
    expect(bucket.requests).toHaveLength(1);
    now = 1500;
    const doc = await reader.read('root.json');
    expect(bucket.requests[1]).toEqual({ path: 'root.json', ifNoneMatch: '"e1"' });
    expect(doc?.value).toEqual({ a: 1 });
    bucket.docs['root.json'] = { body: '{"a":2}', etag: '"e2"' };
    now = 3000;
    expect(await reader.read('root.json')).toEqual({ value: { a: 2 }, etag: '"e2"', hash: sha256('{"a":2}') });
  });

  it('caches a missing document as undefined', async () => {
    const bucket = fakeBucket({});
    const reader = httpReader({ base: BASE, fetch: bucket.fetch, now: () => 0 });
    expect(await reader.read('x/catalog.json')).toBeUndefined();
    expect(await reader.read('x/catalog.json')).toBeUndefined();
    expect(bucket.requests).toHaveLength(1);
  });

  it('shares one request between concurrent reads', async () => {
    const bucket = fakeBucket({ 'root.json': { body: '{}', etag: '"e"' } });
    const reader = httpReader({ base: BASE, fetch: bucket.fetch });
    await Promise.all([reader.read('root.json'), reader.read('root.json')]);
    expect(bucket.requests).toHaveLength(1);
  });

  it('keeps serving the cached copy when the bucket fails, and throws with none', async () => {
    const bucket = fakeBucket({ 'root.json': { body: '{"a":1}', etag: '"e"' } });
    let now = 0;
    const reader = httpReader({ base: BASE, fetch: bucket.fetch, maxAge: 10, now: () => now });
    await reader.read('root.json');
    bucket.docs['root.json'] = 500;
    now = 100;
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    expect((await reader.read('root.json'))?.value).toEqual({ a: 1 });
    warn.mockRestore();
    bucket.docs['other.json'] = 500;
    await expect(reader.read('other.json')).rejects.toThrow('HTTP 500');
  });

  it('makes an ETag from the body when the bucket sends none', async () => {
    const bucket = fakeBucket({ 'root.json': { body: '{}' } });
    const reader = httpReader({ base: BASE, fetch: bucket.fetch });
    expect((await reader.read('root.json'))?.etag).toMatch(/^".+"$/);
  });

  it("asks for a site's cached files again once its index.json changes", async () => {
    const bucket = fakeBucket({
      'x/index.json': { body: '{"hash":"1"}', etag: '"i1"' },
      'x/catalog.json': { body: '{"v":1}', etag: '"c1"' },
      'y/catalog.json': { body: '{"v":1}', etag: '"y1"' },
    });
    let now = 0;
    const reader = httpReader({ base: BASE, fetch: bucket.fetch, maxAge: 1000, now: () => now });
    await reader.read('x/index.json');
    await reader.read('x/catalog.json');
    bucket.docs['x/catalog.json'] = { body: '{"v":2}', etag: '"c2"' };
    bucket.docs['x/index.json'] = { body: '{"hash":"2"}', etag: '"i2"' };
    now = 600;
    expect((await reader.read('x/catalog.json'))?.value).toEqual({ v: 1 });
    await reader.read('y/catalog.json');
    now = 1100;
    expect((await reader.read('x/index.json'))?.etag).toBe('"i2"');
    now = 1200;
    expect((await reader.read('x/catalog.json'))?.value).toEqual({ v: 2 });
    await reader.read('y/catalog.json');
    expect(bucket.requests.map((r) => r.path)).toEqual([
      'x/index.json',
      'x/catalog.json',
      'y/catalog.json',
      'x/index.json',
      'x/catalog.json',
    ]);
  });

  it('evicts past its bytes', async () => {
    const bucket = fakeBucket({ 'a.json': { body: '"aaaa"', etag: '"a"' }, 'b.json': { body: '"bbbb"', etag: '"b"' } });
    const reader = httpReader({ base: BASE, fetch: bucket.fetch, maxBytes: 8, now: () => 0 });
    await reader.read('a.json');
    await reader.read('b.json');
    await reader.read('a.json');
    expect(bucket.requests.map((r) => r.path)).toEqual(['a.json', 'b.json', 'a.json']);
  });
});

describe('diskReader', () => {
  it('reads, lists slugs with a catalog and answers undefined for none', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'data-'));
    writeFileSync(join(dir, 'root.json'), '{"x":1}');
    mkdirSync(join(dir, 'b'));
    writeFileSync(join(dir, 'b', 'catalog.json'), '{}');
    mkdirSync(join(dir, 'a'));
    const reader = diskReader(dir);
    expect((await reader.read('root.json'))?.value).toEqual({ x: 1 });
    expect(await reader.read('nope.json')).toBeUndefined();
    expect(await reader.slugs!()).toEqual(['b']);
  });
});

describe('serverConfig', () => {
  it('reads the environment', () => {
    const config = serverConfig({ DATA_ORIGIN: 'https://b.test/', DATA_MAX_AGE: '5', PAGE_CACHE_MB: '1' });
    expect(config.dataOrigin).toBe('https://b.test');
    expect(config.dataMaxAgeMs).toBe(5000);
    expect(config.pageCacheBytes).toBe(2 ** 20);
    expect(config.indexnowKey).toMatch(/^[0-9a-f]{32}$/);
    expect(serverConfig({ INDEXNOW_KEY: 'k1234567' }).indexnowKey).toBe('k1234567');
    expect(DATA_PREFIX).toBe(`_data/v${DATA_SCHEMA}/`);
  });
});

describe('data', () => {
  afterEach(() => setDataReader(undefined));

  const doc = (kind: string, rest: object = {}) => ({ body: JSON.stringify({ schema: DATA_SCHEMA, kind, ...rest }), etag: `"${kind}"` });

  it('keeps what each route costs and not its fare tables', async () => {
    const v1 = {
      attributes: [{ id: 'f', agency: '', price: '2', currency: 'USD', payment: 0, transfers: 0, transferDuration: null }],
      rules: [],
    };
    const route = { routes: [{ id: 'R', agency: 'a' }], stops: { id: ['A'] }, trips: { id: [], direction: [], pattern: [] }, patterns: [] };
    const bucket = fakeBucket({
      's/catalog.json': doc('catalog'),
      's/summary.json': doc('summary', { agencies: [], fares: { v1: true, v2: false }, routes: [{ key: 'r', ids: ['R'], agency: 'a' }] }),
      's/fares.json': doc('fares', { v1 }),
      's/routes/r.json': doc('route', { ...route, fares: { v1 } }),
    });
    setDataReader(httpReader({ base: BASE, fetch: bucket.fetch }));
    const site = await siteData('s');
    expect(site!.faresPage).toBe(true);
    expect(site!.costs.get('r')).toMatchObject({ kind: 'flat', fares: [{ price: 2, currency: 'USD' }], timeframes: {} });
    expect(site!.routes.get('r')).not.toHaveProperty('fares');
  });

  it('reads a site with its route files, and nothing for an unknown or unsafe slug', async () => {
    const bucket = fakeBucket({
      'mbta/catalog.json': doc('catalog'),
      'mbta/summary.json': doc('summary', { fares: { v1: false, v2: false }, routes: [{ key: 'red' }, { key: 'blue' }] }),
      'mbta/routes/red.json': doc('route', { n: 1 }),
      'mbta/routes/blue.json': doc('route', { n: 2 }),
    });
    setDataReader(httpReader({ base: BASE, fetch: bucket.fetch }));
    const deps = new Map<string, string>();
    const site = await trackReads(deps, () => siteData('mbta'));
    expect([...site!.routes.keys()]).toEqual(['red', 'blue']);
    expect(site!.faresPage).toBe(false);
    expect(deps.get('mbta/fares.json')).toBe('');
    expect(deps.get('mbta/routes/blue.json')).toBe('"route"');
    expect(await siteFiles('nope')).toBeUndefined();
    expect(await siteFiles('..')).toBeUndefined();
    expect(bucket.requests.some((r) => r.path.includes('..'))).toBe(false);
  });

  it('rejects another schema and lists slugs from root.json', async () => {
    const site = { slug: 'mbta' };
    const bucket = fakeBucket({
      'root.json': doc('root', { countries: [{ key: 'us', subdivisions: [{ sites: [site] }] }] }),
      'x/catalog.json': { body: JSON.stringify({ schema: DATA_SCHEMA + 1, kind: 'catalog' }) },
    });
    setDataReader(httpReader({ base: BASE, fetch: bucket.fetch }));
    expect(await siteSlugs()).toEqual(['mbta']);
    expect((await rootData()).countries).toHaveLength(1);
    await expect(siteFiles('x')).rejects.toThrow('schema');
  });

  it('links data under the schema prefix', () => {
    expect(dataUrl('mbta/map.json')).toBe(`/_data/v${DATA_SCHEMA}/mbta/map.json`);
  });
});
