// Whether a feed's box (search.json's `b`) overlaps the map's view.

/** [west, south, east, north] in degrees; west > east when the box wraps across the antimeridian. */
export type Box = [number, number, number, number];

type Span = [number, number];

// A box's longitudes as spans within [-180, 180]
function boxSpans([west, , east]: Box): Span[] {
  return west <= east ? [[west, east]] : [[west, 180], [-180, east]];
}

// The view's longitudes as spans within [-180, 180]. MapLibre gives them
// unwrapped (west below -180 or east above 180 past the antimeridian) and a
// full turn when a pole is in view
function viewSpans([west, , east]: Box): Span[] {
  const width = east - west;
  if (width >= 360) return [[-180, 180]];
  const w = ((((west + 180) % 360) + 360) % 360) - 180;
  const e = w + width;
  return e > 180 ? [[w, 180], [-180, e - 360]] : [[w, e]];
}

export function overlaps(box: Box, view: Box): boolean {
  if (box[1] > view[3] || box[3] < view[1]) return false;
  const views = viewSpans(view);
  return boxSpans(box).some(([w, e]) => views.some(([vw, ve]) => w <= ve && e >= vw));
}
