// Worker threads rendering groups of pages, each thread with a heap cap. A
// page that runs a thread out of memory or past the time cap is skipped and
// reported; the thread is replaced and the rest of its group goes on.
import { Worker } from 'node:worker_threads';

export interface Job {
  path: string;
  key: string;
  fixed: [string, string][];
  /** sha256 of the HTML stored for the page now, to write only a changed page. */
  stored?: string;
}

export interface Done {
  type: 'done';
  path: string;
  status: number;
  inputs: Record<string, string>;
  html?: string;
  written: boolean;
  bytes: number;
  ms: number;
  /** The thread's committed heap after the render, in MB. */
  heapMb: number;
}

export interface Failed {
  type: 'failed';
  path: string;
  error: string;
}

export interface Skipped {
  type: 'skipped';
  path: string;
  reason: 'memory' | 'time' | 'exit';
  ms: number;
}

export type Outcome = Done | Failed | Skipped;

export interface PoolOptions {
  /** The worker module (render/worker.ts). */
  worker: URL;
  workerData: unknown;
  threads: number;
  heapMb: number;
  timeoutMs: number;
  onOutcome: (outcome: Outcome) => void;
}

type FromWorker = { type: 'start'; path: string } | Done | Failed | { type: 'group' };

/** Renders every group, `threads` at a time, and resolves once each page has an outcome. */
export async function runPool(groups: Job[][], options: PoolOptions): Promise<void> {
  const queue = groups.filter((group) => group.length).map((group) => [...group]);
  const threads = Math.max(1, Math.min(options.threads, queue.length));
  await Promise.all(Array.from({ length: threads }, () => lane(queue, options)));
}

async function lane(queue: Job[][], options: PoolOptions): Promise<void> {
  for (;;) {
    const group = queue.shift();
    if (!group) return;
    let rest = group;
    while (rest.length) rest = await renderGroup(rest, options);
  }
}

/** Renders `group` on a new thread; resolves with the pages left when the thread had to stop. */
function renderGroup(group: Job[], options: PoolOptions): Promise<Job[]> {
  return new Promise((resolve) => {
    const worker = new Worker(options.worker, {
      workerData: options.workerData,
      resourceLimits: { maxOldGenerationSizeMb: options.heapMb },
    });
    let current: { index: number; started: number; timer?: NodeJS.Timeout } | undefined;
    let settled = false;
    const finish = (left: Job[]) => {
      if (settled) return;
      settled = true;
      if (current?.timer) clearTimeout(current.timer);
      void worker.terminate();
      resolve(left);
    };
    const skip = (reason: Skipped['reason'], error?: Error) => {
      if (!current) {
        // The thread stopped before its first page: nothing in the group can render on it.
        for (const each of group) options.onOutcome({ type: 'failed', path: each.path, error: String(error ?? reason) });
        return finish([]);
      }
      const { index, started } = current;
      options.onOutcome({ type: 'skipped', path: group[index].path, reason, ms: Date.now() - started });
      finish(group.slice(index + 1));
    };
    worker.on('message', (message: FromWorker) => {
      if (message.type === 'start') {
        if (current?.timer) clearTimeout(current.timer);
        const index = group.findIndex((each) => each.path === message.path);
        current = { index, started: Date.now(), timer: setTimeout(() => skip('time'), options.timeoutMs) };
      } else if (message.type === 'group') {
        finish([]);
      } else {
        options.onOutcome(message);
      }
    });
    worker.on('error', (error: Error & { code?: string }) => {
      skip(error.code === 'ERR_WORKER_OUT_OF_MEMORY' ? 'memory' : 'exit', error);
    });
    worker.on('exit', () => {
      if (!settled) skip('exit');
    });
    worker.postMessage(group);
  });
}
