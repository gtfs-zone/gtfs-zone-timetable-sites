// A render process: renders each page of a group in turn with the built
// entry and writes the HTML of a page whose bytes changed under `out`.
import { createHash } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { getHeapStatistics } from 'node:v8';

import type { Done, Job } from './pool.ts';

interface Entry {
  setup(): void;
  renderPage(path: string, fixed: [string, string][]): Promise<{ status: number; html?: Uint8Array; inputs: Record<string, string> }>;
}

// web-common's routeSequence warns once per route whose trip patterns disagree
// about stop order: thousands of lines on a large feed, as in the build
// (astro.config.mjs). ROUTE_SEQUENCE_WARNINGS=1 prints them.
if (!process.env.ROUTE_SEQUENCE_WARNINGS) {
  const warn = console.warn;
  console.warn = (...args: unknown[]) => {
    if (typeof args[0] === 'string' && args[0].startsWith('[RouteSequence]')) return;
    warn(...args);
  };
}

const { entry, out } = JSON.parse(process.argv[2]) as { entry: string; out: string };
const app = (await import(entry)) as Entry;
app.setup();

process.on('disconnect', () => process.exit());
process.on('message', async (group: Job[]) => {
  for (const job of group) {
    process.send!({ type: 'start', path: job.path });
    const started = performance.now();
    try {
      const page = await app.renderPage(job.path, job.fixed);
      let html: string | undefined;
      let written = false;
      if (page.html) {
        html = createHash('sha256').update(page.html).digest('hex');
        if (html !== job.stored) {
          const file = join(out, job.key);
          await mkdir(dirname(file), { recursive: true });
          await writeFile(file, page.html);
          written = true;
        }
      }
      const done: Done = {
        type: 'done',
        path: job.path,
        status: page.status,
        inputs: page.inputs,
        ...(html ? { html } : {}),
        written,
        bytes: page.html?.byteLength ?? 0,
        ms: Math.round(performance.now() - started),
        heapMb: Math.round(getHeapStatistics().total_heap_size / 2 ** 20),
      };
      process.send!(done);
    } catch (error) {
      process.send!({ type: 'failed', path: job.path, error: String((error as Error)?.stack ?? error) });
    }
  }
  process.send!({ type: 'group' });
});
