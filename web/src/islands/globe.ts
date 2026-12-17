// The root page's globe: every site's route lines from routes.pmtiles (feature
// property f = the site's slug) over the OpenFreeMap basemap, filtered to the
// catalog search's results. Lines from stop positions (feature property s =
// 0) and of expired routes (last service date z, YYYYMMDD, before today in the
// browser) show only when their toggle is on. Hover, clicks and the view are
// the shared lines map's (lines-map.ts).

import { onTheme, styleUrl } from './basemap';
import { type Catalog, feedHref, loadCatalog, SHAPE_LINES } from './catalog';
import { type Matches, matches, settleGlobe, spot, view } from './feed-filters';
import { linesMap } from './lines-map';
import { maplibreWithPmtiles } from './maplibre';
import { whenNear } from './text';
import { type Box, overlaps } from './view-box';

function todayNumber(): number {
  const d = new Date();
  return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();
}

function lineFilter(found: Matches, noShapes: boolean, expired: boolean): unknown {
  const parts: unknown[] = [];
  if (found) {
    const slugs = found.found.map((i) => found.catalog.feeds[i].feedId).filter(Boolean);
    parts.push(['in', ['get', 'f'], ['literal', slugs]]);
  }
  if (!noShapes) parts.push(['==', ['get', 's'], 1]);
  if (!expired) parts.push(['>=', ['coalesce', ['get', 'z'], 99999999], todayNumber()]);
  return ['all', ...parts];
}

// Share of the map box's smaller side the globe's outline spans
const FILL = 0.9;
const CENTER: [number, number] = [0, 25];

// Zoom at which the globe's outline spans FILL of the box's smaller side. The
// camera sits cameraToCenterDistance = height / 2 / tan(fov / 2) pixels above
// the center point; the outline seen from there has half-angle asin(R / (d +
// R)) for a globe of radius R pixels, and MapLibre's R at zoom z is 512 * 2^z
// / 2pi / cos(center latitude).
function fitZoom(map: { getContainer(): HTMLElement; getVerticalFieldOfView(): number }): number {
  const box = map.getContainer();
  const h = box.clientHeight;
  const half = (Math.min(box.clientWidth, h) / 2) * FILL;
  const d = h / 2 / Math.tan((map.getVerticalFieldOfView() * Math.PI) / 360);
  const t = half / d;
  const sin = t / Math.sqrt(1 + t * t);
  const radius = (d * sin) / (1 - sin);
  const world = radius * 2 * Math.PI * Math.cos((CENTER[1] * Math.PI) / 180);
  return Math.log2(world / 512);
}

async function initGlobe(el: HTMLElement): Promise<void> {
  const L = await maplibreWithPmtiles();
  const url = new URL(el.dataset.src!, location.href).href;
  const root = el.dataset.root ?? '';
  const map = new L.Map({
    container: el.querySelector('.area-map'),
    style: styleUrl(),
    center: CENTER,
    cooperativeGestures: true,
    attributionControl: { compact: true },
  });
  // Fit the globe until the user first moves the map
  const fit = () => map.jumpTo({ zoom: fitZoom(map) });
  fit();
  map.on('resize', fit);
  map.on('movestart', (e: { originalEvent?: Event }) => {
    if (e.originalEvent) map.off('resize', fit);
  });
  map.addControl(new L.NavigationControl({ visualizePitch: true }), 'top-right');
  const toggle = (name: string) => el.querySelector<HTMLInputElement>(`input[name=${name}]`);
  const noShapes = toggle('no-shapes');
  const expired = toggle('expired');

  const catalog = () => loadCatalog(el.dataset.search!);
  // Indexes of the listed feeds with lines on the globe
  const listed = (c: Catalog): number[] => {
    const shapesOnly = !(noShapes?.checked ?? false);
    const found = matches.get()?.found ?? c.feeds.map((_, i) => i);
    return found.filter((i) => {
      const n = c.lines[i];
      return c.feeds[i].feedId && n && (!shapesOnly || n === SHAPE_LINES);
    });
  };
  // The catalog once loaded, for names and the listed feeds; fetched after the
  // first view so it does not hold up the first tiles
  let loaded: Catalog | undefined;
  map.once('idle', () => {
    settleGlobe();
    void catalog().then(
      (c) => (loaded = c),
      () => undefined
    );
  });

  const lines = linesMap(map, {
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
    listed: () => (loaded ? new Set(listed(loaded).map((i) => loaded!.feeds[i].feedId)) : null),
    // A listed feed with no box draws no line on the globe, so it is never in view
    boxed: () => {
      const c = loaded;
      if (!c || !c.boxes.some(Boolean)) return null;
      const b = map.getBounds();
      const bounds: Box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
      return listed(c)
        .filter((i) => c.boxes[i] && overlaps(c.boxes[i]!, bounds))
        .map((i) => c.feeds[i].feedId)
        .sort();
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
  const globes = document.querySelectorAll<HTMLElement>('.globe');
  if (!globes.length) settleGlobe();
  for (const el of globes) {
    whenNear(el, () => void initGlobe(el).catch(settleGlobe));
  }
}
