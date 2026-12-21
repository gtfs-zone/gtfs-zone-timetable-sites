// The root page's globe: every site's route lines over the OpenFreeMap
// basemap, each piece drawn once and tagged (feature property k) with the
// feeds on it, filtered to the catalog search's results. Lines from stop
// positions and of expired routes (last service date before today in the
// browser) show only when their toggle is on. The tiles and their tag table
// are named in globe.json (data-index) unless the page names them (data-tiles,
// data-tags); until the tag table is loaded, lines are filtered by their own
// latest dates and the search waits. Hover, clicks and the view are the
// shared lines map's (lines-map.ts).

import { onTheme, styleUrl } from './basemap';
import { type Catalog, feedHref, loadCatalog, SHAPE_LINES } from './catalog';
import { type Matches, matches, settleGlobe, spot, view } from './feed-filters';
import {
  feedsMatch,
  feedsOn,
  type GlobeTags,
  propsFilter,
  readTags,
  type Shown,
  shown,
  tagFilter,
} from './globe-tags';
import { linesMap } from './lines-map';
import { maplibreWithPmtiles, pmtilesMetadata } from './maplibre';
import { whenNear } from './text';
import { type Box, overlaps } from './view-box';
import type { GlobeData, GlobeTagsDoc } from '../../../schema/site-data';

function todayNumber(): number {
  const d = new Date();
  return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();
}

const foundSlugs = (found: Matches): Set<string> | null =>
  found ? new Set(found.found.map((i) => found.catalog.feeds[i].feedId).filter(Boolean)) : null;

interface GlobeFiles {
  tiles: string;
  tags: string;
}

// The tiles and tag table the page names, else globe.json's
async function globeFiles(el: HTMLElement): Promise<GlobeFiles> {
  const { tiles, tags, index } = el.dataset;
  if (tiles && tags) return { tiles: new URL(tiles, location.href).href, tags: new URL(tags, location.href).href };
  const src = new URL(index!, location.href);
  const response = await fetch(src);
  if (!response.ok) throw new Error(`${src}: HTTP ${response.status}`);
  const doc = (await response.json()) as GlobeData;
  if (doc.schema !== 1 || doc.kind !== 'globe') throw new Error(`${src}: schema ${doc.schema} ${doc.kind}`);
  return { tiles: new URL(doc.tiles, src).href, tags: new URL(doc.tags, src).href };
}

async function fetchTags(src: string): Promise<GlobeTags> {
  const response = await fetch(src);
  if (!response.ok) throw new Error(`${src}: HTTP ${response.status}`);
  return readTags((await response.json()) as GlobeTagsDoc);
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
  const [L, files] = await Promise.all([maplibreWithPmtiles(), globeFiles(el)]);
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
  // The tag table once loaded, and what shows under the current search and toggles
  let tags: GlobeTags | undefined;
  let state: Shown | undefined;
  let tagsLoad: Promise<unknown> | undefined;
  const loadTags = () =>
    (tagsLoad ??= fetchTags(files.tags).then(
      (t) => {
        tags = t;
        refilter();
      },
      () => (tagsLoad = undefined)
    ));
  map.once('idle', () => {
    settleGlobe();
    void catalog().then(
      (c) => (loaded = c),
      () => undefined
    );
    void loadTags();
  });

  // The first zoom whose tiles have every line: tippecanoe's metadata lists
  // per zoom what it did to fit tiles under the cap
  let whole: number | undefined;
  void pmtilesMetadata(files.tiles).then(
    (m) => {
      const s = (m as { strategies?: Record<string, number>[] } | undefined)?.strategies;
      if (!Array.isArray(s)) return;
      whole = s.reduce((z, d, i) => (Object.keys(d ?? {}).some((k) => k.startsWith('dropped')) ? i + 1 : z), 0);
    },
    () => undefined
  );

  const lines = linesMap(map, {
    id: 'routes',
    source: 'routes',
    sourceLayer: 'routes',
    color: ['get', 'c'],
    itemsOf: (p) => (tags && state ? feedsOn(tags, state, Number(p.k)) : []),
    match: (slugs) => (tags && state ? feedsMatch(tags, state, slugs) : ['==', 1, 0]),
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
    // Tiles below the source's max zoom may drop lines where they crowd
    complete: () => {
      const max = map.getSource('routes')?.maxzoom;
      return max != null && map.getZoom() >= Math.min(whole ?? max, max);
    },
    cap: el.querySelector('.map-cap'),
    text: { more: 'root.more', clickOpen: 'root.click_open', clickList: 'root.click_list' },
    spot,
    view,
  });

  // Before the tag table is loaded the search cannot filter, so it loads it
  const refilter = () => {
    const found = matches.get();
    const want = {
      feeds: foundSlugs(found),
      noShapes: noShapes?.checked ?? false,
      expired: expired?.checked ?? false,
      today: todayNumber(),
    };
    if (!tags) {
      state = undefined;
      if (found) void loadTags();
      lines.setFilter(propsFilter(want.noShapes, want.expired, want.today));
      return;
    }
    state = shown(tags, want);
    lines.setFilter(tagFilter(state));
  };
  const draw = () => {
    map.setProjection({ type: 'globe' });
    map.addSource('routes', { type: 'vector', url: `pmtiles://${files.tiles}` });
    refilter();
    lines.draw();
  };
  map.once('style.load', draw);
  onTheme(map, draw);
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
