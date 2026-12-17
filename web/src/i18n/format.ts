// Text helpers free of the catalogs, so an island bundle can import them
// without every language's strings.

/** The UI catalogs' languages. */
export type UiLocale = 'en' | 'de' | 'es' | 'fi' | 'fr' | 'it' | 'ja' | 'nl' | 'pl' | 'sv';

// A placeholder followed by a period: the period goes when the value ends in one.
const END_PERIOD = /\{(\w+)\}\./g;

/** The template with the period after each placeholder dropped where its value ends in one. */
export function dropPeriods(message: string, vars: Record<string, unknown> | undefined): string {
  return message.replace(END_PERIOD, (match, name: string) =>
    String(vars?.[name] ?? '').endsWith('.') ? match.slice(0, -1) : match,
  );
}

// Making an Intl formatter costs far more than formatting with one, and a
// large feed's page formats thousands of values.
const formatters = new Map<string, unknown>();

function cached<T>(kind: string, locale: string, options: object, make: () => T): T {
  const key = `${kind} ${locale} ${JSON.stringify(options)}`;
  let formatter = formatters.get(key) as T | undefined;
  if (formatter === undefined) formatters.set(key, (formatter = make()));
  return formatter;
}

export function dateFormat(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  return cached('date', locale, options, () => new Intl.DateTimeFormat(locale, options));
}

export function numberFormat(locale: string, options: Intl.NumberFormatOptions = {}): Intl.NumberFormat {
  return cached('number', locale, options, () => new Intl.NumberFormat(locale, options));
}

export function pluralRules(locale: string): Intl.PluralRules {
  return cached('plural', locale, {}, () => new Intl.PluralRules(locale));
}

/** 'A', 'A and B', 'A, B, and C'. */
export function joinAnd(items: string[], locale: string): string {
  return cached('list', locale, {}, () => new Intl.ListFormat(locale, { type: 'conjunction' })).format(items);
}

/** A date-only ISO value as 'Jan 2, 2026' ('2 janv. 2026'). */
export function longDate(iso: string, locale: string): string {
  return dateFormat(locale, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(`${iso}T00:00:00Z`));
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
