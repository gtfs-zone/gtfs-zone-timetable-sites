// Old slugs' pages (redirects.json) as permanent redirects to the same page
// under the current slug.
import type { RedirectsData } from '../../../schema/site-data';

export interface AliasOptions {
  aliases: () => Promise<RedirectsData['aliases']>;
  /** Whether the page at `path` under `slug` renders ("", `<lang>/`, `fares/`, `<lang>/fares/`). */
  renders: (slug: string, path: string) => Promise<boolean>;
}

/** A 301 for an old slug's page whose target renders; undefined for any other path. */
export async function aliasRedirect(url: URL, options: AliasOptions): Promise<Response | undefined> {
  let parts: string[];
  try {
    parts = url.pathname.split('/').slice(1).map(decodeURIComponent);
  } catch {
    return undefined;
  }
  const [old, ...rest] = parts;
  if (!old) return undefined;
  const aliases = await options.aliases();
  if (!Object.hasOwn(aliases, old)) return undefined;
  const alias = aliases[old];
  const tail = rest.filter(Boolean);
  const path = tail.length ? `${tail.join('/')}/` : '';
  if (!alias.paths.includes(path) || !(await options.renders(alias.to, path))) {
    return undefined;
  }
  const location = encodeURI(`/${alias.to}/${path}`) + url.search;
  return new Response(null, { status: 301, headers: { Location: location } });
}
