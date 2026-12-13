// What every page of a site shares: its page sets, title, place label,
// breadcrumbs and data source, as build.py makes them.
import type { CatalogView, FeedSummary, Translations } from '../../../schema/site-data';
import { isUiLocale, joinAnd, languageName, type Text, type UiLocale } from '../i18n';
import { type Alternate, BASE_URL } from '../paths';

// Agencies named in a site's title before "and N others".
const TITLE_AGENCIES = 3;

/** One language's pages of a site. */
export interface PageSet {
  /** The language of the feed text, as `<html lang>`. */
  lang: string;
  /** The UI catalog: `lang`'s when there is one, else English. */
  locale: UiLocale;
  /** The set's directory under the site: empty for the default language. */
  prefix: string;
}

/** A page set per language the feed offers, the default first; a pinned `locale` replaces the feed's default. */
export function pageSets(summary: FeedSummary, catalog: CatalogView): PageSet[] {
  const fallback = summary.languages.default;
  const first = catalog.site.locale || fallback;
  const codes = [first, ...summary.languages.offered.slice(1).filter((code) => code !== first)];
  return codes.map((code, i) => ({
    lang: code,
    locale: isUiLocale(code) ? code : 'en',
    prefix: i ? `${code.toLowerCase()}/` : '',
  }));
}

/** A field in `lang` where translations.txt gives it: by record id, else by value, else the feed's own. */
export function translated(
  translations: Translations | undefined,
  lang: string,
  field: string,
  id: string,
  value: string,
): string {
  const rows = translations?.[lang]?.[field];
  return rows?.[id] || rows?.[`=${value}`] || value;
}

/** Runs of whitespace collapsed, ends trimmed. */
export function tidy(value: string): string {
  return value.split(/\s+/).filter(Boolean).join(' ');
}

/** The summary's agencies with their names in `lang`. */
export function agencies(summary: FeedSummary, lang: string) {
  return summary.agencies.map((agency) => ({
    ...agency,
    name: translated(summary.translations, lang, 'agency.agency_name', agency.id, agency.name),
  }));
}

/** The configured title, else the agencies running the most routes, else the catalog's feed name, else the slug. */
export function siteTitle({ t, locale }: Text, summary: FeedSummary, catalog: CatalogView, lang: string): string {
  if (catalog.site.title) {
    return catalog.site.title;
  }
  const all = agencies(summary, lang);
  const running = all.filter((agency) => agency.routes > 0);
  let names = (running.length ? running : all).map((agency) => tidy(agency.name)).filter(Boolean);
  if (names.length > TITLE_AGENCIES) {
    const rest = names.length - TITLE_AGENCIES;
    names = [...names.slice(0, TITLE_AGENCIES), t('others', { count: rest })];
  }
  if (names.length) {
    return joinAnd(names, locale);
  }
  return tidy(catalog.feed?.name ?? '') || catalog.site.slug;
}

/** 'Quesnel, British Columbia': the configured locality and the region (else country), less what the title names. */
export function placeLabel(summary: FeedSummary, title: string, locality: string | null): string {
  const named = title.toLowerCase();
  const parts: string[] = [];
  if (locality && !named.includes(locality.toLowerCase())) {
    parts.push(locality);
  }
  const area = summary.place?.region || summary.place?.country || '';
  if (area && !named.includes(area.toLowerCase()) && area.toLowerCase() !== (locality ?? '').toLowerCase()) {
    parts.push(area);
  }
  return parts.join(', ');
}

/** 'BCTransit, Quesnel' for a site told apart by its town, else the title. */
export function withLocality(title: string, locality: string | null): string {
  return locality && !title.toLowerCase().includes(locality.toLowerCase()) ? `${title}, ${locality}` : title;
}

/** The picker and hreflang links of the page at `path` (under a page set) in each set; empty for one language. */
export function siteAlternates(slug: string, sets: PageSet[], path: string, siteRoot: string, lang: string): Alternate[] {
  if (sets.length < 2) {
    return [];
  }
  return sets.map((s) => ({
    code: s.lang,
    name: languageName(s.lang),
    href: `${siteRoot}${s.prefix}${path}` || './',
    url: `${BASE_URL}/${slug}/${s.prefix}${path}`,
    current: s.lang === lang,
  }));
}

export interface DataSource {
  publisher: string;
  publisherUrl: string;
  downloadUrl: string;
  licenses: string[];
  catalogLinks: string[];
}

/** Who published the feed, where it is downloaded, its licenses and catalog pages, for the footer. */
export function dataSource(summary: FeedSummary, catalog: CatalogView, lang: string): DataSource {
  const info = summary.feedInfo;
  const agency = agencies(summary, lang)[0];
  const publisher = info
    ? tidy(translated(summary.translations, lang, 'feed_info.feed_publisher_name', '', info.publisher))
    : '';
  const publisherUrl = info
    ? translated(summary.translations, lang, 'feed_info.feed_publisher_url', '', info.publisherUrl)
    : '';
  return {
    publisher: publisher || (agency && tidy(agency.name)) || catalog.site.slug,
    publisherUrl: publisherUrl || agency?.url || '',
    downloadUrl: catalog.site.downloadUrl,
    licenses: catalog.site.licenses,
    catalogLinks: catalog.feed?.catalogLinks ?? [],
  };
}
