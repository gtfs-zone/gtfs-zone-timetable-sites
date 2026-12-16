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

/** 'A', 'A and B', 'A, B, and C'. */
export function joinAnd(items: string[], locale: string): string {
  return new Intl.ListFormat(locale, { type: 'conjunction' }).format(items);
}

/** A date-only ISO value as 'Jan 2, 2026' ('2 janv. 2026'). */
export function longDate(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${iso}T00:00:00Z`));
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
