// Fares as text: prices, transfers, timeframes, the fares page's sections
// and transfer lines. A port of pages.py's fare_text, fare_sections and
// transfer_text.
import type { FaresV2 } from '../../../schema/site-data';
import type { Text, UiLocale } from '../i18n';
import type { Fare, LegGroup, SiteFares, TransferRule, Transfers } from './site';

export type TimeFormat = '12h' | '24h';
type Timeframes = FaresV2['timeframes'];

const DAY_SECONDS = 24 * 3600;

/** '$1.25', '1,25 $US'; the amount and code for a code Intl does not know. */
export function price(amount: number, currency: string, locale: UiLocale): string {
  try {
    return new Intl.NumberFormat(locale, { style: 'currency', currency }).format(amount);
  } catch {
    return `${amount} ${currency}`.trim();
  }
}

/** Clock time for prose: '7:30 PM', '19:30', with '+1' past midnight. */
export function clockLabel(seconds: number, format: TimeFormat): string {
  const minutes = Math.floor(seconds / 60);
  const days = Math.floor(minutes / (24 * 60));
  const rest = minutes - days * 24 * 60;
  const hours = Math.floor(rest / 60);
  const minute = String(rest % 60).padStart(2, '0');
  let label =
    format === '24h'
      ? `${String(hours).padStart(2, '0')}:${minute}`
      : `${((hours + 11) % 12) + 1}:${minute} ${hours >= 12 ? 'PM' : 'AM'}`;
  if (days) {
    label += ` +${days}`;
  }
  return label;
}

/** '60 min', whole minutes rounded up. */
export function durationText({ t }: Text, seconds: number): string {
  return t('fare.minutes', { n: Math.ceil(seconds / 60) });
}

/** '1 free transfer within 60 min', 'no free transfers', or empty when the feed leaves both blank. */
export function transfersText(text: Text, { count, duration }: Transfers): string {
  const { t } = text;
  if (count === 0) {
    return duration ? t('fare.valid_for', { duration: durationText(text, duration) }) : t('fare.no_transfers');
  }
  if (count === null && !duration) {
    return '';
  }
  const transfers = count === null ? t('fare.unlimited') : t('fare.transfers', { count });
  return duration ? t('fare.within', { transfers, duration: durationText(text, duration) }) : transfers;
}

/** '7:00 AM to 9:00 AM', each window of a timeframe group. */
export function timeframeText({ t }: Text, frames: Timeframes[string], format: TimeFormat): string {
  return frames
    .map(([start, end]) =>
      t('fare.times', { start: clockLabel(start ?? 0, format), end: clockLabel(end ?? DAY_SECONDS, format) }),
    )
    .join(', ');
}

/**
 * '$1.25, 1 free transfer within 60 min'; with `several`, the payment method
 * too. A v2 fare: '$1.70 with Smart card (Bus fare)', and its timeframe's hours.
 */
export function fareText(
  text: Text,
  fare: Fare,
  several: boolean,
  timeframes: Timeframes = {},
  format: TimeFormat = '24h',
): string {
  const { t, locale } = text;
  let line = price(fare.price, fare.currency, locale);
  if (fare.media.length) {
    line = t('fare.media', { price: line, media: fare.media.join(', ') });
  }
  if (fare.product) {
    line = t('fare.product', { price: line, product: fare.product });
  }
  if (fare.timeframe) {
    return t('fare.during', { fare: line, times: timeframeText(text, timeframes[fare.timeframe] ?? [], format) });
  }
  if (several && fare.paymentMethod !== null) {
    line = t(fare.paymentMethod ? 'fare.before_boarding' : 'fare.on_board', { price: line });
  }
  const extra = fare.transfers ? transfersText(text, fare.transfers) : '';
  return extra ? t('fare.with', { fare: line, transfers: extra }) : line;
}

export interface FareSection {
  /** Empty when the site has one section. */
  heading: string;
  lines: string[];
}

/** A section per fare group, a line per fare. */
export function fareSections(text: Text, fares: SiteFares, timeframes: Timeframes = {}, format: TimeFormat = '24h'): FareSection[] {
  const one = fares.groups.length === 1;
  return fares.groups.map((group) => ({
    heading: one ? '' : group.name || text.t('fares.any_routes'),
    lines: group.fares.map((fare) => fareText(text, fare, group.fares.length > 1, timeframes, format)),
  }));
}

/** 'Subway one-way fare (rapid_transit, from Airport)', or 'any fare'. */
export function legsText({ t }: Text, legs: LegGroup | null): string {
  if (!legs) {
    return t('fare.any_leg');
  }
  const products = legs.products.join(' / ');
  const where = [...legs.networks];
  if (legs.fromArea) {
    where.push(t('fare.from_area', { area: legs.fromArea }));
  }
  return where.length ? t('fare.legs', { products, networks: where.join(', ') }) : products;
}

/** 'Local Bus one-way fare (local_bus) to Subway one-way fare (rapid_transit): $0.70 (Subway transfer) extra, within 120 min'. */
export function transferText(text: Text, rule: TransferRule): string {
  const { t } = text;
  const fee = rule.fee.map((fare) => fareText(text, fare, false)).join(' / ');
  let terms: string[];
  if (rule.fareTransferType === 1) {
    terms = [fee ? t('fare.both_fares_fee', { fee }) : t('fare.both_fares')];
  } else if (fee) {
    terms = [t(rule.fareTransferType === 2 ? 'fare.fee_only' : 'fare.transfer_fee', { fee })];
  } else {
    terms = [t('fare.transfer_free')];
  }
  if (rule.count === -1) {
    terms.push(t('fare.transfer_any'));
  } else if (rule.count && rule.count > 1) {
    terms.push(t('fare.transfer_up_to', { count: rule.count }));
  }
  if (rule.duration) {
    terms.push(t('fare.transfer_within', { duration: durationText(text, rule.duration) }));
  }
  return t('fare.transfer', {
    from_legs: legsText(text, rule.fromLegs),
    to_legs: legsText(text, rule.toLegs),
    terms: terms.join(', '),
  });
}
