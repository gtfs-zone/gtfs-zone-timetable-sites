// Copies site data from the public bucket into DATA_DIR (default web/.data):
// root.json, sources.json, redirects.json and pages.json when there are any, and for each
// slug given its index.json and every file it lists.
//
//   pnpm pull-data [slug...]
//
// DATA_ORIGIN picks another host (default https://sites.gtfs.zone); DATA_BASE_URL
// overrides the whole prefix (default <origin>/_data/v<DATA_SCHEMA>/).
import { readFileSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';

// Read, not imported: the repo root's package.json has no "type": "module".
const DATA_SCHEMA = /DATA_SCHEMA = (\d+)/.exec(
  readFileSync(new URL('../../schema/site-data.ts', import.meta.url), 'utf8'),
)![1];

const ORIGIN = (process.env.DATA_ORIGIN || 'https://sites.gtfs.zone').replace(/\/+$/, '');
const BASE = process.env.DATA_BASE_URL || `${ORIGIN}/_data/v${DATA_SCHEMA}/`;
const OUT = process.env.DATA_DIR ?? join(process.cwd(), '.data');
const USER_AGENT = 'gtfs-zone-timetable-sites pull-data (+https://github.com/gtfs-zone/gtfs-zone-timetable-sites)';

async function fetchBytes(path: string, optional = false): Promise<Uint8Array | undefined> {
  const response = await fetch(new URL(path, BASE), { headers: { 'User-Agent': USER_AGENT } });
  if (optional && response.status === 404) {
    return undefined;
  }
  if (!response.ok) {
    throw new Error(`${path}: HTTP ${response.status}`);
  }
  return new Uint8Array(await response.arrayBuffer());
}

async function pull(path: string): Promise<Uint8Array>;
async function pull(path: string, optional: true): Promise<Uint8Array | undefined>;
async function pull(path: string, optional = false): Promise<Uint8Array | undefined> {
  const body = await fetchBytes(path, optional);
  if (!body) return undefined;
  const target = join(OUT, path);
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, body);
  return body;
}

async function main(slugs: string[]): Promise<void> {
  await pull('root.json');
  await pull('sources.json', true);
  await pull('redirects.json', true);
  await pull('pages.json', true);
  for (const slug of slugs) {
    const index = JSON.parse(new TextDecoder().decode(await pull(`${slug}/index.json`))) as {
      files: Record<string, string>;
    };
    // One request at a time: the bucket is shared with every visitor.
    for (const path of Object.keys(index.files)) {
      await pull(`${slug}/${path}`);
    }
    console.log(`${slug}: ${Object.keys(index.files).length + 1} files`);
  }
  console.log(`wrote to ${OUT}`);
}

await main(process.argv.slice(2));
