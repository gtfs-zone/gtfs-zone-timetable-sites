// The root page's feed filters. The search sets its matches, which the globe
// draws; the globe sets the feeds at a clicked spot and in a zoomed-in view,
// which narrow the search's list.

import type { Catalog } from './catalog';
import { channel } from './channel';

/** The search's matches, indexes into its catalog; null with no query. */
export type Matches = { catalog: Catalog; found: number[] } | null;

/** Feed slugs, sorted; null when the filter is off. */
export type Slugs = string[] | null;

const sameSlugs = (a: Slugs, b: Slugs): boolean =>
  a === b || (a != null && b != null && a.join('\n') === b.join('\n'));

export const matches = channel<Matches>(null, (a, b) => a?.found === b?.found);
/** Feeds with lines at the globe's clicked spot, kept until the map moves. */
export const spot = channel<Slugs>(null, sameSlugs);
/** Feeds with lines in the globe's view, once zoomed in far enough. */
export const view = channel<Slugs>(null, sameSlugs);
