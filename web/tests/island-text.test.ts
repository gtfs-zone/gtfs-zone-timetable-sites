import { describe, expect, it } from 'vitest';

import { en } from '../src/i18n/catalog.en';
import { islandText, UI_LOCALES } from '../src/i18n';
import { COUNTRY_TEXT, ROOT_TEXT, SYSTEM_MAP_TEXT, TIMETABLE_TEXT } from '../src/islands/keys';

describe('islandText', () => {
  const sets = [ROOT_TEXT, COUNTRY_TEXT, SYSTEM_MAP_TEXT, TIMETABLE_TEXT];

  it('names only catalog keys', () => {
    const strings = en as Record<string, string>;
    for (const { keys, plurals } of sets) {
      for (const key of keys) expect(strings[key], key).toBeTruthy();
      for (const key of plurals) expect(strings[`${key}_other`], key).toBeTruthy();
    }
  });

  it.each(UI_LOCALES)('%s gives every plural category its language uses', (locale) => {
    const categories = new Intl.PluralRules(locale).resolvedOptions().pluralCategories;
    for (const { keys, plurals } of sets) {
      const text = islandText(locale, keys, plurals);
      for (const key of plurals) expect(Object.keys(text[key]).sort(), key).toEqual([...categories].sort());
    }
  });

  it('keeps placeholders for the browser to fill', () => {
    expect(islandText('en', ['root.modified'], ['root.feeds'])).toEqual({
      'root.modified': 'updated {date}',
      'root.feeds': { one: '{count} feed', other: '{count} feeds' },
    });
    const pl = islandText('pl', [], ['root.feeds'])['root.feeds'] as Record<string, string>;
    expect(pl.few).toBe('{count} feedy');
  });
});
