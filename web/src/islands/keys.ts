// The catalog keys each island shows, for IslandText.astro: plain keys and
// plural keys (by base name). Free of the DOM, so pages import it at render.

const STATES = ['up', 'partial', 'down', 'unknown'];
const RT_ROLES = ['vehicles', 'trip_updates', 'alerts', 'realtime'];

/** The root page: globe and catalog search. */
export const ROOT_TEXT = {
  keys: [
    'root.none_found',
    'root.no_feeds',
    'root.loading',
    'root.load_error',
    'root.modified',
    'root.click_open',
    'root.click_list',
    ...STATES.map((s) => `state.${s}`),
    ...RT_ROLES.map((r) => `role.${r}`),
    ...STATES.map((s) => `role.chip_${s}`),
    'role.badge_realtime',
  ],
  plurals: [
    'root.feeds',
    'root.no_line',
    'root.stop_lines_only',
    'root.no_place',
    'root.feeds_here',
    'root.feeds_in_view',
    'root.more',
  ],
};

/** A country page: regions' choropleth and the list filter. */
export const COUNTRY_TEXT = {
  keys: ['root.map_count', 'root.none_found'],
  plurals: ['root.agencies'],
};
