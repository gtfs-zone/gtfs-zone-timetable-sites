// Zone fares as the timetable island shows them: from-to charts and the zone
// badge of each stop in the tables. A port of pages.py's fare_charts,
// zone_labels and fare_badges.
import type { RouteData } from '../../../schema/site-data';
import type { PlainText } from '../i18n';
import { routeFares, type ZoneFares } from './route';
import { FaresError } from './site';
import { price } from './text';

/** The route group's fares when they are by zone or stop; null otherwise, or when they cannot be read. `v2`: the feed has leg rules. */
export function zoneFares(data: RouteData, v2: boolean, network: string): ZoneFares | null {
  try {
    const fares = routeFares(data, v2, network, new Set(data.routes.map((r) => r.agency)));
    return fares.kind === 'zones' ? fares : null;
  } catch (err) {
    if (err instanceof FaresError) return null;
    throw err;
  }
}

/** A from-to fare table: each row a place and its prices, one per column of `heads`; a triangle has shorter rows. */
export interface FareChart {
  caption: string;
  note: string;
  heads: string[];
  rows: [string, string[]][];
}

/** Each place's label: 'Zone 1' for a v1 zone, the area name for v2, the stop name (`stopName` of its station) when places are stops. */
export function zoneLabels({ t }: PlainText, fares: ZoneFares, stopName: (id: string) => string): string[] {
  if (fares.named) return fares.labels.map((label) => label || t('fare.other_stops'));
  if (fares.zones.length) return fares.labels.map((zone) => t('fare.zone', { zone }));
  return fares.labels.map(stopName);
}

/** The charts of zone fares, one per payment method when prices depend on it; a triangle when every ride costs the same both ways. */
export function fareCharts(text: PlainText, fares: ZoneFares, stopName: (id: string) => string): FareChart[] {
  const { t, locale } = text;
  const labels = zoneLabels(text, fares, stopName);
  const methods = [
    ...new Set(fares.cells.flatMap((row) => row.flatMap((cell) => cell.map((f) => f.paymentMethod))).filter((m) => m !== null)),
  ].sort((a, b) => a - b);
  const groups: (number | null)[] = methods.length > 1 ? methods : [null];
  return groups.map((method) => {
    const texts = fares.cells.map((row) =>
      row.map((cell) =>
        [
          ...new Set(
            cell
              .filter((f) => method === null || f.paymentMethod === method || f.paymentMethod === null)
              .map((f) => price(f.price, f.currency, locale)),
          ),
        ].join(' / '),
      ),
    );
    const size = texts.length;
    let symmetric = true;
    for (let i = 0; i < size; i++) for (let j = 0; j < i; j++) symmetric &&= texts[i][j] === texts[j][i];
    const within = texts.some((row, i) => row[i]);
    const places = fares.zones.length ? 'zones' : 'stops';
    let rows: [string, string[]][];
    let heads: string[];
    let note: string;
    if (symmetric) {
      // Row i holds the rides to every earlier place.
      rows = [];
      for (let i = within ? 0 : 1; i < size; i++) rows.push([labels[i], texts[i].slice(0, within ? i + 1 : i)]);
      heads = labels.slice(0, within ? size : size - 1);
      note = t(`fare.between_${places}`);
    } else {
      rows = texts.map((row, i) => [labels[i], row]);
      heads = labels;
      note = t(`fare.from_${places}`);
    }
    const caption = method === null ? '' : t(method ? 'fare.paid_before' : 'fare.paid_on_board');
    return { caption, note, heads, rows };
  });
}

/** Badge text by station for stops in a zone fare chart, else none. */
export function fareBadges(text: PlainText, fares: ZoneFares): Map<string, string> {
  if (!fares.zones.length) return new Map();
  const all = zoneLabels(text, fares, (id) => id);
  const labels = new Map(fares.zones.map((zone, i) => [zone, all[i]]));
  const out = new Map<string, string>();
  for (const [station, zone] of fares.stations) {
    const label = labels.get(zone);
    if (label !== undefined) out.set(station, label);
  }
  return out;
}
