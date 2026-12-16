// Page paths from the bucket root, and the language picker between them, as
// the Python build lays them out.
import type { RootCountry, RootSite } from '../../schema/site-data';
import { countrySites } from './data';
import { FALLBACK, isUiLocale, languageName, type UiLocale, UI_LOCALES } from './i18n';

export const BASE_URL = 'https://sites.gtfs.zone';
export const ROOT_TITLE = 'sites.gtfs.zone';

/** The path pages are served under: `/`, or a preview's `/sites-pr-<n>/` (BASE_PATH at build). */
export const BASE_PATH = import.meta.env.BASE_URL.replace(/\/?$/, '/');

/** The root page's directory in `locale`. */
export function rootPath(locale: UiLocale): string {
  return locale === FALLBACK ? '' : `lang/${locale}/`;
}

/** The UI languages of a country's sites, the one most sites offer first; English with none. */
export function countryLanguages(country: RootCountry): UiLocale[] {
  const counts = new Map<UiLocale, number>();
  for (const site of countrySites(country)) {
    for (const code of site.languages ?? []) {
      if (isUiLocale(code)) {
        counts.set(code, (counts.get(code) ?? 0) + 1);
      }
    }
  }
  const ranked = [...counts.keys()].sort(
    (a, b) =>
      counts.get(b)! - counts.get(a)! ||
      Number(a !== FALLBACK) - Number(b !== FALLBACK) ||
      (a < b ? -1 : a > b ? 1 : 0),
  );
  return ranked.length ? ranked : [FALLBACK];
}

/** A country page's directory in `locale`: its default page when it has none in `locale`. */
export function countryPath(key: string, locale: UiLocale, codes: UiLocale[]): string {
  const base = `countries/${key}/`;
  return codes.slice(1).includes(locale) ? `${base}${locale}/` : base;
}

/** A site's page set in `locale`, its default set when it has none in `locale`. */
export function sitePath(site: RootSite, locale: UiLocale): string {
  const codes = site.languages ?? [];
  return `${site.slug}/` + (codes.slice(1).includes(locale) ? `${locale.toLowerCase()}/` : '');
}

export interface Alternate {
  code: string;
  name: string;
  href: string;
  url: string;
  current: boolean;
}

/** Picker and hreflang links of a page at `paths` ({language: path}); empty for one language. */
export function picker(paths: Partial<Record<UiLocale, string>>, root: string, locale: UiLocale): Alternate[] {
  const entries = Object.entries(paths) as [UiLocale, string][];
  if (entries.length < 2) {
    return [];
  }
  return entries.map(([code, path]) => ({
    code,
    name: languageName(code),
    href: `${root}${path}` || './',
    url: `${BASE_URL}/${path}`,
    current: code === locale,
  }));
}

/** `../` up from a page directory to the bucket root. */
export function upToRoot(path: string): string {
  return '../'.repeat(path.split('/').length - 1);
}

export const ROOT_PATHS = Object.fromEntries(
  UI_LOCALES.map((locale) => [locale, rootPath(locale)]),
) as Record<UiLocale, string>;
