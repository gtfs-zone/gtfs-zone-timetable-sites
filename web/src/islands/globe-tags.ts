// The globe's tag table (globe.json's `tags`): each line in routes.pmtiles is
// drawn once and carries `k`, the number of its tag, the parts on it: per
// feed and kind of line (s 1 from shapes.txt, 0 from stop positions), the
// latest last service date (z, YYYYMMDD, null with none). A line shows when
// any of its parts would: its feed matches the search, and it passes the
// shape and expired toggles. Its color stays its own (`c`), the color of the
// line that drew it.

import type { GlobeTagsDoc } from '../../../schema/site-data';

/** A tag table, with its feeds' numbers and each feed's tags. */
export interface GlobeTags {
  feeds: string[];
  parts: GlobeTagsDoc['parts'];
  tags: number[][];
  feedIndex: Map<string, number>;
  /** Tag numbers per feed number. */
  feedTags: number[][];
}

export interface Want {
  /** Feed slugs the search matches; null with no query. */
  feeds: Set<string> | null;
  noShapes: boolean;
  expired: boolean;
  /** Today as YYYYMMDD. */
  today: number;
}

/** What shows under a Want: per part and per tag whether it does. */
export interface Shown {
  part: Uint8Array;
  tag: Uint8Array;
}

const NO_DATE = 99999999;

export function readTags(doc: GlobeTagsDoc): GlobeTags {
  if (doc.schema !== 1 || doc.kind !== 'globe-tags') throw new Error(`globe tags: schema ${doc.schema} ${doc.kind}`);
  const feedTags: number[][] = doc.feeds.map(() => []);
  doc.tags.forEach((ids, k) => {
    const seen = new Set<number>();
    for (const id of ids) {
      const feed = doc.parts[id][0];
      if (!seen.has(feed)) feedTags[feed].push(k);
      seen.add(feed);
    }
  });
  return {
    feeds: doc.feeds,
    parts: doc.parts,
    tags: doc.tags,
    feedIndex: new Map(doc.feeds.map((slug, i) => [slug, i])),
    feedTags,
  };
}

export function shown(t: GlobeTags, want: Want): Shown {
  let feedOk: Uint8Array | null = null;
  if (want.feeds) {
    feedOk = new Uint8Array(t.feeds.length);
    for (const slug of want.feeds) {
      const i = t.feedIndex.get(slug);
      if (i != null) feedOk[i] = 1;
    }
  }
  const part = new Uint8Array(t.parts.length);
  t.parts.forEach(([feed, s, z], i) => {
    part[i] = Number(
      (!feedOk || feedOk[feed] === 1) && (want.noShapes || s === 1) && (want.expired || (z ?? NO_DATE) >= want.today)
    );
  });
  const tag = new Uint8Array(t.tags.length);
  t.tags.forEach((ids, k) => {
    tag[k] = Number(ids.some((id) => part[id] === 1));
  });
  return { part, tag };
}

// A filter matching the lines whose tag is in `on`, not those in `off`
function tagMatch(on: number[], off: number[]): unknown {
  if (!off.length) return null;
  if (!on.length) return ['==', 1, 0];
  // match looks its labels up in a table, so a long list costs no more per line
  return on.length <= off.length
    ? ['match', ['get', 'k'], on, true, false]
    : ['match', ['get', 'k'], off, false, true];
}

/** The filter for the lines that show, null when all do. */
export function tagFilter(s: Shown): unknown {
  const on: number[] = [];
  const off: number[] = [];
  s.tag.forEach((show, k) => (show ? on : off).push(k));
  return tagMatch(on, off);
}

/** The slugs of the feeds on line `k` whose parts show. */
export function feedsOn(t: GlobeTags, s: Shown, k: number): string[] {
  const ids = t.tags[k];
  if (!ids) return [];
  return [...new Set(ids.filter((id) => s.part[id] === 1).map((id) => t.feeds[t.parts[id][0]]))];
}

/** The filter for the lines with a showing part of any of `slugs`. */
export function feedsMatch(t: GlobeTags, s: Shown, slugs: string[]): unknown {
  const on = new Set<number>();
  for (const slug of slugs) {
    const feed = t.feedIndex.get(slug);
    if (feed == null) continue;
    for (const k of t.feedTags[feed]) {
      if (t.tags[k].some((id) => s.part[id] === 1 && t.parts[id][0] === feed)) on.add(k);
    }
  }
  return on.size ? ['match', ['get', 'k'], [...on].sort((a, b) => a - b), true, false] : ['==', 1, 0];
}

/** The filter before the tag table is loaded, by each line's latest date (z) and latest shape date (zs). */
export function propsFilter(noShapes: boolean, expired: boolean, today: number): unknown {
  if (noShapes) return expired ? null : ['>=', ['get', 'z'], today];
  return expired ? ['has', 'zs'] : ['>=', ['coalesce', ['get', 'zs'], 0], today];
}
