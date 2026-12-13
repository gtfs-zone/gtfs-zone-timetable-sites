// The fares pages to build: one per page set of each site whose fares page exists.
import { type SiteFiles, siteFiles, siteSlugs } from '../data';
import { text } from '../i18n';
import { faresPage } from './fares';
import { type PageSet, pageSets } from './site';

export interface FaresPageProps {
  slug: string;
  files: SiteFiles;
  sets: PageSet[];
  set: PageSet;
}

export function faresPages(): FaresPageProps[] {
  return siteSlugs().flatMap((slug) => {
    const files = siteFiles(slug);
    if (!files?.fares) {
      return [];
    }
    const sets = pageSets(files.summary, files.catalog);
    // Whether the page exists depends on the data only, not the language.
    if (!faresPage(text('en'), files, sets[0].lang)) {
      return [];
    }
    return sets.map((set) => ({ slug, files, sets, set }));
  });
}
