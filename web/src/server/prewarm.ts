// Renders off the request path, one at a time: a stale page's new render
// (first) and the walk over every listed page that fills the cache after a
// start or a pages.json change. Node renders on its one thread, so the queue
// yields between renders to let live requests through.
import type { PageEntry } from '../../../schema/site-data';
import type { PageState } from './page-cache';

/** Renders and keeps one page; resolves once it is cached (or found not cacheable). */
export type RenderPage = (key: string) => Promise<void>;

const nextTick = () => new Promise<void>((resolve) => setImmediate(resolve));

interface Job {
  key: string;
  done: Promise<void>;
  resolve: () => void;
}

export class RenderQueue {
  private urgent: Job[] = [];
  private later: Job[] = [];
  private jobs = new Map<string, Job>();
  private running = false;

  constructor(
    private renderPage: RenderPage,
    private pause: () => Promise<void> = nextTick,
  ) {}

  /** Queues a render of `key` unless one is queued or running; `urgent` goes before the rest. */
  render(key: string, urgent = false): Promise<void> {
    let job = this.jobs.get(key);
    if (!job) {
      let resolve!: () => void;
      const done = new Promise<void>((r) => (resolve = r));
      job = { key, done, resolve };
      this.jobs.set(key, job);
      (urgent ? this.urgent : this.later).push(job);
      void this.run();
    }
    return job.done;
  }

  get pending(): number {
    return this.jobs.size;
  }

  private async run(): Promise<void> {
    if (this.running) return;
    this.running = true;
    try {
      for (;;) {
        await this.pause();
        // Taken after the pause, so an urgent render asked for meanwhile goes next.
        const job = this.next();
        if (!job) break;
        try {
          await this.renderPage(job.key);
        } catch (error) {
          console.warn(`[pages] ${job.key}: render failed: ${error}`);
        }
        this.jobs.delete(job.key);
        job.resolve();
      }
    } finally {
      this.running = false;
    }
  }

  private next(): Job | undefined {
    return this.urgent.shift() ?? this.later.shift();
  }
}

/** Each page's path in every language as a cache key (a URL pathname), the root first. */
export function pageKeys(pages: PageEntry[]): string[] {
  const keys = new Set<string>(['/']);
  for (const page of pages) {
    for (const [, path] of page.paths) keys.add(new URL(`/${path}`, 'http://pages.invalid').pathname);
  }
  return [...keys];
}

export interface PrewarmResult {
  pages: number;
  rendered: number;
  ms: number;
}

/**
 * Renders every page in `keys` that is not cached and current: the missing
 * ones first (a request for one waits for its render), then the stale ones (a
 * request for one gets the old page meanwhile), each in `keys` order. A page
 * is checked again just before its render, in case a request rendered it.
 */
export async function prewarm(
  keys: string[],
  state: (key: string) => Promise<PageState>,
  queue: RenderQueue,
  now: () => number = Date.now,
): Promise<PrewarmResult> {
  const start = now();
  const missing: string[] = [];
  const stale: string[] = [];
  for (const key of keys) {
    const found = await state(key);
    if (found === 'missing') missing.push(key);
    else if (found === 'stale') stale.push(key);
  }
  let rendered = 0;
  for (const key of [...missing, ...stale]) {
    if ((await state(key)) === 'fresh') continue;
    await queue.render(key);
    rendered++;
  }
  return { pages: keys.length, rendered, ms: now() - start };
}

export interface PrewarmLoopOptions {
  /** pages.json's ETag and pages, undefined when there is none. */
  pages: () => Promise<{ etag: string; pages: PageEntry[] } | undefined>;
  state: (key: string) => Promise<PageState>;
  queue: RenderQueue;
  /** Waits before looking at pages.json again. */
  wait: () => Promise<void>;
  /** Stops the loop when it returns true; for tests. */
  stop?: () => boolean;
}

/** Prewarms once, then again each time pages.json's ETag changes. */
export async function prewarmLoop(options: PrewarmLoopOptions): Promise<void> {
  let done: string | undefined;
  while (!options.stop?.()) {
    let listed;
    try {
      listed = await options.pages();
    } catch (error) {
      console.warn(`[pages] prewarm: pages.json: ${error}`);
    }
    if (listed && listed.etag !== done) {
      const result = await prewarm(pageKeys(listed.pages), options.state, options.queue);
      console.log(
        `[pages] prewarm: rendered ${result.rendered} of ${result.pages} pages in ${(result.ms / 1000).toFixed(1)} s`,
      );
      done = listed.etag;
    }
    await options.wait();
  }
}
