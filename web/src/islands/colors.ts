// Line and text colors from a feed's #rrggbb colors.

import { ink } from './basemap';

// Stop dots are white in both themes
export const DOT = '#ffffff';
const DOT_INK = '#1f2937';

/** Relative luminance of a #rrggbb color, as WCAG defines it. */
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio of two #rrggbb colors. */
function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** A route color, or ink when the route has none. */
export function lineColor(color: string | null | undefined): string {
  return color || ink();
}

/** Stop number color in a white dot, as pages.dot_text picks it. */
export function dotText(color: string): string {
  return contrast(color, DOT) >= 3 ? color : DOT_INK;
}

/** Text on a filled end-stop dot: the feed's text color, or black or white. */
export function onColor(color: string, text: string | null | undefined): string {
  if (text && contrast(color, text) >= 3) return text;
  return contrast(color, '#000000') > contrast(color, '#ffffff') ? '#000000' : '#ffffff';
}
