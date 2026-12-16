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

/** A feed page's system map, its live vehicles and the route list filter. */
export const SYSTEM_MAP_TEXT = {
  keys: [
    'map.click_open',
    'map.click_list',
    'map.vehicle',
    'map.stopped_at',
    'map.arriving_at',
    'map.next_stop',
    'map.position_ago',
    'map.updated',
  ],
  plurals: ['map.live', 'map.routes_here', 'map.routes_in_view', 'root.more'],
};

/** A feed page's timetable island: day names and notes, tables, legends, booking, fare charts, live times and the route map. */
export const TIMETABLE_TEXT = {
  keys: [
    ...['weekday', 'weekdays', 'weekend', 'weekends', 'daily', 'range', 'plural'].map((k) => `days.${k}`),
    'range.both',
    'range.valid',
    ...['only_days', 'until', 'from', 'not', 'only'].map((k) => `note.${k}`),
    ...['runs_only', 'no_service', 'also_runs', 'valid', 'valid_until'].map((k) => `day.${k}`),
    'table.to',
    'table.from_to',
    'table.every',
    ...['note', 'icon', 'pm', 'next_day', 'later_days', 'evening_before', 'untimed', 'window', 'unnamed']
      .concat(['drop_off', 'pick_up', 'flag', 'dwell', 'approx', 'booking', 'next'])
      .map((k) => `legend.${k}`),
    ...['bikes', 'trips', 'stops', 'wheelchair'].map((k) => `amenity.${k}`),
    ...['zone_time', 'platform', 'trips_start', 'first_last', 'expired', 'upcoming'].map((k) => `route.${k}`),
    ...['heading', 'no_type', 'type_0', 'type_1', 'type_2', 'type', 'service', 'pickup', 'drop_off']
      .concat(['phone', 'book', 'info', 'missing'])
      .map((k) => `booking.${k}`),
    ...['zone', 'other_stops', 'by_stop', 'by_zone', 'between_stops', 'between_zones', 'from_stops', 'from_zones']
      .concat(['paid_on_board', 'paid_before'])
      .map((k) => `fare.${k}`),
    'fares.all',
    'rt.on_time',
    'rt.skipped',
    'rt.canceled',
    ...['title', 'click_rows', 'click_timetable', 'to', 'vehicle', 'stopped_at', 'arriving_at', 'next_stop']
      .concat(['position_ago', 'updated'])
      .map((k) => `map.${k}`),
    'index.load_error',
  ],
  plurals: [
    'route.trips',
    'route.group_stops',
    ...['min', 'max', 'start', 'start_time', 'last', 'last_time'].map((k) => `booking.${k}`),
    'map.live',
    'root.more',
  ],
};
