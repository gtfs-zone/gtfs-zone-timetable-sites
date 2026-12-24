// What a route group costs, from the Fares v1 and v2 rows of its route file:
// a port of the Python build's fares.py `route_fares`. Flat fares are listed
// on the feed page; fares by zone or stop are a chart the timetable island
// draws (`fareCharts`).
import { routeSequence } from 'gtfs-zone-web-common/gtfs/route-sequence';
import type { RouteSource, RouteSourceStopTime } from 'gtfs-zone-web-common/gtfs/route-source';

import type { FareAttribute, FaresV2, RouteData } from '../../../schema/site-data';

import { distinctPrices, type Fare, fare, FaresError, ruleTimeframe } from './site';

/**
 * Fares by boarding and alighting place: `cells[i][j]` the fares from place i
 * to place j, places in route order. `labels` are v1 zone ids, v2 area names
 * (`named`, empty for stops in no area) or, `byStop`, the station of each
 * place. `zones` is the zone key behind each label, empty `byStop`;
 * `stations` maps each station in a single zone to its key.
 */
export interface ZoneFares {
  kind: 'zones';
  named: boolean;
  byStop: boolean;
  labels: string[];
  cells: Fare[][][];
  zones: string[];
  stations: Map<string, string>;
}

export type RouteFares = { kind: 'flat'; fares: Fare[] } | ZoneFares | { kind: 'none' };

function v1Fare(attribute: FareAttribute): Fare {
  return fare({
    price: Number(attribute.price),
    currency: attribute.currency,
    paymentMethod: attribute.payment,
    transfers: { count: attribute.transfers, duration: attribute.transferDuration },
  });
}

const priceKey = (f: Fare) => `${f.price} ${f.currency}`;
const comparePrice = (a: Fare, b: Fare) =>
  a.price - b.price || (a.currency < b.currency ? -1 : a.currency > b.currency ? 1 : 0);
const fareKey = (f: Fare) => JSON.stringify([f.price, f.currency, f.paymentMethod, f.transfers, f.product, f.media, f.timeframe]);

type Cells = Fare[][][];

const cellKey = (cell: Fare[]) => cell.map(fareKey).join('|');

/** The fares of every ride when they are all the same, rides within a place counting when priced. */
function flatCell(cells: Cells, key: (cell: Fare[]) => string = cellKey): Fare[] | null {
  const same = new Map<string, Fare[]>();
  cells.forEach((row, i) =>
    row.forEach((cell, j) => {
      if (i !== j || cell.length) {
        same.set(key(cell), cell);
      }
    }),
  );
  if (same.size === 1) {
    const [only] = same.values();
    return only.length ? only : null;
  }
  return null;
}

/** Every fare when every ride costs the same prices, whatever the products. */
function samePrices(cells: Cells): Fare[] | null {
  const prices = (cell: Fare[]) => [...new Set(cell.map(priceKey))].sort().join('|');
  if (!flatCell(cells, prices)) {
    return null;
  }
  const all = new Map<string, Fare>();
  for (const row of cells) for (const cell of row) for (const f of cell) all.set(fareKey(f), f);
  return [...all.values()].sort(
    (a, b) =>
      comparePrice(a, b) ||
      (a.product < b.product ? -1 : a.product > b.product ? 1 : 0) ||
      (a.timeframe < b.timeframe ? -1 : a.timeframe > b.timeframe ? 1 : 0),
  );
}

interface Trip {
  route: string;
  direction: number | null;
  /** Stop indexes, GTFS-Flex places left out. */
  stops: number[];
}

function routeTrips(data: RouteData): Trip[] {
  const flex = new Set([...Object.keys(data.flex?.locations ?? {}), ...Object.keys(data.flex?.groups ?? {})]);
  // Trips of one pattern share its stops.
  const stops = data.patterns.map((pattern) => pattern.stops.filter((stop) => !flex.has(data.stops.id[stop])));
  return data.trips.id.map((_, i) => ({
    route: data.routes[data.trips.route?.[i] ?? 0]?.id ?? '',
    direction: data.trips.direction[i],
    stops: stops[data.trips.pattern[i]],
  }));
}

/** `zoneOf` worked out once per stop. */
function memoZones<T>(zoneOf: (stop: number) => T): (stop: number) => T {
  const zones = new Map<number, T>();
  return (stop) => {
    if (!zones.has(stop)) zones.set(stop, zoneOf(stop));
    return zones.get(stop)!;
  };
}

function station(data: RouteData, stop: number): number {
  let at = stop;
  for (let parent = data.stops.parent?.[at]; parent !== null && parent !== undefined; parent = data.stops.parent?.[at]) {
    at = parent;
  }
  return at;
}

/** The trips' zones in route order, direction 1 read backwards; a zone entered twice keeps its first place. */
function zoneOrder(trips: Trip[], zoneOf: (stop: number) => string | null): string[] {
  const sequences: string[][] = [];
  // Trips sharing stops and a reading direction share their runs; each still counts in the order.
  const byStops = new Map<number[], Map<boolean, string[]>>();
  for (const trip of trips) {
    const backwards = trip.direction === 1;
    let known = byStops.get(trip.stops);
    if (!known) byStops.set(trip.stops, (known = new Map()));
    let runs = known.get(backwards);
    if (!runs) {
      const zones = trip.stops.map(zoneOf).filter((zone): zone is string => zone !== null);
      if (backwards) {
        zones.reverse();
      }
      runs = zones.filter((zone, k) => k === 0 || zone !== zones[k - 1]);
      known.set(backwards, runs);
    }
    if (runs.length) {
      sequences.push(runs);
    }
  }
  if (!sequences.length) {
    return [];
  }
  // route-sequence's supersequence over the zone runs, one trip per run.
  const stopTimes = new Map<string[], RouteSourceStopTime[]>();
  const source: RouteSource = {
    tripsForRoute: () => sequences.map((_, i) => ({ trip_id: String(i) })),
    stopTimesForTrip: (id) => {
      const runs = sequences[Number(id)];
      let times = stopTimes.get(runs);
      if (!times) {
        times = runs.map((zone, i) => ({ ref: { kind: 'stop', id: zone }, stop_sequence: i }));
        stopTimes.set(runs, times);
      }
      return times;
    },
    stationRoot: (id) => id,
    stopName: (id) => id,
    locationGroupName: (id) => id,
    zoneName: (id) => id,
    refName: (ref) => ref.id,
  };
  return [...new Set(routeSequence(source, '', '').stops.map((stop) => stop.ref.id))];
}

/** The station of each zone in `order` when every zone holds one station and every station one zone, as fares.py `zone_stops`; else null. */
function zoneStops(data: RouteData, trips: Trip[], order: string[], zoneOf: (stop: number) => string | null): string[] | null {
  const stations = new Map<string, Set<number>>();
  const zones = new Map<number, Set<string>>();
  for (const trip of trips) {
    for (const stop of trip.stops) {
      const zone = zoneOf(stop);
      if (zone) {
        const at = station(data, stop);
        stations.set(zone, (stations.get(zone) ?? new Set()).add(at));
        zones.set(at, (zones.get(at) ?? new Set()).add(zone));
      }
    }
  }
  if (order.length < 2 || ![...stations.values(), ...zones.values()].every((set) => set.size === 1)) {
    return null;
  }
  return order.map((zone) => data.stops.id[[...stations.get(zone)!][0]]);
}

/** The zone of each station on the trips whose stops are all in one, as fares.py `station_zones`. */
function stationZones(data: RouteData, trips: Trip[], zoneOf: (stop: number) => string | null): Map<string, string> {
  const zones = new Map<number, Set<string | null>>();
  for (const trip of trips) {
    for (const stop of trip.stops) {
      const at = station(data, stop);
      zones.set(at, (zones.get(at) ?? new Set()).add(zoneOf(stop)));
    }
  }
  const out = new Map<string, string>();
  for (const [at, keys] of zones) {
    const [zone] = keys;
    if (keys.size === 1 && zone) out.set(data.stops.id[at], zone);
  }
  return out;
}

function v1RouteFares(data: RouteData, agencies: Set<string>): RouteFares {
  const v1 = data.fares?.v1;
  if (!v1) {
    return { kind: 'none' };
  }
  const attributes = new Map(v1.attributes.map((a) => [a.id, a]));
  const trips = routeTrips(data);
  const routeIds = new Set(trips.map((trip) => trip.route));
  const zoneOf = memoZones((stop: number) => data.stops.zone?.[stop] || null);
  const order = zoneOrder(trips, zoneOf);
  const index = new Map(order.map((zone, k) => [zone, k]));
  const size = order.length;
  const range = Array.from({ length: size }, (_, k) => k);
  let anywhere = new Set<string>();
  const pairs = new Map<string, Set<string>>();
  const addPair = (i: number, j: number, id: string) => pairs.set(`${i} ${j}`, (pairs.get(`${i} ${j}`) ?? new Set()).add(id));
  if (!v1.rules.length) {
    // Without fare_rules a fare applies to every route of its agency.
    anywhere = new Set(v1.attributes.filter((a) => !a.agency || agencies.has(a.agency)).map((a) => a.id));
  }
  const contains = new Map<string, Set<string>>();
  for (const [fareId, routeId, origin, destination, containsId] of v1.rules) {
    if (!attributes.has(fareId)) {
      throw new FaresError(`fare_rules.txt: fare_id '${fareId}' is not in fare_attributes.txt`);
    }
    if (routeId && !routeIds.has(routeId)) continue;
    if (containsId) {
      const key = JSON.stringify([fareId, routeId]);
      contains.set(key, (contains.get(key) ?? new Set()).add(containsId));
      continue;
    }
    if (!origin && !destination) {
      anywhere.add(fareId);
      continue;
    }
    if ((origin && !index.has(origin)) || (destination && !index.has(destination))) continue;
    for (const i of origin ? [index.get(origin)!] : range) {
      for (const j of destination ? [index.get(destination)!] : range) {
        addPair(i, j, fareId);
      }
    }
  }
  // A ride passes through every zone between its two places.
  for (const [key, listed] of contains) {
    const [fareId] = JSON.parse(key) as [string];
    for (let i = 0; i < size; i++) {
      for (let j = 0; j < size; j++) {
        const through = new Set(order.slice(Math.min(i, j), Math.max(i, j) + 1));
        if (through.size === listed.size && [...through].every((zone) => listed.has(zone))) {
          addPair(i, j, fareId);
        }
      }
    }
  }
  if (!pairs.size) {
    return anywhere.size ? { kind: 'flat', fares: distinctPrices([...anywhere].map((id) => v1Fare(attributes.get(id)!))) } : { kind: 'none' };
  }
  const cells: Cells = order.map((_, i) =>
    order.map((_, j) =>
      distinctPrices([...new Set([...anywhere, ...(pairs.get(`${i} ${j}`) ?? [])])].map((id) => v1Fare(attributes.get(id)!))),
    ),
  );
  const flat = flatCell(cells);
  if (flat) {
    return { kind: 'flat', fares: flat };
  }
  const stops = zoneStops(data, trips, order, zoneOf);
  if (stops) {
    return { kind: 'zones', named: false, byStop: true, labels: stops, cells, zones: [], stations: new Map() };
  }
  return { kind: 'zones', named: false, byStop: false, labels: order, cells, zones: order, stations: stationZones(data, trips, zoneOf) };
}

type LegRule = FaresV2['legRules'][number];

function networkRules(v2: FaresV2, network: string, priority: boolean): LegRule[] {
  const legs = v2.legRules.filter((rule) => !rule[8]);
  if (priority) {
    return legs.filter((rule) => rule[1] === '' || rule[1] === network);
  }
  const exact = legs.filter((rule) => rule[1] === network);
  return exact.length ? exact : legs.filter((rule) => !rule[1]);
}

function legRules(byFrom: Map<string, LegRule[]>, starts: string[], ends: Set<string>, priority: boolean, timeframe: (rule: LegRule) => string): LegRule[] {
  const named = [...starts].sort().flatMap((area) => byFrom.get(area) ?? []);
  if (priority) {
    const hits = [...(byFrom.get('') ?? []), ...named].filter((rule) => !rule[3] || ends.has(rule[3]));
    const best = new Map<string, number>();
    for (const rule of hits) {
      best.set(timeframe(rule), Math.max(best.get(timeframe(rule)) ?? 0, rule[7] ?? 0));
    }
    return hits.filter((rule) => (rule[7] ?? 0) === best.get(timeframe(rule)));
  }
  const hits = named.length ? named : (byFrom.get('') ?? []);
  const to = hits.filter((rule) => ends.has(rule[3]));
  return to.length ? to : hits.filter((rule) => !rule[3]);
}

function productFares(v2: FaresV2, rules: LegRule[], timeframe: (rule: LegRule) => string): Fare[] {
  const prices = new Map<string, Map<string, { price: number; currency: string; media: Set<string> }>>();
  for (const rule of rules) {
    const productId = rule[6];
    const rows = v2.products[productId];
    if (!rows) {
      throw new FaresError(
        productId
          ? `fare_leg_rules.txt: fare_product_id '${productId}' is not in fare_products.txt`
          : 'fare_leg_rules.txt: fare_product_id is empty',
      );
    }
    const frame = timeframe(rule);
    for (const [name, mediaId, amount, currency] of rows) {
      if (mediaId && !v2.media[mediaId]) {
        throw new FaresError(`fare_products.txt: fare_media_id '${mediaId}' is not in fare_media.txt`);
      }
      const key = JSON.stringify([name, frame]);
      const byPrice = prices.get(key) ?? new Map();
      prices.set(key, byPrice);
      const price = `${Number(amount)} ${currency}`;
      const entry = byPrice.get(price) ?? { price: Number(amount), currency, media: new Set<string>() };
      entry.media.add(mediaId ? v2.media[mediaId][0] : '');
      byPrice.set(price, entry);
    }
  }
  const out = new Map<string, Fare>();
  for (const [key, byPrice] of prices) {
    const [product, timeframe] = JSON.parse(key) as [string, string];
    for (const { price, currency, media } of byPrice.values()) {
      const f = fare({
        price,
        currency,
        product,
        timeframe,
        media: byPrice.size > 1 ? [...media].filter(Boolean).sort() : [],
      });
      out.set(fareKey(f), f);
    }
  }
  return [...out.values()].sort(
    (a, b) =>
      comparePrice(a, b) ||
      (a.product < b.product ? -1 : a.product > b.product ? 1 : 0) ||
      (a.timeframe < b.timeframe ? -1 : a.timeframe > b.timeframe ? 1 : 0),
  );
}

function v2RouteFares(data: RouteData, networks: string[]): RouteFares {
  const v2 = data.fares!.v2!;
  const priority = v2.legRules.some((rule) => rule[7] !== null);
  const ruleSets = [...new Set(networks)].sort().map((network) => networkRules(v2, network, priority));
  const named = new Set(ruleSets.flat().flatMap((rule) => [rule[2], rule[3]]).filter(Boolean));
  const places = new Map<string, string[]>();
  const zoneOf = memoZones((stop: number): string => {
    const parent = data.stops.parent?.[stop];
    const areas = [
      ...new Set([
        ...(v2.stopAreas[data.stops.id[stop]] ?? []),
        ...(parent !== null && parent !== undefined ? (v2.stopAreas[data.stops.id[parent]] ?? []) : []),
      ]),
    ]
      .filter((area) => named.has(area))
      .sort();
    const key = areas.join('\t');
    places.set(key, areas);
    return key;
  });
  const timeframe = (rule: LegRule) => ruleTimeframe(v2, rule);
  const indexes = ruleSets.map((rules) => {
    const byFrom = new Map<string, LegRule[]>();
    for (const rule of rules) {
      const listed = byFrom.get(rule[2]);
      if (listed) listed.push(rule);
      else byFrom.set(rule[2], [rule]);
    }
    return byFrom;
  });
  const trips = routeTrips(data);
  let order = zoneOrder(trips, zoneOf);
  let cells: Cells = order.map((start) =>
    order.map((end) =>
      productFares(
        v2,
        indexes.flatMap((byFrom) => legRules(byFrom, places.get(start)!, new Set(places.get(end)!), priority, timeframe)),
        timeframe,
      ),
    ),
  );
  // Places with no fare from or to them.
  const keep = order.map((_, i) => i).filter((i) => cells[i].some((c) => c.length) || cells.some((row) => row[i].length));
  order = keep.map((i) => order[i]);
  cells = keep.map((i) => keep.map((j) => cells[i][j]));
  if (!order.length) {
    return { kind: 'none' };
  }
  const flat = samePrices(cells);
  if (flat) {
    return { kind: 'flat', fares: flat };
  }
  const labels = order.map((key) =>
    places
      .get(key)!
      .map((area) => v2.areas[area] || area)
      .sort()
      .join(' / '),
  );
  return { kind: 'zones', named: true, byStop: false, labels, cells, zones: order, stations: stationZones(data, trips, zoneOf) };
}

/**
 * The route group's fares: v2 when the feed has leg rules (`v2`), else v1.
 * `network` is the group's network, `agencies` its routes' agencies.
 */
export function routeFares(data: RouteData, v2: boolean, network: string, agencies: Set<string>): RouteFares {
  if (v2) {
    return data.fares?.v2?.legRules.length ? v2RouteFares(data, [network]) : { kind: 'none' };
  }
  return v1RouteFares(data, agencies);
}
