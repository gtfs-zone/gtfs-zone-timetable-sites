// A route's GTFS-Flex booking rules as the island lists them: mark, lines
// of text and links. A port of pages.py's booking_views and booking_lines.
import type { BookingRule } from '../../../schema/site-data';
import type { PlainText } from '../i18n';
import { clockLabel, type TimeFormat } from '../text/days';

export interface BookingView {
  mark: string;
  lines: string[];
  phone: string;
  infoUrl: string;
  bookingUrl: string;
}

/** The rule's type and prior notice, then its messages, as given. */
function bookingLines({ t }: PlainText, rule: BookingRule, format: TimeFormat): string[] {
  const kind = rule.type;
  const lines = [
    kind === null ? t('booking.no_type') : kind === 0 || kind === 1 || kind === 2 ? t(`booking.type_${kind}`) : t('booking.type', { value: kind }),
  ];
  if (rule.priorNoticeMin !== null) lines.push(t('booking.min', { count: rule.priorNoticeMin }));
  if (rule.priorNoticeMax !== null) lines.push(t('booking.max', { count: rule.priorNoticeMax }));
  for (const [edge, day, seconds] of [
    ['start', rule.priorNoticeStartDay, rule.priorNoticeStartTime],
    ['last', rule.priorNoticeLastDay, rule.priorNoticeLastTime],
  ] as const) {
    if (day !== null && seconds !== null) {
      lines.push(t(`booking.${edge}_time`, { count: day, time: clockLabel(seconds, format) }));
    } else if (day !== null) {
      lines.push(t(`booking.${edge}`, { count: day }));
    }
  }
  if (rule.priorNoticeService) lines.push(t('booking.service', { service: rule.priorNoticeService }));
  if (rule.message) lines.push(rule.message);
  if (rule.pickupMessage) lines.push(t('booking.pickup', { message: rule.pickupMessage }));
  if (rule.dropOffMessage) lines.push(t('booking.drop_off', { message: rule.dropOffMessage }));
  return lines;
}

/** The route's booking rules by mark (`bookingMarks`); a rule id the route file lacks says so. */
export function bookingViews(
  text: PlainText,
  rules: Record<string, BookingRule> | undefined,
  marks: ReadonlyMap<string, string>,
  format: TimeFormat,
): BookingView[] {
  return [...marks].map(([id, mark]) => {
    const rule = rules?.[id];
    if (!rule) return { mark, lines: [text.t('booking.missing', { id })], phone: '', infoUrl: '', bookingUrl: '' };
    return { mark, lines: bookingLines(text, rule, format), phone: rule.phone, infoUrl: rule.infoUrl, bookingUrl: rule.bookingUrl };
  });
}
