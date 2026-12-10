// Route names along a map's lines, drawn by web-common's label layer: each
// line carries one label naming every route that runs on it, a pill per route
// in its colors. A label's `rs` matches its line's, so clicks treat it alike.

import {
  clearRouteLabelImages,
  installRouteLabelImages,
  ROUTE_LABELS_LAYER,
  routeLabelLayerSpec,
} from 'gtfs-zone-web-common/map/route-labels';
import type { LngLat } from './basemap';
import { lineColor } from './colors';
import type { MapLibre } from './maplibre';

const SOURCE = 'line-labels';

/** A route's badge text, colors and mode. */
export interface LabelRoute {
  badge: string;
  color: string | null;
  /** Its route_text_color, else black or white by contrast. */
  text?: string | null;
  mode?: string;
}

/** The label layer's id, for filters. */
export const LABELS_LAYER = ROUTE_LABELS_LAYER;

/** A line with the indexes of the routes that run on it. */
export interface LabelLine {
  r: number[];
  c: LngLat[];
}

/** Draws the labels; call on each new style, after the lines. */
export function lineLabels(map: MapLibre, routes: LabelRoute[], lines: LabelLine[]): () => void {
  // A line's label key: its routes' indexes, sorted and comma-joined; `rs`
  // the same as ",1,39,", `ms` its routes' modes as ",bus,tram," for mode filters
  const data = {
    type: 'FeatureCollection',
    features: lines.map((line) => ({
      type: 'Feature',
      properties: {
        route_id: [...line.r].sort((a, b) => a - b).join(','),
        rs: `,${line.r.join(',')},`,
        ms: `,${[...new Set(line.r.map((i) => routes[i].mode))].join(',')},`,
      },
      geometry: { type: 'LineString', coordinates: line.c.length > 1 ? line.c : [line.c[0], line.c[0]] },
    })),
  };
  installRouteLabelImages(map, (key) => {
    const parts = key.split(',').map((i) => ({
      text: routes[+i].badge,
      color: lineColor(routes[+i].color),
      textColor: (routes[+i].color && routes[+i].text) || undefined,
    }));
    return { text: parts.map((p) => p.text).join(' / '), color: parts[0].color, textColor: '#fff', parts };
  });
  return () => {
    // Colors follow the basemap, so a new style renders the images again
    clearRouteLabelImages(map);
    map.addSource(SOURCE, { type: 'geojson', data });
    map.addLayer(routeLabelLayerSpec(SOURCE));
  };
}
