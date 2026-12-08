// The root page's globe: every site's route lines from routes.pmtiles (feature
// property f = the site's slug) over the OpenFreeMap basemap, filtered to the
// catalog search's results. Lines from stop positions (feature property s =
// 0) and of expired routes (e = 1) show only when their toggle is on. Hover,
// clicks and the view are the shared lines map's (lines-map.ts).

import { onTheme, styleUrl } from './basemap';
import { type Catalog, feedHref, loadCatalog, SHAPE_LINES } from './catalog';
import { type Matches, matches, spot, view } from './feed-filters';
import { linesMap } from './lines-map';
import { maplibreWithPmtiles } from './maplibre';
import { whenNear } from './text';

function lineFilter(found: Matches, noShapes: boolean, expired: boolean): unknown {
  const parts: unknown[] = [];
  if (found) {
    const slugs = found.found.map((i) => found.catalog.feeds[i].feedId).filter(Boolean);
    parts.push(['in', ['get', 'f'], ['literal', slugs]]);
  }
  if (!noShapes) parts.push(['==', ['get', 's'], 1]);
  if (!expired) parts.push(['!=', ['get', 'e'], 1]);
  return ['all', ...parts];
}

async function initGlobe(el: HTMLElement): Promise<void> {
  const L = await maplibreWithPmtiles();
  const url = new URL(el.dataset.src!, location.href).href;
  const root = el.dataset.root ?? '';
  const map = new L.Map({
    container: el.querySelector('.area-map'),
    style: styleUrl(),
    center: [0, 25],
    zoom: 1.3,
    cooperativeGestures: true,
    attributionControl: { compact: true },
  });
  map.addControl(new L.NavigationControl({ visualizePitch: true }), 'top-right');
  const toggle = (name: string) => el.querySelector<HTMLInputElement>(`input[name=${name}]`);
  const noShapes = toggle('no-shapes');
  const expired = toggle('expired');

  const catalog = () => loadCatalog(el.dataset.search!);
  // The catalog once loaded, for names and the listed feeds
  let loaded: Catalog | undefined;
  void catalog().then(
    (c) => (loaded = c),
    () => undefined
  );

  const lines = linesMap(L, map, {
    id: 'routes',
    source: 'routes',
    sourceLayer: 'routes',
    color: ['get', 'c'],
    itemsOf: (p) => [String(p.f)],
    match: (slugs) => ['in', ['get', 'f'], ['literal', slugs]],
    names: (slugs) =>
      loaded
        ? slugs.flatMap((s) => {
            const i = loaded!.bySlug.get(s);
            return i == null ? [] : [loaded!.feeds[i].name];
          })
        : null,
    open: async (slug) => {
      const c = await catalog().catch(() => undefined);
      const i = c?.bySlug.get(slug);
      const href = i == null ? null : feedHref(i, c!, root);
      if (!href) return false;
      location.href = href;
      return true;
    },
    listed: () => {
      if (!loaded) return null;
      const c = loaded;
      const shapesOnly = !(noShapes?.checked ?? false);
      const found = matches.get()?.found ?? c.feeds.map((_, i) => i);
      return new Set(
        found.flatMap((i) => {
          const n = c.lines[i];
          const slug = c.feeds[i].feedId;
          return slug && n && (!shapesOnly || n === SHAPE_LINES) ? [slug] : [];
        })
      );
    },
    // Tiles below the source's max zoom drop lines where they crowd
    complete: () => {
      const max = map.getSource('routes')?.maxzoom;
      return max != null && map.getZoom() >= max;
    },
    cap: el.querySelector('.map-cap'),
    text: { more: 'root.more', clickOpen: 'root.click_open', clickList: 'root.click_list' },
    spot,
    view,
  });

  const current = () =>
    lineFilter(matches.get(), noShapes?.checked ?? false, expired?.checked ?? false);
  const draw = () => {
    map.setProjection({ type: 'globe' });
    map.addSource('routes', { type: 'vector', url: `pmtiles://${url}` });
    lines.setFilter(current());
    lines.draw();
  };
  map.once('style.load', draw);
  onTheme(map, draw);
  const refilter = () => lines.setFilter(current());
  matches.on(refilter);
  noShapes?.addEventListener('change', refilter);
  expired?.addEventListener('change', refilter);
}

export function initGlobes(): void {
  for (const el of document.querySelectorAll<HTMLElement>('.globe')) {
    whenNear(el, () => void initGlobe(el));
  }
}
