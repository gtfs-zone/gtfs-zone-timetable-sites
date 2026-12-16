// Mode names of route types, as the Python build's timetable.mode_name
// (gtfs-zone-vocab families and base types), and their order on a page.
import type { Key, Text } from '../i18n';

export const MODE_ORDER = [
  'subway',
  'light rail',
  'monorail',
  'train',
  'coach',
  'trolleybus',
  'bus',
  'ferry',
  'cable car',
  'gondola',
  'funicular',
  'air',
  'taxi',
  'misc',
  'transit',
] as const;

export type Mode = (typeof MODE_ORDER)[number];

// [first, last, mode]: every route type gtfs-zone-vocab knows.
const RANGES: [number, number, Mode][] = [
  [0, 0, 'light rail'],
  [1, 1, 'subway'],
  [2, 2, 'train'],
  [3, 3, 'bus'],
  [4, 4, 'ferry'],
  [5, 5, 'cable car'],
  [6, 6, 'gondola'],
  [7, 7, 'funicular'],
  [11, 11, 'trolleybus'],
  [12, 12, 'monorail'],
  [100, 117, 'train'],
  [200, 209, 'coach'],
  [400, 404, 'subway'],
  [405, 405, 'monorail'],
  [700, 716, 'bus'],
  [800, 800, 'trolleybus'],
  [900, 906, 'light rail'],
  [1000, 1000, 'ferry'],
  [1100, 1100, 'air'],
  [1200, 1200, 'ferry'],
  [1300, 1307, 'gondola'],
  [1400, 1400, 'funicular'],
  [1500, 1507, 'taxi'],
  [1700, 1700, 'misc'],
  [1702, 1702, 'misc'],
];

/** 'bus', 'train' and so on for a route type, else 'transit'. */
export function modeName(routeType: number): Mode {
  return RANGES.find(([first, last]) => first <= routeType && routeType <= last)?.[2] ?? 'transit';
}

export function modeLabel({ t }: Text, mode: Mode): string {
  return t(`mode.${mode}` as Key);
}

/** The mode's anchor on a feed page, as the Python build's slugify. */
export function modeAnchor(mode: Mode): string {
  return mode.replace(/[^a-z0-9]+/g, '-');
}
