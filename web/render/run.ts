// The render step's runner: plans a run against the last manifest, renders
// the pages whose inputs changed in render processes, and leaves under --out
// what the caller uploads: the changed objects, the new manifest and a
// report. It writes to no bucket itself.
//
//   node render/run.ts --out DIR [--manifest FILE] [--dist DIR] [--only slug,...]
//
// Data comes from DATA_ORIGIN (with DATA_HOST) or DATA_DIR, as in
// src/render/config.ts. PAGES_WORKERS processes (default 4), each capped at
// PAGES_WORKER_HEAP_MB (default 1024) of heap and PAGES_PAGE_TIMEOUT seconds
// (default 300) per page.
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import { dirname, join, relative, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { type Job, type Outcome, runPool } from './pool.ts';

interface ManifestPage {
  build: string;
  status: number;
  inputs: Record<string, string>;
  html?: string;
}

interface Manifest {
  schema: 1;
  pages: Record<string, ManifestPage>;
  files: Record<string, string>;
}

interface PageJob {
  path: string;
  key: string;
  group: string;
  fixed: [string, string][];
}

interface Entry {
  EMPTY_MANIFEST: Manifest;
  setup(): void;
  planRun(
    manifest: Manifest,
    build: string,
    today: Date,
    only?: Set<string>,
  ): Promise<{ render: PageJob[]; keep: Manifest['pages']; remove: string[]; pages: number }>;
  absentPaths(pages: Manifest['pages'], tried: Iterable<string>): Set<string>;
  otherFiles(today: Date, absent: Set<string>): Promise<Map<string, string>>;
}

function number(value: string | undefined, fallback: number): number {
  const parsed = Number(value);
  return value && Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

const sha256 = (body: string | Uint8Array) => createHash('sha256').update(body).digest('hex');

/** Every file under `dir` but the hashed assets, by path from `dir`. */
async function publicFiles(dir: string): Promise<Map<string, Uint8Array>> {
  const files = new Map<string, Uint8Array>();
  const walk = async (at: string) => {
    for (const entry of await readdir(at, { withFileTypes: true })) {
      const path = join(at, entry.name);
      const key = relative(dir, path).split('\\').join('/');
      if (key === '_app') continue;
      if (entry.isDirectory()) await walk(path);
      else files.set(key, await readFile(path));
    }
  };
  if (existsSync(dir)) await walk(dir);
  return files;
}

async function write(file: string, body: string | Uint8Array): Promise<void> {
  await mkdir(dirname(file), { recursive: true });
  await writeFile(file, body);
}

export interface Report {
  build: string;
  pages: number;
  rendered: number;
  kept: number;
  /** Object keys under objects/ to upload: pages, then the other files. */
  upload: string[];
  /** Object keys to delete. */
  remove: string[];
  notFound: string[];
  skipped: { path: string; reason: string; ms: number }[];
  failed: { path: string; error: string }[];
  changed: boolean;
  ms: number;
  slowest: { path: string; ms: number; heapMb: number; bytes: number }[];
}

async function main(): Promise<void> {
  const { values } = parseArgs({
    options: {
      out: { type: 'string' },
      manifest: { type: 'string' },
      dist: { type: 'string', default: fileURLToPath(new URL('../dist', import.meta.url)) },
      only: { type: 'string' },
      today: { type: 'string' },
    },
  });
  if (!values.out) throw new Error('--out DIR');
  const started = Date.now();
  const out = resolve(values.out);
  const objects = join(out, 'objects');
  const dist = resolve(values.dist!);
  const info = JSON.parse(readFileSync(join(dist, 'build.json'), 'utf8')) as { version: string; release: string };
  // Pages name the data's public base, so a page rendered for another one is not current.
  const build = sha256(`${info.version}\0${process.env.DATA_PUBLIC_BASE || '/'}`).slice(0, 16);
  const entryUrl = pathToFileURL(join(dist, 'server', 'entry.mjs')).href;
  const entry = (await import(entryUrl)) as Entry;
  entry.setup();

  const old: Manifest =
    values.manifest && existsSync(values.manifest)
      ? (JSON.parse(await readFile(values.manifest, 'utf8')) as Manifest)
      : entry.EMPTY_MANIFEST;
  const today = values.today ? new Date(`${values.today}T00:00:00Z`) : new Date();
  const only = values.only ? new Set(values.only.split(',').filter(Boolean)) : undefined;
  const planned = await entry.planRun(old, build, today, only);
  console.log(`[render] ${planned.pages} pages: ${planned.render.length} to render, ${Object.keys(planned.keep).length} current`);

  const pages: Manifest['pages'] = { ...planned.keep };
  const upload: string[] = [];
  const remove = new Set(planned.remove);
  const notFound: string[] = [];
  const skipped: Report['skipped'] = [];
  const failed: Report['failed'] = [];
  const timings: Report['slowest'] = [];
  const byPath = new Map(planned.render.map((each) => [each.path, each]));

  // A page that could not render keeps its stored copy and renders again next run.
  const retry = (path: string) => {
    const previous = old.pages[path];
    if (previous) pages[path] = { ...previous, build: '' };
  };
  const onOutcome = (outcome: Outcome) => {
    const job = byPath.get(outcome.path)!;
    if (outcome.type === 'done') {
      pages[outcome.path] = {
        build,
        status: outcome.status,
        inputs: outcome.inputs,
        ...(outcome.html ? { html: outcome.html } : {}),
      };
      if (outcome.written) upload.push(job.key);
      if (outcome.status !== 200) {
        notFound.push(outcome.path);
        if (old.pages[outcome.path]?.status === 200) remove.add(job.key);
      }
      timings.push({ path: outcome.path, ms: outcome.ms, heapMb: outcome.heapMb, bytes: outcome.bytes });
    } else if (outcome.type === 'skipped') {
      skipped.push({ path: outcome.path, reason: outcome.reason, ms: outcome.ms });
      console.warn(`[render] ${outcome.path}: skipped (${outcome.reason}, ${outcome.ms} ms)`);
      retry(outcome.path);
    } else {
      failed.push({ path: outcome.path, error: outcome.error });
      console.warn(`[render] ${outcome.path}: failed: ${outcome.error.split('\n')[0]}`);
      retry(outcome.path);
    }
  };

  const groups = new Map<string, Job[]>();
  for (const each of planned.render) {
    const job: Job = { path: each.path, key: each.key, fixed: each.fixed, stored: old.pages[each.path]?.html };
    groups.set(each.group, [...(groups.get(each.group) ?? []), job]);
  }
  await runPool([...groups.values()], {
    worker: new URL('./worker.ts', import.meta.url),
    workerData: { entry: entryUrl, out: objects },
    processes: number(process.env.PAGES_WORKERS, 4),
    heapMb: number(process.env.PAGES_WORKER_HEAP_MB, 1024),
    timeoutMs: number(process.env.PAGES_PAGE_TIMEOUT, 300) * 1000,
    onOutcome,
  });

  const absent = entry.absentPaths(pages, byPath.keys());
  const files: Manifest['files'] = {};
  const others = new Map<string, string | Uint8Array>([...(await entry.otherFiles(today, absent))]);
  for (const [key, body] of await publicFiles(join(dist, 'client'))) others.set(key, body);
  for (const [key, body] of others) {
    files[key] = sha256(body);
    if (old.files[key] !== files[key]) {
      await write(join(objects, key), body);
      upload.push(key);
    }
  }
  for (const key of Object.keys(old.files)) {
    if (!(key in files)) remove.add(key);
  }

  const manifest: Manifest = {
    schema: 1,
    pages: Object.fromEntries(Object.entries(pages).sort(([a], [b]) => (a < b ? -1 : 1))),
    files: Object.fromEntries(Object.entries(files).sort(([a], [b]) => (a < b ? -1 : 1))),
  };
  const body = `${JSON.stringify(manifest)}\n`;
  const previous = values.manifest && existsSync(values.manifest) ? await readFile(values.manifest, 'utf8') : '';
  await write(join(out, 'manifest.json'), body);
  timings.sort((a, b) => b.ms - a.ms);
  const report: Report = {
    build,
    pages: planned.pages,
    rendered: planned.render.length,
    kept: Object.keys(planned.keep).length,
    upload,
    remove: [...remove].sort(),
    notFound,
    skipped,
    failed,
    changed: body !== previous,
    ms: Date.now() - started,
    slowest: timings.slice(0, 20),
  };
  await write(join(out, 'report.json'), `${JSON.stringify(report, null, 1)}\n`);
  console.log(
    `[render] rendered ${report.rendered} (${upload.length} objects changed, ${notFound.length} not found, ` +
      `${skipped.length} skipped, ${failed.length} failed), ${report.remove.length} to remove, ${(report.ms / 1000).toFixed(1)} s`,
  );
}

await main();
