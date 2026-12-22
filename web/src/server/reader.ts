// Site data documents by path under one schema's _data/v<N>/ prefix, from the
// bucket over HTTP or from a directory, parsed and cached by ETag.
import { AsyncLocalStorage } from 'node:async_hooks';
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { readdir, readFile, stat } from 'node:fs/promises';
import { join } from 'node:path';

import { Lru } from './lru';

export interface DataDoc {
  /** Parsed JSON, shared by every reader of the path: never mutate it. */
  value: unknown;
  etag: string;
  /** sha256 of the body, hex: what a site's index.json lists for the file. */
  hash: string;
}

export interface DataReader {
  /** The document at `path`, or undefined when there is none. */
  read(path: string): Promise<DataDoc | undefined>;
  /** Slugs with site data, when the source can list them. */
  slugs?(): Promise<string[]>;
}

export const USER_AGENT =
  'gtfs-zone-timetable-sites page server (+https://github.com/gtfs-zone/gtfs-zone-timetable-sites)';

/** Throws on a path that could leave the data prefix. */
export function checkPath(path: string): void {
  const parts = path.split('/');
  if (!path || path.includes('\\') || parts.some((part) => part === '' || part === '.' || part === '..')) {
    throw new Error(`bad data path: ${JSON.stringify(path)}`);
  }
}

interface Entry {
  doc: DataDoc | undefined;
  checked: number;
}

// What a cached "not found" counts against the cache's bytes.
const MISSING_SIZE = 64;

export interface HttpReaderOptions {
  /** The prefix URL, ending in `/`: `${DATA_ORIGIN}/_data/v<N>/`. */
  base: string;
  fetch?: typeof fetch;
  /** How long a document is served without asking the bucket again, in ms. */
  maxAge?: number;
  /** Bound on the cached documents' response bytes. */
  maxBytes?: number;
  now?: () => number;
  userAgent?: string;
}

export function httpReader(options: HttpReaderOptions): DataReader {
  const { base, maxAge = 60_000, maxBytes = 256 << 20, now = Date.now, userAgent = USER_AGENT } = options;
  const fetchFn = options.fetch ?? globalThis.fetch;
  const cache = new Lru<Entry>(maxBytes);
  const pending = new Map<string, Promise<DataDoc | undefined>>();

  async function refresh(path: string, entry: Entry | undefined): Promise<DataDoc | undefined> {
    const headers: Record<string, string> = { 'User-Agent': userAgent };
    if (entry?.doc) headers['If-None-Match'] = entry.doc.etag;
    let response: Response;
    try {
      response = await fetchFn(new URL(path, base), { headers });
    } catch (error) {
      if (entry) return stale(path, entry, String(error));
      throw error;
    }
    const checked = now();
    if (response.status === 304 && entry?.doc) {
      entry.checked = checked;
      return entry.doc;
    }
    if (response.status === 404) {
      cache.set(path, { doc: undefined, checked }, MISSING_SIZE);
      return undefined;
    }
    if (!response.ok) {
      if (entry) return stale(path, entry, `HTTP ${response.status}`);
      throw new Error(`${path}: HTTP ${response.status}`);
    }
    const body = await response.text();
    const hash = sha256(body);
    const doc = { value: JSON.parse(body), etag: response.headers.get('ETag') ?? hashTag(hash), hash };
    // A site's index.json goes up after its other files and its hash covers them:
    // once it changes, the site's cached files are asked for again, so a page
    // cached against index.json alone never pairs a new index with old files.
    const site = /^([^/]+)\/index\.json$/.exec(path)?.[1];
    if (site) {
      for (const other of cache.withPrefix(`${site}/`)) other.checked = -Infinity;
    }
    cache.set(path, { doc, checked }, Buffer.byteLength(body));
    return doc;
  }

  // A bucket hiccup keeps serving what was read last.
  function stale(path: string, entry: Entry, reason: string): DataDoc | undefined {
    console.warn(`[data] ${path}: ${reason}, serving the cached copy`);
    return entry.doc;
  }

  return {
    read(path) {
      checkPath(path);
      const entry = cache.get(path);
      if (entry && now() - entry.checked < maxAge) {
        return Promise.resolve(entry.doc);
      }
      let promise = pending.get(path);
      if (!promise) {
        promise = refresh(path, entry).finally(() => pending.delete(path));
        pending.set(path, promise);
      }
      return promise;
    },
  };
}

export function sha256(body: string | Uint8Array): string {
  return createHash('sha256').update(body).digest('hex');
}

function hashTag(hash: string): string {
  return `"${Buffer.from(hash, 'hex').toString('base64url').slice(0, 22)}"`;
}

export interface DiskReaderOptions {
  maxBytes?: number;
}

/** `dir` holds what is under _data/v<N>/; the ETag is the file's mtime and size. */
export function diskReader(dir: string, options: DiskReaderOptions = {}): DataReader {
  const cache = new Lru<DataDoc>(options.maxBytes ?? 256 << 20);
  return {
    async read(path) {
      checkPath(path);
      const file = join(dir, path);
      let info;
      try {
        info = await stat(file);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
        throw error;
      }
      const etag = `"${Math.trunc(info.mtimeMs).toString(36)}-${info.size.toString(36)}"`;
      const cached = cache.get(path);
      if (cached?.etag === etag) return cached;
      const body = await readFile(file);
      const doc = { value: JSON.parse(body.toString('utf8')), etag, hash: sha256(body) };
      cache.set(path, doc, info.size);
      return doc;
    },
    async slugs() {
      if (!existsSync(dir)) return [];
      const entries = await readdir(dir, { withFileTypes: true });
      return entries
        .filter((entry) => entry.isDirectory() && existsSync(join(dir, entry.name, 'catalog.json')))
        .map((entry) => entry.name)
        .sort();
    },
  };
}

const reads = new AsyncLocalStorage<Map<string, string>>();

/** Runs `fn`, noting in `deps` each path read meanwhile and its ETag ("" for none). */
export function trackReads<T>(deps: Map<string, string>, fn: () => Promise<T>): Promise<T> {
  return reads.run(deps, fn);
}

export function recordRead(path: string, doc: DataDoc | undefined): void {
  reads.getStore()?.set(path, doc?.etag ?? '');
}
