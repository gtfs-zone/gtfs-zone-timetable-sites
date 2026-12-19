// The render step's server entry (render/integration.mjs): Astro's app in
// this process, rendering one page per call with no HTTP server, plus what
// the step needs from the site's code to plan a run. Bundled into
// dist/server/entry.mjs; the runner in render/ imports it.
import { createApp } from 'astro/app/entrypoint';

import type { PageEntry, RedirectsData } from '../../../schema/site-data';
import { setPublicDataBase } from '../data';
import { setDataReader } from '../server/config';
import type { DataReader } from '../server/reader';
import { INDEXNOW_KEY, ROBOTS_TXT, sitemapFiles } from '../sitemap';
import { renderConfig, renderReader } from './config';
import { trackInputs } from './inputs';
import { currentInputs, foldInputs, indexReader, type Manifest, type PageJob, pageJobs, plan, urlPath } from './plan';

export { EMPTY_MANIFEST, type Manifest, type ManifestPage, type PageJob, type Plan } from './plan';

const app = createApp({ streaming: false });
let reader: DataReader | undefined;

/** Reads data as the environment says (render/config.ts); call once per thread before rendering. */
export function setup(env: NodeJS.ProcessEnv = process.env): void {
  const config = renderConfig(env);
  reader = renderReader(config);
  setDataReader(reader);
  setPublicDataBase(config.publicDataBase);
}

function current(): DataReader {
  if (!reader) throw new Error('setup() first');
  return reader;
}

export interface RenderedPage {
  status: number;
  html?: Uint8Array;
  inputs: Record<string, string>;
}

/** Renders the page at `path` and lists what it read, each site's files folded into its data hash. */
export async function renderPage(path: string, fixed: [string, string][] = []): Promise<RenderedPage> {
  const inputs = new Map<string, string>();
  const rendered = await trackInputs(inputs, async () => {
    const response = await app.render(new Request(new URL(path, 'https://pages.invalid')));
    return { status: response.status, body: new Uint8Array(await response.arrayBuffer()) };
  });
  for (const [key, value] of fixed) inputs.set(key, value);
  const folded = await foldInputs(inputs, indexReader(current()));
  if (rendered.status === 500) {
    throw new Error(`${path}: ${new TextDecoder().decode(rendered.body).slice(0, 500)}`);
  }
  // The error page is the one page served with a status other than 200.
  const ok = rendered.status === 200 || (path === '/error/' && rendered.status === 404);
  return ok ? { status: 200, html: rendered.body, inputs: folded } : { status: rendered.status, inputs: folded };
}

export interface RunPlan {
  render: PageJob[];
  keep: Manifest['pages'];
  remove: string[];
  pages: number;
}

async function pagesJson(): Promise<PageEntry[]> {
  const pages = ((await current().read('pages.json'))?.value as { pages: PageEntry[] } | undefined)?.pages;
  if (!pages) throw new Error('no pages.json at the data origin');
  return pages;
}

/** The pages to render against `manifest` from pages.json and redirects.json now. */
export async function planRun(manifest: Manifest, build: string, today: Date, only?: Set<string>): Promise<RunPlan> {
  const data = current();
  const aliases = ((await data.read('redirects.json'))?.value as RedirectsData | undefined)?.aliases ?? {};
  let jobs = pageJobs(await pagesJson(), aliases, today);
  if (only) jobs = jobs.filter((each) => only.has(each.group) || each.group === '');
  const result = await plan(jobs, manifest, build, currentInputs(data));
  // A run over some sites only says nothing about the pages of the others.
  return { ...result, remove: only ? [] : result.remove, pages: jobs.length };
}

/**
 * The sitemaps of `today`, robots.txt and the IndexNow key file, by key.
 * A page whose path is in `absent` (pages.json lists it, but it did not
 * render) is left out of the sitemaps, with its other languages.
 */
export async function otherFiles(today: Date, absent: Set<string>): Promise<Map<string, string>> {
  const pages = (await pagesJson()).filter((page) => !page.paths.some(([, path]) => absent.has(urlPath(path))));
  const files = new Map<string, string>([...sitemapFiles(pages, today)]);
  files.set('robots.txt', ROBOTS_TXT);
  files.set(`${INDEXNOW_KEY}.txt`, INDEXNOW_KEY);
  return files;
}
