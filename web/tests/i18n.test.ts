import { describe, expect, it } from 'vitest';

import { en } from '../src/i18n/catalog.en';
import { countryName, dateRange, Html, joinSentences, languageName, text, TRANSLATIONS, UI_LOCALES } from '../src/i18n';

const PLURAL = /_(zero|one|two|few|many|other)$/;
const SAMPLES = [...Array.from({ length: 200 }, (_, i) => i), 1000, 1_000_000, 1.5];

describe('catalogs', () => {
  const plain = Object.keys(en).filter((key) => !PLURAL.test(key));
  const plurals = [...new Set(Object.keys(en).filter((key) => PLURAL.test(key)).map((key) => key.replace(PLURAL, '')))];

  it.each(Object.entries(TRANSLATIONS))('%s has every key, translated', (_, catalog) => {
    const strings = catalog as Record<string, string | undefined>;
    for (const key of plain) {
      expect(strings[key], key).toBeTruthy();
    }
  });

  it.each(UI_LOCALES)('%s has every plural category its language needs', (locale) => {
    const strings = (locale === 'en' ? en : TRANSLATIONS[locale]) as Record<string, string | undefined>;
    const rules = new Intl.PluralRules(locale);
    const categories = new Set(SAMPLES.map((n) => rules.select(n)));
    for (const base of plurals) {
      for (const category of categories) {
        expect(strings[`${base}_${category}`], `${base}_${category}`).toBeTruthy();
      }
    }
  });
});

describe('text', () => {
  it('picks plural forms by language', () => {
    expect(text('en').t('country.routes', { count: 1 })).toBe('1 route');
    expect(text('pl').t('country.routes', { count: 5 })).toBe('5 linii');
    expect(text('pl').t('country.routes', { count: 3 })).toBe('3 linie');
  });

  it('picks a plural form by another number than the count shown', () => {
    expect(text('en').tn('sources.reach_tip', 1, { count: 1, total: 1, share: '100%' })).toBe('1 of its 1 feed (100%)');
    expect(text('pl').tn('sources.reach_tip', 5, { count: 1, total: 5, share: '20%' })).toBe('1 z 5 feedów (20%)');
  });

  it('drops a period after a value that ends in one', () => {
    const { t } = text('en');
    expect(t('reason.http_error_detail', { detail: 'HTTP 404.' })).toBe('Download failed: HTTP 404.');
  });

  it('escapes text and keeps marked HTML', () => {
    const { tHtml } = text('en');
    expect(tHtml('root.country_pages', { links: new Html('<a href="x">A</a>') })).toBe(
      'Timetables by country: <a href="x">A</a>',
    );
    expect(tHtml('reason.http_error_detail', { detail: '<b>' })).toBe('Download failed: &lt;b&gt;');
  });

  it('formats dates, ranges and names', () => {
    expect(dateRange(text('en'), '2026-01-02', '2029-12-31')).toBe('Jan 2, 2026 to Dec 31, 2029');
    expect(dateRange(text('en'), undefined, undefined)).toBe('');
    expect(languageName('fr')).toBe('Français');
    expect(countryName('us', 'fr')).toBe('États-Unis');
    expect(countryName('aa', 'en', 'Nowhere')).toBe('Nowhere');
  });
});

describe('joinSentences', () => {
  it('spaces sentences except in Japanese and Chinese', () => {
    expect(joinSentences(['One.', 'Two.'], 'en')).toBe('One. Two.');
    expect(joinSentences(['一。', '二。'], 'ja')).toBe('一。二。');
    expect(joinSentences(['一。', '二。'], 'zh-Hant')).toBe('一。二。');
  });
});
