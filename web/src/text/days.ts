// Day type names and clock labels, as the Python build's gtfs/service.py
// and pages.py write them, over epoch days.
import { weekdayOf, type EpochDay } from 'gtfs-zone-web-common/gtfs/service-rule';

import type { PlainText } from '../i18n';
import { joinAnd, type UiLocale } from '../i18n/format';

const DAY_MS = 86_400_000;

function format(day: EpochDay, locale: UiLocale, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat(locale, { ...options, timeZone: 'UTC' }).format(new Date(day * DAY_MS));
}

/** 'Oct 12', '12 oct.'. */
export function shortDate(day: EpochDay, locale: UiLocale): string {
  return format(day, locale, { month: 'short', day: 'numeric' });
}

/** 'Sat, Oct 31', 'sam. 31 oct.'. */
export function weekdayDate(day: EpochDay, locale: UiLocale): string {
  return format(day, locale, { weekday: 'short', month: 'short', day: 'numeric' });
}

/** 'Monday' to 'Sunday' in `locale`, as labels. */
export function weekdayNames(locale: UiLocale): string[] {
  // 2024-01-01 was a Monday.
  const monday = Date.UTC(2024, 0, 1) / DAY_MS;
  return Array.from({ length: 7 }, (_, i) => format(monday + i, locale, { weekday: 'long' }));
}

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** 'Weekday', 'Monday to Thursday', 'Tuesday and Friday'; with `plural`, 'Weekdays', 'Tuesdays and Fridays'. */
export function weekdayName({ t, locale }: PlainText, weekdays: Iterable<number>, plural = false): string {
  const days = [...new Set(weekdays)].sort((a, b) => a - b);
  const id = days.join('');
  if (id === '01234') return t(plural ? 'days.weekdays' : 'days.weekday');
  if (id === '56') return t(plural ? 'days.weekends' : 'days.weekend');
  if (id === '0123456') return t('days.daily');
  let names = days.map((day) => weekdayNames(locale)[day]);
  if (days.length >= 3 && days[days.length - 1] - days[0] === days.length - 1) {
    return capitalize(t('days.range', { first: names[0], last: names[names.length - 1] }));
  }
  if (plural) {
    names = names.map((day) => t('days.plural', { day }));
  }
  return capitalize(joinAnd(names, locale));
}

/** A day label inside a sentence: lower case where the locale writes weekdays so. */
export function inText(label: string, locale: UiLocale): string {
  const first = weekdayNames(locale)[0].charAt(0);
  return first !== first.toUpperCase() ? label.charAt(0).toLowerCase() + label.slice(1) : label;
}

export function datesLabel(dates: EpochDay[], locale: UiLocale): string {
  return dates.map((day) => weekdayDate(day, locale)).join(', ');
}

/** `dates` split into runs with no date of `within` missing in between. */
export function dateRuns(dates: Iterable<EpochDay>, within: EpochDay[]): EpochDay[][] {
  const wanted = new Set(dates);
  const runs: EpochDay[][] = [];
  let current: EpochDay[] = [];
  for (const day of [...within].sort((a, b) => a - b)) {
    if (wanted.has(day)) {
      current.push(day);
    } else if (current.length) {
      runs.push(current);
      current = [];
    }
  }
  if (current.length) {
    runs.push(current);
  }
  return runs;
}

/** Dates as ranges over `within`: 'Oct 12 to Oct 23, Sat, Oct 31'; runs of two are listed. */
export function spanLabel(text: PlainText, dates: EpochDay[], within: EpochDay[]): string {
  return dateRuns(dates, within)
    .map((run) =>
      run.length <= 2
        ? datesLabel(run, text.locale)
        : text.t('range.both', {
            start: shortDate(run[0], text.locale),
            end: shortDate(run[run.length - 1], text.locale),
          }),
    )
    .join(', ');
}

/** 'Weekday, Oct 12 to Oct 16', 'Sundays, Oct 4 to Oct 18', or the dates when no run is longer than two. */
export function exceptionName(text: PlainText, dates: EpochDay[], span: { start: EpochDay; days: number }): string {
  const weekdays = new Set(dates.map(weekdayOf));
  const within: EpochDay[] = [];
  for (let day = span.start; day < span.start + span.days; day++) {
    if (weekdays.has(weekdayOf(day))) {
      within.push(day);
    }
  }
  if (dateRuns(dates, within).every((run) => run.length <= 2)) {
    return capitalize(datesLabel(dates, text.locale));
  }
  const name = weekdayName(text, weekdays, weekdays.size === 1);
  return `${name}, ${spanLabel(text, dates, within)}`;
}

export type TimeFormat = '12h' | '24h';

/** A time of day as '7:30 PM' (12h) or '19:30' (24h), '+1' past the service day. */
export function clockLabel(seconds: number, format: TimeFormat): string {
  const minutes = Math.floor(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const rest = minutes - days * 1440;
  const hours = Math.floor(rest / 60);
  const minute = String(rest % 60).padStart(2, '0');
  let label =
    format === '24h'
      ? `${String(hours).padStart(2, '0')}:${minute}`
      : `${((hours + 11) % 12) + 1}:${minute} ${hours >= 12 ? 'PM' : 'AM'}`;
  if (days) {
    label += ` ${days > 0 ? '+' : ''}${days}`;
  }
  return label;
}
