// An old slug's page sending the browser to the same page under the current
// slug (redirects.json), for a host that serves files and no 301s.
import { redirectAlias } from '../data';
import { BASE_URL } from '../paths';

function escape(text: string): string {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** The redirect page's HTML. */
export function redirectHtml(url: string): string {
  const href = escape(url);
  return (
    '<!doctype html>\n<html>\n<head>\n<meta charset="utf-8">\n' +
    `<title>${href}</title>\n<link rel="canonical" href="${href}">\n<meta name="robots" content="noindex">\n` +
    `<meta http-equiv="refresh" content="0; url=${href}">\n</head>\n<body><a href="${href}">${href}</a></body>\n</html>\n`
  );
}

/** The current URL of the page at `pathname` under an old slug, undefined when it is not one. */
export async function aliasTarget(pathname: string): Promise<string | undefined> {
  let parts: string[];
  try {
    parts = pathname.split('/').filter(Boolean).map(decodeURIComponent);
  } catch {
    return undefined;
  }
  const [old, ...rest] = parts;
  if (!old) return undefined;
  const alias = await redirectAlias(old);
  const path = rest.length ? `${rest.join('/')}/` : '';
  return alias?.paths.includes(path) ? `${BASE_URL}/${alias.to}/${path}` : undefined;
}

/** The redirect page for an old slug's page at `pathname`, else a bodiless 404 (Astro's 404 page). */
export async function aliasOrNotFound(pathname: string): Promise<Response> {
  const url = await aliasTarget(pathname);
  if (!url) return new Response(null, { status: 404 });
  return new Response(redirectHtml(url), { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}
