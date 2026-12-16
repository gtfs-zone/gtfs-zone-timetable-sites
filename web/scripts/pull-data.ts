// Copies site data from the public bucket into DATA_DIR (default web/.data):
// root.json, and for each slug given its index.json and every file it lists.
//
//   pnpm pull-data [slug...]
//
// DATA_BASE_URL picks another bucket (default
// https://sites.gtfs.zone/_data/v<DATA_SCHEMA>/).
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';

import { DATA_SCHEMA } from '../../schema/site-data.ts';

const BASE = process.env.DATA_BASE_URL ?? `https://sites.gtfs.zone/_data/v${DATA_SCHEMA}/`;
const OUT = process.env.DATA_DIR ?? join(process.cwd(), '.data');
const USER_AGENT = 'gtfs-zone-timetable-sites pull-data (+https://github.com/gtfs-zone/gtfs-zone-timetable-sites)';

async function fetchBytes(path: string): Promise<Uint8Array> {
  const response = await fetch(new URL(path, BASE), { headers: { 'User-Agent': USER_AGENT } });
  if (!response.ok) {
    throw new Error(`${path}: HTTP ${response.status}`);
  }
  return new Uint8Array(await response.arrayBuffer());
}

async function pull(path: string): Promise<Uint8Array> {
  const body = await fetchBytes(path);
  const target = join(OUT, path);
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, body);
  return body;
}

async function main(slugs: string[]): Promise<void> {
  await pull('root.json');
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
