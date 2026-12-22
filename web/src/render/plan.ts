// Which pages the render step renders, writes and removes: every page in
// pages.json, the sources pages, the error page and old slugs' redirect
// pages, each rendered again only when the build or something it read last
// time has changed since (the manifest kept beside the pages).
import type { DataIndex, PageEntry, RedirectsData, RootData } from '../../../schema/site-data';
import { FALLBACK, UI_LOCALES } from '../i18n';
import type { DataReader } from '../server/reader';
import { downTooLong } from '../views/feed';
import { type Inputs, partHash, partKey } from './inputs';

/** A page to render: its URL path, its object key, the site it belongs to ("" for site-wide pages). */
export interface PageJob {
  path: string;
  key: string;
  group: string;
  /** Inputs the plan fixes rather than the render reads, such as the day's noindex for a stub. */
  fixed: [string, string][];
}

export interface ManifestPage {
  /** The build key the page was rendered with; "" makes the next run render it again. */
  build: string;
  status: number;
  inputs: Record<string, string>;
  /** sha256 of the HTML written for a 200. */
  html?: string;
}

export interface Manifest {
  schema: 1;
  pages: Record<string, ManifestPage>;
  /** Files other than pages (sitemaps, robots.txt, the public directory) by key: sha256 of their bytes. */
  files: Record<string, string>;
}

export const EMPTY_MANIFEST: Manifest = { schema: 1, pages: {}, files: {} };

/** The object a page's HTML is stored at: `<path>index.html`, the error page at error.html. */
export function objectKey(path: string): string {
  if (path === '/error/') return 'error.html';
  return `${path.slice(1)}index.html`;
}

const SITE_WIDE = /^\/(?:lang\/[^/]+\/|countries\/|sources\/|error\/)?/;

function groupOf(path: string): string {
  const match = SITE_WIDE.exec(path)!;
  if (match[0].length > 1 || path === '/') return '';
  return decodeURIComponent(path.split('/')[1]);
}

function job(path: string, fixed: [string, string][] = []): PageJob {
  return { path, key: objectKey(path), group: groupOf(path), fixed };
}

/** A page path from the bucket root as a URL path. */
export function urlPath(path: string): string {
  return new URL(`/${path}`, 'http://pages.invalid').pathname;
}

export const DOWN_INPUT = 'date#down-too-long';

/**
 * Every page to keep: pages.json's in every language, the sources pages, the
 * error page, and each old slug's redirect page whose target is one of them.
 * A stub's page carries whether its feed is down too long on `today`, the
 * one thing a page shows that depends on the date.
 */
export function pageJobs(pages: PageEntry[], aliases: RedirectsData['aliases'], today: Date): PageJob[] {
  const jobs = new Map<string, PageJob>();
  const add = (each: PageJob) => {
    if (!jobs.has(each.path)) jobs.set(each.path, each);
  };
  add(job('/'));
  for (const page of pages) {
    const fixed: [string, string][] = page.downSince
      ? [[DOWN_INPUT, String(downTooLong(page.downSince, today))]]
      : [];
    for (const [, path] of page.paths) add(job(urlPath(path), fixed));
  }
  add(job('/sources/'));
  for (const locale of UI_LOCALES) {
    if (locale !== FALLBACK) add(job(`/lang/${locale}/sources/`));
  }
  add(job('/error/'));
  for (const [old, { to, paths }] of Object.entries(aliases)) {
    for (const path of paths) {
      if (jobs.has(urlPath(`${to}/${path}`))) add(job(urlPath(`${old}/${path}`)));
    }
  }
  return [...jobs.values()];
}

/** A site's data stands for all its files: the input key holding its index.json's hash. */
export function siteKey(slug: string): string {
  return partKey(`${slug}/index.json`, 'hash');
}

const SITE_PATH = /^([^/#]+)\/([^#]+)$/;

/**
 * The inputs a render recorded, with each site's files folded into its data
 * hash, as long as every file read is the one the site's index.json lists
 * (else "", so the page renders again next time). A path under no index is
 * kept as read.
 */
export async function foldInputs(
  inputs: Inputs,
  index: (slug: string) => Promise<DataIndex | undefined>,
): Promise<Record<string, string>> {
  const folded: Record<string, string> = {};
  const sites = new Map<string, [string, string][]>();
  for (const [key, hash] of inputs) {
    const site = SITE_PATH.exec(key);
    if (site && site[1] !== 'countries' && site[1] !== '_content') {
      sites.set(site[1], [...(sites.get(site[1]) ?? []), [site[2], hash]]);
    } else {
      folded[key] = hash;
    }
  }
  for (const [slug, files] of sites) {
    const found = await index(slug);
    if (!found) {
      for (const [file, hash] of files) folded[`${slug}/${file}`] = hash;
      continue;
    }
    const same = files.every(([file, hash]) => (found.files[file] ?? '') === hash);
    folded[siteKey(slug)] = same ? found.hash : '';
  }
  return Object.fromEntries(Object.entries(folded).sort(([a], [b]) => (a < b ? -1 : 1)));
}

/** A site's index.json through `reader`, undefined when there is none. */
export function indexReader(reader: DataReader): (slug: string) => Promise<DataIndex | undefined> {
  return async (slug) => (await reader.read(`${slug}/index.json`))?.value as DataIndex | undefined;
}

function part(path: string, name: string, value: unknown): string {
  if (path === 'root.json' && name.startsWith('country/')) {
    const key = name.slice('country/'.length);
    return partHash((value as RootData).countries.find((c) => c.key === key));
  }
  if (path === 'redirects.json' && name.startsWith('alias/')) {
    const old = name.slice('alias/'.length);
    const aliases = (value as RedirectsData).aliases;
    return partHash(Object.hasOwn(aliases, old) ? aliases[old] : undefined);
  }
  if (path.endsWith('/index.json') && name === 'hash') {
    return (value as DataIndex).hash;
  }
  // An input this code cannot recompute is never current.
  return '\0';
}

/**
 * The current hash of an input key, from `reader`; memoized, so each document
 * is read once. A site's index.json is not kept once its hash is known: a run
 * reads thousands.
 */
export function currentInputs(reader: DataReader): (key: string) => Promise<string> {
  const memo = new Map<string, Promise<string>>();
  const docs = new Map<string, Promise<{ value: unknown; hash: string } | undefined>>();
  const doc = (path: string) => {
    const read = () => reader.read(path).then((d) => d && { value: d.value, hash: d.hash });
    if (path.endsWith('/index.json')) return read();
    let found = docs.get(path);
    if (!found) {
      found = read();
      docs.set(path, found);
    }
    return found;
  };
  return (key) => {
    let found = memo.get(key);
    if (!found) {
      found = (async () => {
        const hashAt = key.indexOf('#');
        if (hashAt < 0) return (await doc(key))?.hash ?? '';
        const path = key.slice(0, hashAt);
        const current = await doc(path);
        return current ? part(path, key.slice(hashAt + 1), current.value) : part(path, key.slice(hashAt + 1), undefined);
      })().catch(() => '\0');
      memo.set(key, found);
    }
    return found;
  };
}

export interface Plan {
  render: PageJob[];
  /** Pages whose stored copy stands, with their manifest entries. */
  keep: Record<string, ManifestPage>;
  /** Object keys of pages no longer listed. */
  remove: string[];
}

/** Whether `old` still holds: the same build, the same fixed inputs, and every input read last time unchanged. */
async function current(
  old: ManifestPage | undefined,
  each: PageJob,
  build: string,
  hashOf: (key: string) => Promise<string>,
): Promise<boolean> {
  if (!old || old.build !== build) return false;
  for (const [key, value] of each.fixed) {
    if (old.inputs[key] !== value) return false;
  }
  const fixed = new Set(each.fixed.map(([key]) => key));
  for (const [key, value] of Object.entries(old.inputs)) {
    if (!fixed.has(key) && (await hashOf(key)) !== value) return false;
  }
  return true;
}

/** Splits `jobs` into pages to render and pages to keep, and lists the stored pages to remove. */
export async function plan(
  jobs: PageJob[],
  manifest: Manifest,
  build: string,
  hashOf: (key: string) => Promise<string>,
  concurrency = 8,
): Promise<Plan> {
  const render: PageJob[] = [];
  const keep: Record<string, ManifestPage> = {};
  const results: boolean[] = new Array(jobs.length);
  let next = 0;
  await Promise.all(
    Array.from({ length: Math.min(concurrency, jobs.length) }, async () => {
      while (next < jobs.length) {
        const i = next++;
        results[i] = await current(manifest.pages[jobs[i].path], jobs[i], build, hashOf);
      }
    }),
  );
  jobs.forEach((each, i) => {
    if (results[i]) keep[each.path] = manifest.pages[each.path];
    else render.push(each);
  });
  const listed = new Set(jobs.map((each) => each.path));
  const remove = Object.entries(manifest.pages)
    .filter(([path, page]) => !listed.has(path) && page.status === 200)
    .map(([path]) => objectKey(path))
    .sort();
  return { render, keep, remove };
}
