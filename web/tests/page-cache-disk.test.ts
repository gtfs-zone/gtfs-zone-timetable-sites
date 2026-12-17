import { mkdirSync, mkdtempSync, readdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { type CachedPage, PageCache } from '../src/server/page-cache';
import { PagesOnDisk } from '../src/server/page-disk';
import { pageKeys, prewarm, prewarmLoop, RenderQueue } from '../src/server/prewarm';
import { type DataDoc, recordRead } from '../src/server/reader';

function page(body: string, deps: [string, string][] = [['root.json', '"r1"']]): CachedPage {
  return { status: 200, headers: [['content-type', 'text/html']], body: new TextEncoder().encode(body), deps };
}

function setup(dir: string, options: { revalidate?: (key: string) => void; version?: string } = {}) {
  const tags = new Map<string, string>([['root.json', '"r1"']]);
  const disk = new PagesOnDisk(dir, options.version ?? 'a', 1 << 20);
  const cache = new PageCache(1 << 20, async (path) => tags.get(path) ?? '', { disk, revalidate: options.revalidate });
  let renders = 0;
  const render = async () => {
    renders++;
    recordRead('root.json', { value: {}, etag: tags.get('root.json')! } as DataDoc);
    return new Response(`<p>${renders}</p>`, { headers: { 'Content-Type': 'text/html' } });
  };
  return { tags, disk, cache, render, count: () => renders };
}

describe('PagesOnDisk', () => {
  it('reads back what it wrote, after a restart', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const first = new PagesOnDisk(dir, 'a', 1 << 20);
    await first.open();
    await first.write('/x/', page('<p>x</p>'));
    const again = new PagesOnDisk(dir, 'a', 1 << 20);
    await again.open();
    expect(again.size).toBe(1);
    expect(again.deps('/x/')).toEqual([['root.json', '"r1"']]);
    const read = await again.read('/x/');
    expect(new TextDecoder().decode(read!.body)).toBe('<p>x</p>');
    expect(read!.headers).toEqual([['content-type', 'text/html']]);
    expect(await again.read('/y/')).toBeUndefined();
  });

  it("drops other versions' pages and temp files left by a crash", async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const old = new PagesOnDisk(dir, 'a', 1 << 20);
    await old.open();
    await old.write('/x/', page('old'));
    writeFileSync(join(old.dir, 'half.page.1.tmp'), 'half');
    mkdirSync(join(dir, 'lost+found'));
    const same = new PagesOnDisk(dir, 'a', 1 << 20);
    await same.open();
    expect(readdirSync(same.dir).filter((name) => name.endsWith('.tmp'))).toEqual([]);
    const next = new PagesOnDisk(dir, 'b', 1 << 20);
    await next.open();
    expect(await next.read('/x/')).toBeUndefined();
    expect(readdirSync(dir).sort()).toEqual(['lost+found', 'v-b']);
  });

  it('keeps under its bound, the least recently used out first', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const disk = new PagesOnDisk(dir, 'a', 3000);
    await disk.open();
    await disk.write('/a/', page('a'.repeat(1000)));
    await disk.write('/b/', page('b'.repeat(1000)));
    await disk.read('/a/');
    await disk.write('/c/', page('c'.repeat(1000)));
    expect(disk.bytes).toBeLessThanOrEqual(3000);
    expect(await disk.read('/b/')).toBeUndefined();
    expect(await disk.read('/a/')).toBeDefined();
    expect(await disk.read('/c/')).toBeDefined();
  });
});

describe('PageCache on disk', () => {
  it('serves a page rendered before a restart as a HIT', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const before = setup(dir);
    await before.disk.open();
    expect((await before.cache.serve('/x/', before.render)).headers.get('x-page-cache')).toBe('MISS');
    const after = setup(dir);
    await after.disk.open();
    const response = await after.cache.serve('/x/', after.render);
    expect(response.headers.get('x-page-cache')).toBe('HIT');
    expect(await response.text()).toBe('<p>1</p>');
    expect(after.count()).toBe(0);
    expect(await after.cache.state('/x/')).toBe('fresh');
    expect(await after.cache.state('/y/')).toBe('missing');
  });

  it('serves a stale page at once and asks for one background render', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const asked: string[] = [];
    const { tags, disk, cache, render, count } = setup(dir, { revalidate: (key) => asked.push(key) });
    await disk.open();
    await cache.serve('/x/', render);
    tags.set('root.json', '"r2"');
    expect(await cache.state('/x/')).toBe('stale');
    const stale = await cache.serve('/x/', render);
    expect(stale.headers.get('x-page-cache')).toBe('STALE');
    expect(await stale.text()).toBe('<p>1</p>');
    expect(count()).toBe(1);
    expect(asked).toEqual(['/x/']);
    const fresh = await cache.render('/x/', render);
    expect(await fresh.text()).toBe('<p>2</p>');
    expect((await cache.serve('/x/', render)).headers.get('x-page-cache')).toBe('HIT');
  });

  it('forgets a page on disk once its render fails', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    const { disk, cache, render } = setup(dir);
    await disk.open();
    await cache.serve('/x/', render);
    await cache.render('/x/', async () => new Response(null, { status: 404 }));
    expect(await cache.state('/x/')).toBe('missing');
    expect(await disk.read('/x/')).toBeUndefined();
  });
});

describe('RenderQueue', () => {
  function queue() {
    const order: string[] = [];
    let active = 0;
    let most = 0;
    const q = new RenderQueue(async (key) => {
      active++;
      most = Math.max(most, active);
      order.push(key);
      await new Promise<void>((resolve) => setTimeout(resolve, 1));
      active--;
    });
    return { q, order, most: () => most };
  }

  it('runs one render per key at a time, urgent ones first', async () => {
    const { q, order, most } = queue();
    const first = q.render('/a/');
    q.render('/b/');
    q.render('/b/');
    q.render('/c/', true);
    q.render('/c/', true);
    expect(q.pending).toBe(3);
    await Promise.all([first, q.render('/b/'), q.render('/c/')]);
    expect(order).toEqual(['/c/', '/a/', '/b/']);
    expect(most()).toBe(1);
    expect(q.pending).toBe(0);
  });

  it('runs a stale page through PageCache once, however many requests see it', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pages-'));
    let cache!: PageCache;
    let renders = 0;
    const tags = new Map<string, string>([['root.json', '"r1"']]);
    const render = async () => {
      renders++;
      recordRead('root.json', { value: {}, etag: tags.get('root.json')! } as DataDoc);
      return new Response(`<p>${renders}</p>`, { headers: { 'Content-Type': 'text/html' } });
    };
    const q = new RenderQueue(async (key) => {
      await cache.render(key, render);
    });
    const disk = new PagesOnDisk(dir, 'a', 1 << 20);
    cache = new PageCache(1 << 20, async (path) => tags.get(path) ?? '', {
      disk,
      revalidate: (key) => void q.render(key, true),
    });
    await disk.open();
    await cache.serve('/x/', render);
    tags.set('root.json', '"r2"');
    const states = await Promise.all([1, 2, 3].map(async () => (await cache.serve('/x/', render)).headers.get('x-page-cache')));
    expect(states).toEqual(['STALE', 'STALE', 'STALE']);
    await q.render('/x/');
    expect(renders).toBe(2);
    expect(await (await cache.serve('/x/', render)).text()).toBe('<p>2</p>');
  });
});

describe('prewarm', () => {
  it('lists each path in every language, the root first', () => {
    expect(
      pageKeys([
        { paths: [['en', 'x/'], ['fr', 'x/fr/']], lastmod: '2026-01-01' },
        { paths: [['en', '']], lastmod: '2026-01-01' },
        { paths: [['en', 'café/']], lastmod: '2026-01-01' },
      ]),
    ).toEqual(['/', '/x/', '/x/fr/', '/caf%C3%A9/']);
  });

  it('renders the missing pages, then the stale ones, and skips the fresh', async () => {
    const states = new Map<string, 'fresh' | 'stale' | 'missing'>([
      ['/', 'stale'],
      ['/a/', 'fresh'],
      ['/b/', 'missing'],
      ['/c/', 'stale'],
      ['/d/', 'missing'],
    ]);
    const order: string[] = [];
    const q = new RenderQueue(async (key) => {
      order.push(key);
      states.set(key, 'fresh');
    });
    const result = await prewarm([...states.keys()], async (key) => states.get(key)!, q);
    expect(order).toEqual(['/b/', '/d/', '/', '/c/']);
    expect(result).toMatchObject({ pages: 5, rendered: 4 });
  });

  it('skips a page a request rendered meanwhile and lets an urgent render go first', async () => {
    const states = new Map<string, 'fresh' | 'stale' | 'missing'>([
      ['/a/', 'missing'],
      ['/b/', 'missing'],
    ]);
    const order: string[] = [];
    let q!: RenderQueue;
    q = new RenderQueue(async (key) => {
      order.push(key);
      states.set(key, 'fresh');
      if (key === '/a/') {
        states.set('/b/', 'fresh');
        void q.render('/z/', true);
      }
    });
    const result = await prewarm(['/a/', '/b/'], async (key) => states.get(key) ?? 'missing', q);
    await q.render('/z/');
    expect(order).toEqual(['/a/', '/z/']);
    expect(result.rendered).toBe(1);
  });

  it('prewarms again only when the ETag of pages.json changes', async () => {
    let etag = '"p1"';
    let rounds = 0;
    const rendered: string[] = [];
    const q = new RenderQueue(async (key) => {
      rendered.push(key);
    });
    await prewarmLoop({
      pages: async () => ({ etag, pages: [{ paths: [['en', 'x/']], lastmod: '2026-01-01' }] }),
      state: async () => 'missing',
      queue: q,
      wait: async () => {
        rounds++;
        if (rounds === 2) etag = '"p2"';
      },
      stop: () => rounds >= 3,
    });
    expect(rendered).toEqual(['/', '/x/', '/', '/x/']);
  });
});
