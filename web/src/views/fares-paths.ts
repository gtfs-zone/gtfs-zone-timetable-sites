// A site's fares pages: one per page set when its fares page exists.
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

/** The fares pages of `slug`, none without a site or a fares page. */
export async function siteFaresPages(slug: string): Promise<FaresPageProps[]> {
  const files = await siteFiles(slug);
  if (!files?.fares) {
    return [];
  }
  const sets = pageSets(files.summary, files.catalog);
  // Whether the page exists depends on the data only, not the language.
  if (!faresPage(text('en'), files, sets[0].lang)) {
    return [];
  }
  return sets.map((set) => ({ slug, files, sets, set }));
}

/** Every site's fares pages, for a static build. */
export async function faresPages(): Promise<FaresPageProps[]> {
  const pages: FaresPageProps[] = [];
  for (const slug of await siteSlugs()) {
    pages.push(...(await siteFaresPages(slug)));
  }
  return pages;
}
