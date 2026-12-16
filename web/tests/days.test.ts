import { epochDay } from 'gtfs-zone-web-common/gtfs/service-rule';
import { describe, expect, it } from 'vitest';

import { text } from '../src/i18n';
import { clockLabel, exceptionName, inText, weekdayName } from '../src/text/days';

const en = text('en');

describe('weekdayName', () => {
  it('names the usual sets, ranges and lists', () => {
    expect(weekdayName(en, [0, 1, 2, 3, 4])).toBe('Weekday');
    expect(weekdayName(en, [5, 6])).toBe('Weekend');
    expect(weekdayName(en, [0, 1, 2, 3])).toBe('Monday to Thursday');
    expect(weekdayName(en, [1, 4])).toBe('Tuesday and Friday');
    expect(weekdayName(en, [6], true)).toBe('Sundays');
  });

  it('is lower case in a sentence where the locale writes weekdays so', () => {
    expect(inText(weekdayName(text('fr'), [5, 6]), 'fr')).toBe('fin de semaine');
    expect(inText('Weekend', 'en')).toBe('Weekend');
  });
});

describe('exceptionName', () => {
  const span = { start: epochDay('2026-10-01'), days: 92 };

  it('lists short runs of dates', () => {
    expect(exceptionName(en, [epochDay('2026-11-26')], span)).toBe('Thu, Nov 26');
  });

  it('names longer runs by weekday and range', () => {
    const dates = [12, 13, 14, 15, 16].map((d) => epochDay(`2026-10-${d}`));
    expect(exceptionName(en, dates, span)).toBe('Weekday, Oct 12 to Oct 16');
  });
});

describe('clockLabel', () => {
  it('writes 12h and 24h times, with the day past the service day', () => {
    expect(clockLabel(5 * 3600 + 16 * 60, '12h')).toBe('5:16 AM');
    expect(clockLabel(24 * 3600 + 47 * 60, '12h')).toBe('12:47 AM +1');
    expect(clockLabel(19 * 3600 + 30 * 60, '24h')).toBe('19:30');
  });
});
