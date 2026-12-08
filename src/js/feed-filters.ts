// The root page's feed filters. The search sets its matches, which the globe
// draws; the globe sets the feeds at a clicked spot and in the view, which
// narrow the search's list.

import type { Catalog } from './catalog';
import { channel } from './channel';
import { type Items, sameItems } from './lines-map';

/** The search's matches, indexes into its catalog; null with no query. */
export type Matches = { catalog: Catalog; found: number[] } | null;

/** Feed slugs, sorted; null when the filter is off. */
export type Slugs = Items;

export const matches = channel<Matches>(null, (a, b) => a?.found === b?.found);
/** Feeds with lines at the globe's clicked spot, kept until the map moves. */
export const spot = channel<Slugs>(null, sameItems);
/** Feeds with lines in the globe's view, once some listed feed has none there. */
export const view = channel<Slugs>(null, sameItems);

let globeDone: () => void = () => undefined;
/** Settles once the globe's first view has drawn or failed to; the list of every feed waits for it. */
export const globeShown = new Promise<void>((resolve) => (globeDone = resolve));
/** Settles `globeShown`. */
export const settleGlobe = (): void => globeDone();
