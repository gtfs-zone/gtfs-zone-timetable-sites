// The globe's pointer and view over a layer of route lines (feature property
// f = the site's slug). Hovering lines names their feeds in the map's caption
// (map-caption.ts, shared with the system map); a click opens the feed's page
// when it is the only one there, else sets the spot filter; a view zoomed in
// past VIEW_MIN_ZOOM sets the view filter.

import { onMapClick } from 'gtfs-zone-web-common/map/click-away';
import { type Catalog, feedHref } from './catalog';
import { type Slugs, spot, view } from './feed-filters';
import { showCaption, trackHover } from './map-caption';
import type { MapLibre } from './maplibre';
import { t } from './text';

// Zoom from which the view filter is on
const VIEW_MIN_ZOOM = 6;

interface PointerOptions {
  /** The hit layer of the route lines. */
  layer: string;
  /** The map's caption, over its top left. */
  cap: HTMLElement | null;
  catalog: () => Promise<Catalog>;
  /** The root's URL prefix, for feed links. */
  root: string;
}

type Feature = { properties: { f?: unknown } };
const slugsOf = (features: Feature[]): string[] =>
  [...new Set(features.map((f) => String(f.properties.f)))].sort();

const namesOf = (slugs: string[], catalog: Catalog): string[] =>
  slugs.flatMap((s) => {
    const i = catalog.bySlug.get(s);
    return i == null ? [] : [catalog.feeds[i].name];
  });

export function trackPointer(map: MapLibre, options: PointerOptions): void {
  const { layer, cap, catalog, root } = options;
  // The catalog once loaded, for the caption on hover
  let loaded: Catalog | undefined;
  void catalog().then((c) => (loaded = c), () => undefined);

  const at = (point: unknown): string[] =>
    map.getLayer(layer) ? slugsOf(map.queryRenderedFeatures(point, { layers: [layer] })) : [];
  const inView = (): Slugs =>
    map.getZoom() >= VIEW_MIN_ZOOM && map.getLayer(layer)
      ? slugsOf(map.queryRenderedFeatures({ layers: [layer] }))
      : null;

  // Hover, the feeds' names once the catalog has loaded
  const text = {
    more: (n: number) => t('map.more', { n }),
    one: t('root.click_open'),
    many: t('root.click_list'),
  };
  trackHover(map, (point) => {
    const names = point && loaded ? namesOf(at(point), loaded) : [];
    showCaption(cap, names, text);
  });

  const pick = async (slugs: string[]) => {
    if (slugs.length === 1) {
      const c = await catalog().catch(() => undefined);
      const i = c?.bySlug.get(slugs[0]);
      const href = i == null ? null : feedHref(i, c!, root);
      if (href) {
        location.href = href;
        return;
      }
    }
    spot.set(slugs);
  };
  onMapClick(map, {
    layers: [layer],
    onFeature: (features) => void pick(slugsOf(features as Feature[])),
    onEmpty: () => spot.set(null),
  });

  map.on('movestart', () => spot.set(null));
  // After moves, tile loads and filter changes
  map.on('idle', () => view.set(inView()));
}
