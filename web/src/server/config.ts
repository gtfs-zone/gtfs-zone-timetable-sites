// The page server's settings, from the environment at run time (not build time).
import { join } from 'node:path';

import { DATA_SCHEMA } from '../../../schema/site-data';
import { type DataReader, diskReader, httpReader } from './reader';

/** Where this schema's data sits under the bucket root and the server's root. */
export const DATA_PREFIX = `_data/v${DATA_SCHEMA}/`;

export interface ServerConfig {
  /** The bucket's origin, e.g. https://bucket.example; unset reads `dataDir`. */
  dataOrigin?: string;
  dataDir: string;
  dataMaxAgeMs: number;
  dataCacheBytes: number;
  pageCacheBytes: number;
  /** Rendered pages kept on disk here across restarts; unset keeps them in memory only. */
  pageCacheDir?: string;
  pageCacheDiskBytes: number;
  /** With `pageCacheDir`: render every listed page after start and after pages.json changes. */
  prewarm: boolean;
  /** Served at /<key>.txt for IndexNow. */
  indexnowKey: string;
}

// The pipeline pings IndexNow with the same key (pipeline/indexnow.py): keep
// the default and INDEXNOW_KEY the same on both.
const INDEXNOW_KEY = '23c63a4f9e2ddd584a4e284b82473960';

function number(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return value && Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
}

export function serverConfig(env: NodeJS.ProcessEnv = process.env): ServerConfig {
  return {
    dataOrigin: env.DATA_ORIGIN?.replace(/\/+$/, '') || undefined,
    dataDir: env.DATA_DIR ?? join(process.cwd(), '.data'),
    dataMaxAgeMs: number(env.DATA_MAX_AGE, 60) * 1000,
    dataCacheBytes: number(env.DATA_CACHE_MB, 256) * 2 ** 20,
    pageCacheBytes: number(env.PAGE_CACHE_MB, 128) * 2 ** 20,
    pageCacheDir: env.PAGE_CACHE_DIR || undefined,
    pageCacheDiskBytes: number(env.PAGE_CACHE_DISK_MB, 2048) * 2 ** 20,
    prewarm: env.PAGE_PREWARM !== '0',
    indexnowKey: env.INDEXNOW_KEY || INDEXNOW_KEY,
  };
}

export function readerFor(config: ServerConfig): DataReader {
  return config.dataOrigin
    ? httpReader({
        base: `${config.dataOrigin}/${DATA_PREFIX}`,
        maxAge: config.dataMaxAgeMs,
        maxBytes: config.dataCacheBytes,
      })
    : diskReader(config.dataDir, { maxBytes: config.dataCacheBytes });
}

let config: ServerConfig | undefined;
let reader: DataReader | undefined;

export function currentConfig(): ServerConfig {
  config ??= serverConfig();
  return config;
}

export function dataReader(): DataReader {
  reader ??= readerFor(currentConfig());
  return reader;
}

/** For tests: read from `next` instead. */
export function setDataReader(next: DataReader | undefined): void {
  reader = next;
}
