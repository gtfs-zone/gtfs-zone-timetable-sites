// Site data read at render, from DATA_DIR (default web/.data): the bucket's
// _data/ tree, as `pnpm pull-data` or `timetable-sites data` writes it.
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import type { RootCountry, RootData, RootSite } from '../../schema/site-data';
import { DATA_SCHEMA } from '../../schema/site-data';

export const DATA_DIR = process.env.DATA_DIR ?? join(process.cwd(), '.data');

function readData<T extends { schema: number; kind: string }>(path: string, kind: string): T {
  const doc = JSON.parse(readFileSync(join(DATA_DIR, path), 'utf8')) as T;
  if (doc.schema !== DATA_SCHEMA || doc.kind !== kind) {
    throw new Error(`${path}: schema ${doc.schema} ${doc.kind}, want ${DATA_SCHEMA} ${kind}`);
  }
  return doc;
}

const EMPTY_ROOT: RootData = {
  schema: DATA_SCHEMA,
  kind: 'root',
  countries: [],
  counts: { noLine: 0, stopLinesOnly: 0, noPlace: 0 },
};

let root: RootData | undefined;

/** root.json, or no countries when it has not been pulled. */
export function rootData(): RootData {
  root ??= existsSync(join(DATA_DIR, 'root.json'))
    ? readData<RootData>('root.json', 'root')
    : EMPTY_ROOT;
  return root;
}

export function countrySites(country: RootCountry): RootSite[] {
  return country.subdivisions.flatMap((group) => group.sites);
}
