// The globe's pointer and view over a layer of route lines (feature property
// f = the site's slug). Hovering lines names their feeds in the map's caption;
// a click opens the feed's page when it is the only one there, else sets the
// spot filter; a view zoomed in past VIEW_MIN_ZOOM sets the view filter.

import { onMapClick } from 'gtfs-zone-web-common/map/click-away';
import { type Catalog, feedHref } from './catalog';
import { type Slugs, spot, view } from './feed-filters';
import type { MapLibre } from './maplibre';
import { t } from './text';

// Zoom from which the view filter is on
const VIEW_MIN_ZOOM = 6;
// Feed names in the caption before "+n more"
const CAPTION_NAMES = 5;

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

function span(className: string, text: string): HTMLSpanElement {
  const node = document.createElement('span');
  node.className = className;
  node.textContent = text;
  return node;
}

// The caption over the map: the feeds' names, then what a click does
function fillCaption(cap: HTMLElement, slugs: string[], catalog: Catalog): void {
  const names = slugs.flatMap((s) => {
    const i = catalog.bySlug.get(s);
    return i == null ? [] : [catalog.feeds[i].name];
  });
  const rest = names.length - CAPTION_NAMES;
  const note = 'block font-normal text-base-content/70';
  cap.replaceChildren(
    ...names.slice(0, rest > 1 ? CAPTION_NAMES : undefined).map((n) => span('block', n)),
    ...(rest > 1 ? [span(note, t('root.more', { n: rest }))] : []),
    span(note, t(names.length === 1 ? 'root.click_open' : 'root.click_list'))
  );
  cap.hidden = !names.length;
}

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

  // Hover, one hit test per frame
  let hovered = '';
  let frame = 0;
  const hover = (slugs: string[]) => {
    // Before the catalog loads, nothing is shown and the next move tries again
    const key = loaded ? slugs.join('\n') : '';
    if (!cap || (key && key === hovered)) return;
    hovered = key;
    if (slugs.length && loaded) fillCaption(cap, slugs, loaded);
    else cap.hidden = true;
  };
  map.on('mousemove', (e: { point: unknown }) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => hover(at(e.point)));
  });
  map.on('mouseout', () => {
    cancelAnimationFrame(frame);
    hover([]);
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
