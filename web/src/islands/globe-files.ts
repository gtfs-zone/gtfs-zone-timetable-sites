// The globe's tiles and tag table: those the page names (data-tiles,
// data-tags), else those globe.json (data-index) names.

import type { GlobeData } from '../../../schema/site-data';

export interface GlobeFiles {
  tiles: string;
  tags: string;
}

export interface GlobeNames {
  tiles?: string;
  tags?: string;
  index?: string;
}

// Only a definite answer counts: on any other failure the named files stand
async function gone(url: string): Promise<boolean> {
  try {
    const { status } = await fetch(url, { method: 'HEAD' });
    return status === 404 || status === 410;
  } catch {
    return false;
  }
}

/** The files to draw. A page older than the last two tile builds names a
 * deleted pair; tiles and tags are deleted together, so one check covers both. */
export async function globeFiles({ tiles, tags, index }: GlobeNames, base: string): Promise<GlobeFiles> {
  if (tiles && tags) {
    const named = { tiles: new URL(tiles, base).href, tags: new URL(tags, base).href };
    if (!index || !(await gone(named.tiles))) return named;
  }
  const src = new URL(index!, base);
  const response = await fetch(src);
  if (!response.ok) throw new Error(`${src}: HTTP ${response.status}`);
  const doc = (await response.json()) as GlobeData;
  if (doc.schema !== 1 || doc.kind !== 'globe') throw new Error(`${src}: schema ${doc.schema} ${doc.kind}`);
  return { tiles: new URL(doc.tiles, src).href, tags: new URL(doc.tags, src).href };
}
