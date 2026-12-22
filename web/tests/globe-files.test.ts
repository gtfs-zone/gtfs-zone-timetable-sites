import { afterEach, describe, expect, it, vi } from 'vitest';
import { globeFiles } from '../src/islands/globe-files';

const BASE = 'https://globe.test/fr/';
const NAMED = { tiles: '/_data/v1/globe/routes-old.pmtiles', tags: '/_data/v1/globe/tags-old.json', index: '/_data/v1/globe.json' };
const OLD = { tiles: 'https://globe.test/_data/v1/globe/routes-old.pmtiles', tags: 'https://globe.test/_data/v1/globe/tags-old.json' };
const NEW = { tiles: 'https://globe.test/_data/v1/globe/routes-new.pmtiles', tags: 'https://globe.test/_data/v1/globe/tags-new.json' };
const DOC = { schema: 1, kind: 'globe', tiles: 'globe/routes-new.pmtiles', tags: 'globe/tags-new.json' };

function serve(head: () => Response) {
  const calls: string[] = [];
  vi.stubGlobal('fetch', async (url: string | URL, init?: RequestInit) => {
    calls.push(`${init?.method ?? 'GET'} ${new URL(url).pathname}`);
    return init?.method === 'HEAD' ? head() : Response.json(DOC);
  });
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe('globeFiles', () => {
  it('keeps the files the page names while they exist', async () => {
    const calls = serve(() => new Response(null, { status: 200 }));
    expect(await globeFiles(NAMED, BASE)).toEqual(OLD);
    expect(calls).toEqual(['HEAD /_data/v1/globe/routes-old.pmtiles']);
  });

  it.each([404, 410])('reads globe.json when the named tiles answer %i', async (status) => {
    serve(() => new Response(null, { status }));
    expect(await globeFiles(NAMED, BASE)).toEqual(NEW);
  });

  it('keeps the named files when the check itself fails', async () => {
    serve(() => new Response(null, { status: 503 }));
    expect(await globeFiles(NAMED, BASE)).toEqual(OLD);
    serve(() => {
      throw new TypeError('network');
    });
    expect(await globeFiles(NAMED, BASE)).toEqual(OLD);
  });

  it('reads globe.json when the page names no files', async () => {
    const calls = serve(() => new Response(null, { status: 200 }));
    expect(await globeFiles({ index: NAMED.index }, BASE)).toEqual(NEW);
    expect(calls).toEqual(['GET /_data/v1/globe.json']);
  });
});
