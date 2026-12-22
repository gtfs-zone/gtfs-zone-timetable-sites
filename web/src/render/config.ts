// The render step's settings, from the environment of the process rendering.
import { join } from 'node:path';

import { DATA_PREFIX } from '../server/config';
import { type DataReader, diskReader, httpReader } from '../server/reader';
import { INDEXNOW_KEY } from '../sitemap';
import { hostFetch } from './host-fetch';

export const RENDER_USER_AGENT =
  'gtfs-zone-timetable-sites page render (+https://github.com/gtfs-zone/gtfs-zone-timetable-sites)';

export interface RenderConfig {
  /** Where the data is read from at render: an origin serving `_data/v<N>/`; unset reads `dataDir`. */
  dataOrigin?: string;
  /** Host header for `dataOrigin`, when it is a website endpoint reached by another name. */
  dataHost?: string;
  dataDir: string;
  /** Bound on the documents a renderer keeps parsed. */
  dataCacheBytes: number;
  /** Where pages send the browser for data: "/" for the pages' own origin. */
  publicDataBase: string;
  /** Written at /<key>.txt for IndexNow. */
  indexnowKey: string;
}

function number(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return value && Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
}

export function renderConfig(env: NodeJS.ProcessEnv = process.env): RenderConfig {
  return {
    dataOrigin: env.DATA_ORIGIN?.replace(/\/+$/, '') || undefined,
    dataHost: env.DATA_HOST || undefined,
    dataDir: env.DATA_DIR ?? join(process.cwd(), '.data'),
    dataCacheBytes: number(env.DATA_CACHE_MB, 64) * 2 ** 20,
    publicDataBase: env.DATA_PUBLIC_BASE || '/',
    indexnowKey: env.INDEXNOW_KEY || INDEXNOW_KEY,
  };
}

// A renderer never asks the origin again for a document it holds: data
// written during a run is caught by the next run, which compares the hashes
// of what each page read with the data then.
const RUN_MAX_AGE = Number.POSITIVE_INFINITY;

export function renderReader(config: RenderConfig, maxBytes = config.dataCacheBytes): DataReader {
  if (!config.dataOrigin) return diskReader(config.dataDir, { maxBytes });
  return httpReader({
    base: `${config.dataOrigin}/${DATA_PREFIX}`,
    maxAge: RUN_MAX_AGE,
    maxBytes,
    userAgent: RENDER_USER_AGENT,
    ...(config.dataHost ? { fetch: hostFetch(config.dataHost) } : {}),
  });
}
