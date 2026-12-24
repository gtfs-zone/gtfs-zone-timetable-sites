// Every fare of a feed's routes for the fares page, from fares.json: v2
// products by network when the feed has leg rules, else v1 fares by agency.
// A port of fares.py's site_fares.
import type { FaresV1, FaresV2, FeedFares, FeedSummary } from '../../../schema/site-data';

/** The feed's fares cannot be read or linked. */
export class FaresError extends Error {}

/** v1 transfers included in a fare. */
export interface Transfers {
  /** null: unlimited. */
  count: number | null;
  /** Seconds. */
  duration: number | null;
}

export interface Fare {
  price: number;
  currency: string;
  /** v1: 0 paid on board, 1 paid before boarding. */
  paymentMethod: number | null;
  transfers: Transfers | null;
  /** v2: fare_product_name, the media names at this price, the timeframe group when not all day. */
  product: string;
  media: string[];
  timeframe: string;
}

/** The fares of one v2 network or v1 agency, cheapest first; no name for fares of any network or agency. */
export interface FareGroup {
  name: string;
  fares: Fare[];
}

export interface LegGroup {
  /** Network names, empty for any network. */
  networks: string[];
  products: string[];
  /** The area every leg of the group starts in, empty when they differ. */
  fromArea: string;
}

export interface TransferRule {
  /** null: any leg. */
  fromLegs: LegGroup | null;
  toLegs: LegGroup | null;
  /** null or 1: one transfer; -1: unlimited. */
  count: number | null;
  /** Seconds. */
  duration: number | null;
  /** 0: first fare plus fee, 1: both fares plus fee, 2: the fee only. */
  fareTransferType: number;
  fee: Fare[];
}

export interface SiteFares {
  groups: FareGroup[];
  transfers: TransferRule[];
}

const DAY_SECONDS = 24 * 3600;

function compare(a: string | number, b: string | number): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

function byPrice(a: Fare, b: Fare): number {
  return (
    compare(a.price, b.price) ||
    compare(a.currency, b.currency) ||
    compare(a.product, b.product) ||
    compare(a.timeframe, b.timeframe)
  );
}

// A feed with a product per pair of stops has up to 250,000: past this many a
// group lists its prices alone.
const MAX_PRODUCTS = 500;

function byName(a: FareGroup, b: FareGroup): number {
  return compare(Number(a.name !== ''), Number(b.name !== '')) || compare(a.name, b.name);
}

export function fare(fields: Partial<Fare> & Pick<Fare, 'price' | 'currency'>): Fare {
  return { paymentMethod: null, transfers: null, product: '', media: [], timeframe: '', ...fields };
}

/** One fare per price, cheapest first; payment method and transfers dropped where they differ at a price. */
export function distinctPrices(fares: Fare[]): Fare[] {
  const byKey = new Map<string, Fare[]>();
  for (const f of fares) {
    const key = `${f.price}\u0000${f.currency}`;
    const same = byKey.get(key);
    if (same) same.push(f);
    else byKey.set(key, [f]);
  }
  return [...byKey.values()]
    .map((same) => {
      const methods = new Set(same.map((f) => f.paymentMethod));
      const transfers = new Set(same.map((f) => JSON.stringify(f.transfers)));
      return fare({
        price: same[0].price,
        currency: same[0].currency,
        paymentMethod: methods.size === 1 ? same[0].paymentMethod : null,
        transfers: transfers.size === 1 ? same[0].transfers : null,
      });
    })
    .sort(byPrice);
}

type Routes = FeedFares['routes'];

/** route_id to its agency and network: fares.json's, else the summary's route groups (routes with trips). */
function routeIndex(summary: FeedSummary, routes: Routes): Map<string, { agency: string; network: string }> {
  if (routes) {
    return new Map(Object.entries(routes).map(([id, [agency, network]]) => [id, { agency, network }]));
  }
  return new Map(
    summary.routes.flatMap((group) =>
      group.ids.map((id) => [id, { agency: group.agency, network: group.network ?? '' }] as const),
    ),
  );
}

function unknownFare(fareId: string): FaresError {
  return new FaresError(`fare_rules.txt: fare_id '${fareId}' is not in fare_attributes.txt`);
}

/**
 * The v1 fares that apply to a route of the feed, by agency: fares with no
 * rules, or a rule with an empty or known route_id. `agencyNames` names them.
 */
export function v1SiteFares(
  v1: FaresV1,
  summary: FeedSummary,
  agencyNames: Map<string, string>,
  routeRows?: Routes,
): SiteFares | null {
  const routes = routeIndex(summary, routeRows);
  const attributes = new Map(v1.attributes.map((a) => [a.id, a]));
  const ruled = new Set<string>();
  const used = new Set<string>();
  for (const [fareId, routeId] of v1.rules) {
    if (!attributes.has(fareId)) {
      throw unknownFare(fareId);
    }
    ruled.add(fareId);
    if (!routeId || routes.has(routeId)) {
      used.add(fareId);
    }
  }
  const agencyIds = new Set([...routes.values()].map((route) => route.agency));
  const byAgency = new Map<string, Fare[]>();
  for (const a of attributes.values()) {
    if (ruled.has(a.id) && !used.has(a.id)) {
      continue;
    }
    let agency = a.agency;
    if (agency && !agencyIds.has(agency)) {
      continue;
    }
    if (!agency && agencyIds.size === 1) {
      agency = [...agencyIds][0];
    }
    const listed = byAgency.get(agency) ?? [];
    byAgency.set(agency, listed);
    listed.push(
      fare({
        price: Number(a.price),
        currency: a.currency,
        paymentMethod: a.payment,
        transfers: { count: a.transfers, duration: a.transferDuration },
      }),
    );
  }
  const groups = [...byAgency.entries()]
    .map(([agency, listed]) => ({ name: agencyNames.get(agency) ?? agency, fares: distinctPrices(listed) }))
    .sort(byName);
  return groups.length ? { groups, transfers: [] } : null;
}

/** Whether a timeframe group (empty: none) covers the whole day. */
function allDay(v2: FaresV2, group: string): boolean {
  if (!group) {
    return true;
  }
  const frames = v2.timeframes[group];
  if (!frames) {
    throw new FaresError(`fare_leg_rules.txt: timeframe_group_id '${group}' is not in timeframes.txt`);
  }
  return frames.every(([start, end]) => (start ?? 0) === 0 && (end === null || end === DAY_SECONDS));
}

type LegRule = FaresV2['legRules'][number];

/** The rule's timeframe group when it is not all day, else empty. */
export function ruleTimeframe(v2: FaresV2, rule: LegRule): string {
  const [, , , , from, to] = rule;
  if (!allDay(v2, to)) {
    throw new FaresError(
      `fare_leg_rules.txt: to_timeframe_group_id '${to}' is not all day, which these pages do not show`,
    );
  }
  return allDay(v2, from) ? '' : from;
}

function unknownProduct(table: string, productId: string): FaresError {
  if (!productId) {
    return new FaresError(`${table}.txt: fare_product_id is empty`);
  }
  return new FaresError(`${table}.txt: fare_product_id '${productId}' is not in fare_products.txt`);
}

/**
 * The (fare_product_id, timeframe) products, cheapest first: one fare per
 * product name and timeframe, or per price with its media when the price
 * depends on the media (or always with `allMedia`).
 */
export function pricedProducts(
  v2: FaresV2,
  products: [productId: string, timeframe: string][],
  allMedia = false,
  table = 'fare_leg_rules',
): Fare[] {
  const prices = new Map<string, { name: string; frame: string; byPrice: Map<string, Set<string>> }>();
  for (const [productId, frame] of products) {
    const rows = v2.products[productId];
    if (!rows) {
      throw unknownProduct(table, productId);
    }
    for (const [name, mediaId, amount, currency] of rows) {
      if (mediaId && !v2.media[mediaId]) {
        throw new FaresError(`fare_products.txt: fare_media_id '${mediaId}' is not in fare_media.txt`);
      }
      const key = `${name}\u0000${frame}`;
      const entry = prices.get(key) ?? { name, frame, byPrice: new Map() };
      prices.set(key, entry);
      const priceKey = `${Number(amount)}\u0000${currency}`;
      const media = entry.byPrice.get(priceKey) ?? new Set<string>();
      entry.byPrice.set(priceKey, media);
      media.add(mediaId ? v2.media[mediaId][0] : '');
    }
  }
  const out = new Map<string, Fare>();
  for (const { name, frame, byPrice } of prices.values()) {
    const several = allMedia || byPrice.size > 1;
    for (const [priceKey, media] of byPrice) {
      const [amount, currency] = priceKey.split('\u0000');
      const f = fare({
        price: Number(amount),
        currency,
        product: name,
        media: several ? [...media].filter(Boolean).sort() : [],
        timeframe: frame,
      });
      out.set(JSON.stringify(f), f);
    }
  }
  return [...out.values()].sort(byPrice);
}

/** The v2 products of each network the feed's routes are on, every media at each price, and the transfer rules. */
export function v2SiteFares(v2: FaresV2, summary: FeedSummary, routes?: Routes): SiteFares | null {
  const networks = new Set([...routeIndex(summary, routes).values()].map((route) => route.network));
  const byNetwork = new Map<string, LegRule[]>();
  for (const rule of v2.legRules) {
    const [, network, , , , , , , transferOnly] = rule;
    if (transferOnly) {
      continue;
    }
    if (!network || networks.has(network)) {
      const listed = byNetwork.get(network);
      if (listed) listed.push(rule);
      else byNetwork.set(network, [rule]);
    }
  }
  const names = v2.networks ?? {};
  const groups = [...byNetwork.entries()]
    .map(([network, rules]) => {
      const products = pricedProducts(
        v2,
        rules.map((rule) => [rule[6], ruleTimeframe(v2, rule)]),
        true,
      );
      return { name: names[network] || network, fares: products.length > MAX_PRODUCTS ? distinctPrices(products) : products };
    })
    .sort(byName);
  return groups.length ? { groups, transfers: transferRules(v2) } : null;
}

/** The transfer rules, leg groups named by networks, product names and the area all their legs start in; each once. */
export function transferRules(v2: FaresV2): TransferRule[] {
  const networkNames = v2.networks ?? {};
  const networks = new Map<string, Set<string>>();
  const names = new Map<string, Set<string>>();
  const starts = new Map<string, Set<string>>();
  const add = (map: Map<string, Set<string>>, key: string, values: string[]) => {
    const set = map.get(key) ?? new Set<string>();
    map.set(key, set);
    values.forEach((value) => set.add(value));
  };
  for (const [group, network, fromArea, , , , productId] of v2.legRules) {
    if (!group) {
      continue;
    }
    add(starts, group, [fromArea]);
    const rows = v2.products[productId];
    if (!rows) {
      throw unknownProduct('fare_leg_rules', productId);
    }
    add(names, group, rows.map(([name]) => name));
    add(networks, group, [networkNames[network] || network]);
  }
  const legs = (group: string): LegGroup | null => {
    if (!group) {
      return null;
    }
    if (!names.has(group)) {
      throw new FaresError(`fare_transfer_rules.txt: leg_group_id '${group}' is not in fare_leg_rules.txt`);
    }
    const areas = [...starts.get(group)!];
    const area = areas.length === 1 ? areas[0] : '';
    return {
      networks: [...networks.get(group)!].filter(Boolean).sort(),
      products: [...names.get(group)!].sort(),
      fromArea: v2.areas[area] || area,
    };
  };
  const out = new Map<string, TransferRule>();
  for (const [from, to, count, duration, , type, productId] of v2.transferRules ?? []) {
    const rule: TransferRule = {
      fromLegs: legs(from),
      toLegs: legs(to),
      count,
      duration,
      fareTransferType: type,
      fee: productId ? pricedProducts(v2, [[productId, '']], false, 'fare_transfer_rules') : [],
    };
    const key = JSON.stringify(rule);
    if (!out.has(key)) {
      out.set(key, rule);
    }
  }
  return [...out.values()];
}

/** The feed's fares: v2 with leg rules, else v1; null without fares. */
export function siteFares(
  fares: Pick<FeedFares, 'v1' | 'v2' | 'routes'>,
  summary: FeedSummary,
  agencyNames: Map<string, string>,
): SiteFares | null {
  if (fares.v2?.legRules.length) {
    return v2SiteFares(fares.v2, summary, fares.routes);
  }
  if (fares.v1?.attributes.length) {
    return v1SiteFares(fares.v1, summary, agencyNames, fares.routes);
  }
  return null;
}
