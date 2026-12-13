// A site's fares page content in one page set, from fares.json.
import type { SiteFiles } from '../data';
import { FaresError, type SiteFares, siteFares } from '../fares/site';
import { type FareSection, fareSections, transferText } from '../fares/text';
import type { Text } from '../i18n';
import { agencies } from './site';

export interface FaresContent {
  sections: FareSection[];
  /** Transfer rules as text, sorted. */
  transfers: string[];
  /** Why the feed's fares could not be read, else empty. */
  error: string;
  /** A site left out of search, or a page with only the error. */
  noindex: boolean;
}

/** The fares page of a site in `lang`; undefined when the site has none (no fares, or none for its routes). */
export function faresPage(text: Text, { summary, catalog, fares }: SiteFiles, lang: string): FaresContent | undefined {
  if (!fares || !summary) {
    return undefined;
  }
  let all: SiteFares | null = null;
  let error = fares.error ?? '';
  if (!error) {
    try {
      const names = new Map(agencies(summary, lang).map((agency) => [agency.id, agency.name]));
      all = siteFares(fares, summary, names);
    } catch (e) {
      if (!(e instanceof FaresError)) {
        throw e;
      }
      error = e.message;
    }
  }
  if (!all && !error) {
    return undefined;
  }
  return {
    sections: all ? fareSections(text, all, fares.v2?.timeframes, catalog.site.timeFormat) : [],
    transfers: all ? all.transfers.map((rule) => transferText(text, rule)).sort() : [],
    error,
    noindex: !catalog.site.index || !all,
  };
}
