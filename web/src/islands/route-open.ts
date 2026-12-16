// Opening a route section from another island: its anchor as the hash, and
// a ROUTE_OPEN event on document that the timetable island acts on.

/** Fired on document when a route is opened; vehicles are the clicked ones, if any. */
export const ROUTE_OPEN = 'route-open';
export type RouteOpenDetail = { key: string; vehicles?: string[] };

/** Opens a route: its anchor as the hash, and a ROUTE_OPEN event. */
export function openRoute(key: string, vehicles?: string[]): void {
  if (location.hash !== `#r-${key}`) location.hash = `r-${key}`;
  const detail: RouteOpenDetail = { key, ...(vehicles && { vehicles }) };
  document.dispatchEvent(new CustomEvent(ROUTE_OPEN, { detail }));
}
