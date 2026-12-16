// schema.org JSON-LD the pages carry.
import { BASE_URL } from './paths';

/** A step of a page's trail: its name and its path from the bucket root. */
export interface Crumb {
  name: string;
  path: string;
}

/** A BreadcrumbList from a page's trail, outermost first. */
export function breadcrumbs(trail: Crumb[]) {
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: trail.map(({ name, path }, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name,
      item: `${BASE_URL}/${path}`,
    })),
  };
}

/** A page's one JSON-LD script text: the trail's BreadcrumbList, then `extra`; empty with neither. */
export function jsonldScript(trail: Crumb[], extra?: unknown): string {
  const items = [
    ...(trail.length ? [breadcrumbs(trail)] : []),
    ...(extra === undefined ? [] : Array.isArray(extra) ? extra : [extra]),
  ];
  if (!items.length) {
    return '';
  }
  return JSON.stringify(items.length === 1 ? items[0] : items).replace(/</g, '\\u003c');
}
