// schema.org JSON-LD the pages carry.

/** A BreadcrumbList from (name, url) pairs, outermost first. */
export function breadcrumbs(items: [name: string, url: string][]) {
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: items.map(([name, item], i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name,
      item,
    })),
  };
}
