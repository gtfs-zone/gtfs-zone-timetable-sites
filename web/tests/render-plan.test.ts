import { createHash } from 'node:crypto';

import { describe, expect, it } from 'vitest';

import type { DataIndex, PageEntry } from '../../schema/site-data';
import { globeData, rootData } from '../src/data';
import { partHash, trackInputs } from '../src/render/inputs';
import {
  currentInputs,
  DOWN_INPUT,
  foldInputs,
  type Manifest,
  objectKey,
  pageJobs,
  plan,
  siteKey,
} from '../src/render/plan';
import { setDataReader } from '../src/server/config';
import type { DataDoc, DataReader } from '../src/server/reader';

const TODAY = new Date('2026-12-20T00:00:00Z');

const PAGES: PageEntry[] = [
  { paths: [['en', ''], ['fr', 'lang/fr/']], lastmod: '2026-12-01' },
  { paths: [['en', 'countries/be/'], ['fr', 'countries/be/fr/']], lastmod: '2026-12-01' },
  { paths: [['fr', 'stib/'], ['nl', 'stib/nl/']], lastmod: '2026-12-01' },
  { paths: [['fr', 'stib/fares/'], ['nl', 'stib/nl/fares/']], lastmod: '2026-12-01' },
  { paths: [['en', 'old-stub/']], lastmod: '2026-01-01', downSince: '2026-01-01' },
];

describe('pageJobs', () => {
  it('lists every page with its object and site, the error and sources pages, and redirects to listed pages', () => {
    const jobs = pageJobs(PAGES, { brussels: { to: 'stib', paths: ['', 'nl/', 'de/'] } }, TODAY);
    const byPath = new Map(jobs.map((job) => [job.path, job]));
    expect(byPath.get('/')).toMatchObject({ key: 'index.html', group: '' });
    expect(byPath.get('/lang/fr/')).toMatchObject({ key: 'lang/fr/index.html', group: '' });
    expect(byPath.get('/countries/be/fr/')).toMatchObject({ group: '' });
    expect(byPath.get('/stib/nl/fares/')).toMatchObject({ key: 'stib/nl/fares/index.html', group: 'stib' });
    expect(byPath.get('/error/')).toMatchObject({ key: 'error.html', group: '' });
    expect(byPath.has('/sources/')).toBe(true);
    expect(byPath.has('/lang/de/sources/')).toBe(true);
    expect(byPath.has('/lang/en/sources/')).toBe(false);
    expect(byPath.get('/brussels/nl/')).toMatchObject({ group: 'brussels' });
    // Not a listed page under the new slug.
    expect(byPath.has('/brussels/de/')).toBe(false);
  });

  it("fixes a stub's day-dependent noindex as an input", () => {
    const jobs = pageJobs(PAGES, {}, TODAY);
    expect(jobs.find((job) => job.path === '/old-stub/')?.fixed).toEqual([[DOWN_INPUT, 'true']]);
    expect(jobs.find((job) => job.path === '/stib/')?.fixed).toEqual([]);
  });

  it('keys the error page apart', () => {
    expect(objectKey('/error/')).toBe('error.html');
    expect(objectKey('/a%20b/')).toBe('a%20b/index.html');
  });
});

const sha = (text: string) => createHash('sha256').update(text).digest('hex');

function index(files: Record<string, string>, hash: string): DataIndex {
  return { schema: 1, kind: 'index', slug: 'stib', sha256: null, files, hash };
}

describe('foldInputs', () => {
  const inputs = () =>
    new Map([
      ['stib/summary.json', sha('s')],
      ['stib/routes/1.json', sha('r1')],
      ['stib/fares.json', ''],
      ['root.json#country/be', 'c'],
    ]);

  it("folds a site's files into its data hash when they are the ones its index lists", async () => {
    const found = index({ 'summary.json': sha('s'), 'routes/1.json': sha('r1') }, 'H');
    expect(await foldInputs(inputs(), async () => found)).toEqual({
      'root.json#country/be': 'c',
      [siteKey('stib')]: 'H',
    });
  });

  it('records "" when a file read is not the one listed, so the page renders again', async () => {
    const found = index({ 'summary.json': sha('s'), 'routes/1.json': sha('other') }, 'H');
    expect((await foldInputs(inputs(), async () => found))[siteKey('stib')]).toBe('');
  });

  it('keeps the files of a site without an index', async () => {
    expect(await foldInputs(inputs(), async () => undefined)).toMatchObject({ 'stib/summary.json': sha('s') });
  });
});

function reader(docs: Record<string, unknown>): DataReader & { reads: string[] } {
  const reads: string[] = [];
  return {
    reads,
    async read(path) {
      reads.push(path);
      if (!(path in docs)) return undefined;
      const body = JSON.stringify(docs[path]);
      return { value: docs[path], etag: '"x"', hash: sha(body) } satisfies DataDoc;
    },
  };
}

describe('currentInputs', () => {
  const country = { key: 'be', name: 'Belgium', subdivisions: [] };
  const data = reader({
    'root.json': { schema: 1, kind: 'root', countries: [country] },
    'redirects.json': { schema: 1, kind: 'redirects', aliases: { brussels: { to: 'stib', paths: [''] } } },
    'stib/index.json': index({}, 'H'),
    'sources.json': { a: 1 },
  });

  it('recomputes whole files, parts and site hashes, reading each document once', async () => {
    const current = currentInputs(data);
    expect(await current('sources.json')).toBe(sha('{"a":1}'));
    expect(await current('root.json#country/be')).toBe(partHash(country));
    expect(await current('root.json#country/xx')).toBe('');
    expect(await current('redirects.json#alias/brussels')).toBe(partHash({ to: 'stib', paths: [''] }));
    expect(await current(siteKey('stib'))).toBe('H');
    expect(await current(siteKey('gone'))).toBe('\0');
    expect(await current('missing.json')).toBe('');
    await current('root.json#country/be');
    expect(data.reads.filter((path) => path === 'root.json')).toHaveLength(1);
  });
});

describe('plan', () => {
  const jobs = pageJobs(PAGES, {}, TODAY);
  const entry = (inputs: Record<string, string>, build = 'b1') => ({ build, status: 200, inputs, html: 'h' });

  it('renders what changed and keeps the rest', async () => {
    const manifest: Manifest = {
      schema: 1,
      files: {},
      pages: {
        '/': entry({ 'root.json': 'R' }),
        '/lang/fr/': entry({ 'root.json': 'R' }, 'b0'),
        '/stib/': entry({ [siteKey('stib')]: 'H', 'root.json#country/be': 'C' }),
        '/stib/nl/': entry({ [siteKey('stib')]: 'old' }),
        '/old-stub/': entry({ [DOWN_INPUT]: 'false' }),
        '/gone/': entry({}),
        '/gone-404/': { build: 'b1', status: 404, inputs: {} },
      },
    };
    const hashes: Record<string, string> = { 'root.json': 'R', [siteKey('stib')]: 'H', 'root.json#country/be': 'C' };
    const result = await plan(jobs, manifest, 'b1', async (key) => hashes[key] ?? '');
    expect(Object.keys(result.keep).sort()).toEqual(['/', '/stib/']);
    const render = result.render.map((job) => job.path);
    expect(render).toContain('/lang/fr/');
    expect(render).toContain('/stib/nl/');
    expect(render).toContain('/old-stub/');
    expect(render).toContain('/sources/');
    expect(result.remove).toEqual(['gone/index.html']);
  });
});

describe('the globe pointer', () => {
  const data = (globe: string) =>
    reader({
      'root.json': { schema: 1, kind: 'root', countries: [] },
      'globe.json': { schema: 1, kind: 'globe', tiles: `globe/routes-${globe}.pmtiles`, tags: `globe/tags-${globe}.json` },
    });

  it('is an input of the pages naming its files, so a new one renders them again', async () => {
    const inputs = new Map<string, string>();
    setDataReader(data('a'));
    const globe = await trackInputs(inputs, async () => {
      await rootData();
      return globeData();
    });
    setDataReader(undefined);
    expect(globe?.tiles).toBe('globe/routes-a.pmtiles');
    const page = { build: 'b1', status: 200, inputs: Object.fromEntries(inputs), html: 'h' };
    const manifest: Manifest = { schema: 1, files: {}, pages: { '/': page, '/lang/fr/': page } };
    const jobs = pageJobs([PAGES[0]], {}, TODAY).filter((job) => job.path in manifest.pages);

    const same = await plan(jobs, manifest, 'b1', currentInputs(data('a')));
    expect(same.render).toEqual([]);
    const moved = await plan(jobs, manifest, 'b1', currentInputs(data('b')));
    expect(moved.render.map((job) => job.path)).toEqual(['/', '/lang/fr/']);
  });
});
