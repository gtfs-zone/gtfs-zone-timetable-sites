// Page text in one page set's language: web-common's `defineCatalog` over the
// ten sites catalogs, plus the date, list and name formats the Python build
// took from Babel, through Intl.
import { defineCatalog, type MessageKey } from 'gtfs-zone-web-common/i18n/index';

import { de } from './catalog.de';
import { en } from './catalog.en';
import { es } from './catalog.es';
import { fi } from './catalog.fi';
import { fr } from './catalog.fr';
import { it } from './catalog.it';
import { ja } from './catalog.ja';
import { nl } from './catalog.nl';
import { pl } from './catalog.pl';
import { sv } from './catalog.sv';

export const TRANSLATIONS = { de, es, fi, fr, it, ja, nl, pl, sv };
export type UiLocale = 'en' | keyof typeof TRANSLATIONS;
export type Key = MessageKey<typeof en>;
type Vars = Record<string, string | number>;

export const FALLBACK: UiLocale = 'en';
// The default first, then the others by code, as the Python build lists them.
export const UI_LOCALES: UiLocale[] = [
  FALLBACK,
  ...(Object.keys(TRANSLATIONS) as UiLocale[]).sort(),
];

export function isUiLocale(code: string): code is UiLocale {
  return (UI_LOCALES as string[]).includes(code);
}

// A placeholder followed by a period: the period goes when the value ends in one.
const END_PERIOD = /\{(\w+)\}\./g;

function dropPeriods(message: string, vars: Vars | undefined): string {
  return message.replace(END_PERIOD, (match, name: string) =>
    String(vars?.[name] ?? '').endsWith('.') ? match.slice(0, -1) : match,
  );
}

const ESCAPES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

/** A value `tHtml` inserts as markup, not text. */
export class Html {
  constructor(readonly html: string) {}
}

export interface Text {
  locale: UiLocale;
  t: (key: Key, vars?: Vars) => string;
  /** The message as HTML: its text and plain values escaped, `Html` values kept. */
  tHtml: (key: Key, vars?: Record<string, string | number | Html>) => string;
  /** A plural message in the form for `n`, its `{count}` filled from `vars` like any value. */
  tn: (key: Key, n: number, vars: Vars) => string;
}

export function text(locale: UiLocale): Text {
  // The catalog returns the template untouched when called without values.
  const raw = defineCatalog(en, TRANSLATIONS, () => locale);
  const t = (key: Key, vars?: Vars): string => {
    const template = raw(key, vars && 'count' in vars ? { count: vars.count } : undefined);
    return fill(dropPeriods(template, vars), vars, locale);
  };
  const tHtml = (key: Key, vars: Record<string, string | number | Html> = {}): string => {
    const marked: Vars = {};
    const plain: Vars = {};
    for (const [name, value] of Object.entries(vars)) {
      if (value instanceof Html) {
        marked[name] = value.html;
      } else {
        plain[name] = value;
      }
    }
    const template = escapeHtml(
      raw(key, 'count' in plain ? { count: plain.count } : undefined),
    );
    const escaped = Object.fromEntries(
      Object.entries(plain).map(([k, v]) => [k, typeof v === 'string' ? escapeHtml(v) : v]),
    );
    return fill(dropPeriods(template, { ...plain, ...marked }), { ...escaped, ...marked }, locale);
  };
  const strings = (locale === FALLBACK ? en : TRANSLATIONS[locale as keyof typeof TRANSLATIONS]) as Record<string, string | undefined>;
  const tn = (key: Key, n: number, vars: Vars): string => {
    const name = `${key}_${new Intl.PluralRules(locale).select(n)}`;
    const english = en as Record<string, string | undefined>;
    const template = strings[name] ?? english[name] ?? strings[`${key}_other`] ?? english[`${key}_other`] ?? key;
    return fill(dropPeriods(template, vars), vars, locale);
  };
  return { locale, t, tHtml, tn };
}

function fill(template: string, vars: Vars | undefined, locale: string): string {
  if (!vars) {
    return template;
  }
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = vars[name];
    if (value === undefined) {
      return match;
    }
    return typeof value === 'number' ? new Intl.NumberFormat(locale).format(value) : value;
  });
}

/** A date-only ISO value as 'Jan 2, 2026' ('2 janv. 2026'). */
export function longDate(iso: string, locale: UiLocale): string {
  return new Intl.DateTimeFormat(locale, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${iso}T00:00:00Z`));
}

/** 'A', 'A and B', 'A, B, and C'. */
export function joinAnd(items: string[], locale: UiLocale): string {
  return new Intl.ListFormat(locale, { type: 'conjunction' }).format(items);
}

// Languages that write sentences one after another with no space.
const UNSPACED = new Set(['ja', 'zh']);

/** Sentences as one paragraph: a space between them, none in Japanese or Chinese. */
export function joinSentences(sentences: string[], locale: string): string {
  return sentences.join(UNSPACED.has(locale.split('-')[0].toLowerCase()) ? '' : ' ');
}

/** 'Jan 2, 2026 to Dec 31, 2029', 'from ...', 'to ...' or empty. */
export function dateRange(
  { t, locale }: Text,
  start: string | undefined,
  end: string | undefined,
): string {
  if (start && end) {
    return t('range.both', { start: longDate(start, locale), end: longDate(end, locale) });
  }
  if (start) {
    return t('range.from', { start: longDate(start, locale) });
  }
  return end ? t('range.to', { end: longDate(end, locale) }) : '';
}

/** A language named in itself ('Français', '日本語'), else in English, capitalized. */
export function languageName(code: string): string {
  let name: string | undefined;
  try {
    name = new Intl.DisplayNames([code], { type: 'language' }).of(code);
  } catch {
    name = undefined;
  }
  if (!name || name === code) {
    name = new Intl.DisplayNames(['en'], { type: 'language' }).of(code) ?? code;
  }
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/** A country code named in `locale`, else `fallback`, else the code. */
export function countryName(code: string, locale: UiLocale, fallback?: string): string {
  const upper = code.toUpperCase();
  try {
    const name = new Intl.DisplayNames([locale], { type: 'region', fallback: 'none' }).of(upper);
    if (name) {
      return name;
    }
  } catch {
    // An unknown code: the catalog's name or the code.
  }
  return fallback ?? upper;
}

type Catalog = Record<string, string>;

/** A message's template in `locale`, else English. */
function template(locale: UiLocale, key: string): string | undefined {
  const own = locale === 'en' ? undefined : (TRANSLATIONS[locale] as Catalog)[key];
  return own ?? (en as Catalog)[key];
}

/**
 * The islands' strings in `locale` (islands/text.ts): plain keys as their
 * template, plural keys as a template per CLDR category the locale uses.
 */
export function islandText(
  locale: UiLocale,
  keys: readonly string[],
  plurals: readonly string[] = [],
): Record<string, string | Record<string, string>> {
  const categories = new Intl.PluralRules(locale).resolvedOptions().pluralCategories;
  const out: Record<string, string | Record<string, string>> = {};
  for (const key of keys) {
    out[key] = template(locale, key) ?? key;
  }
  for (const key of plurals) {
    out[key] = Object.fromEntries(
      categories.map((c) => [c, template(locale, `${key}_${c}`) ?? template(locale, `${key}_other`) ?? key]),
    );
  }
  return out;
}
