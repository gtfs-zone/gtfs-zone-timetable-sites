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
  let thread: Thread | undefined;
  try {
    for (;;) {
      const group = queue.shift();
      if (!group) return;
      let rest = group;
      while (rest.length) {
        thread ??= new Thread(options);
        const result = await thread.run(rest);
        if (result.stopped) thread = undefined;
        rest = result.left;
      }
    }
  } finally {
    await thread?.close();
  }
}

interface Run {
  group: Job[];
  current?: { index: number; started: number; timer: NodeJS.Timeout };
  resolve: (result: { left: Job[]; stopped: boolean }) => void;
}

/** One render thread, kept across groups (loading the build takes a while) until it has to stop. */
class Thread {
  private options: PoolOptions;
  private worker: Worker;
  private run_?: Run;
  private stopped = false;

  constructor(options: PoolOptions) {
    this.options = options;
    this.worker = new Worker(options.worker, {
      workerData: options.workerData,
      resourceLimits: { maxOldGenerationSizeMb: options.heapMb },
    });
    this.worker.on('message', (message: FromWorker) => this.message(message));
    this.worker.on('error', (error: Error & { code?: string }) => {
      this.stop(error.code === 'ERR_WORKER_OUT_OF_MEMORY' ? 'memory' : 'exit', error);
    });
    this.worker.on('exit', () => this.stop('exit'));
  }

  /** Renders `group`; resolves with the pages left when the thread had to stop. */
  run(group: Job[]): Promise<{ left: Job[]; stopped: boolean }> {
    if (this.stopped) return Promise.resolve({ left: group, stopped: true });
    return new Promise((resolve) => {
      this.run_ = { group, resolve };
      this.worker.postMessage(group);
    });
  }

  close(): Promise<number> {
    this.stopped = true;
    return this.worker.terminate();
  }

  private message(message: FromWorker): void {
    const run = this.run_;
    if (!run) return;
    if (message.type === 'start') {
      if (run.current) clearTimeout(run.current.timer);
      const index = run.group.findIndex((each) => each.path === message.path);
      run.current = { index, started: Date.now(), timer: setTimeout(() => this.stop('time'), this.options.timeoutMs) };
    } else if (message.type === 'group') {
      this.settle({ left: [], stopped: false });
    } else {
      this.options.onOutcome(message);
    }
  }

  private settle(result: { left: Job[]; stopped: boolean }): void {
    const run = this.run_;
    if (!run) return;
    if (run.current) clearTimeout(run.current.timer);
    this.run_ = undefined;
    run.resolve(result);
  }

  private stop(reason: Skipped['reason'], error?: Error): void {
    if (this.stopped) return;
    this.stopped = true;
    void this.worker.terminate();
    const run = this.run_;
    if (!run) return;
    if (!run.current) {
      // The thread stopped before its first page: nothing in the group can render on it.
      for (const each of run.group) {
        this.options.onOutcome({ type: 'failed', path: each.path, error: String(error ?? reason) });
      }
      return this.settle({ left: [], stopped: true });
    }
    const { index, started } = run.current;
    this.options.onOutcome({ type: 'skipped', path: run.group[index].path, reason, ms: Date.now() - started });
    this.settle({ left: run.group.slice(index + 1), stopped: true });
  }
}
