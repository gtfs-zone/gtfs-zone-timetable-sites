// Processes rendering groups of pages, each with a heap cap. A page that runs
// one out of memory or past the time cap is skipped and reported; the process
// is replaced and the rest of its group goes on. Not worker threads: V8 can
// answer a thread's full heap by aborting the whole process.
import { type ChildProcess, fork } from 'node:child_process';
import { fileURLToPath } from 'node:url';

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
  /** The process's committed heap after the render, in MB. */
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
  processes: number;
  heapMb: number;
  timeoutMs: number;
  onOutcome: (outcome: Outcome) => void;
}

type FromWorker = { type: 'start'; path: string } | Done | Failed | { type: 'group' };

/** Renders every group, `processes` at a time, and resolves once each page has an outcome. */
export async function runPool(groups: Job[][], options: PoolOptions): Promise<void> {
  const queue = groups.filter((group) => group.length).map((group) => [...group]);
  const processes = Math.max(1, Math.min(options.processes, queue.length));
  await Promise.all(Array.from({ length: processes }, () => lane(queue, options)));
}

async function lane(queue: Job[][], options: PoolOptions): Promise<void> {
  let renderer: Renderer | undefined;
  try {
    for (;;) {
      const group = queue.shift();
      if (!group) return;
      let rest = group;
      while (rest.length) {
        renderer ??= new Renderer(options);
        const result = await renderer.run(rest);
        if (result.stopped) renderer = undefined;
        rest = result.left;
      }
    }
  } finally {
    await renderer?.close();
  }
}

interface Run {
  group: Job[];
  current?: { index: number; started: number; timer: NodeJS.Timeout };
  resolve: (result: { left: Job[]; stopped: boolean }) => void;
}

/** One render process, kept across groups (loading the build takes a while) until it has to stop. */
class Renderer {
  private options: PoolOptions;
  private child: ChildProcess;
  private run_?: Run;
  private stopped = false;

  constructor(options: PoolOptions) {
    this.options = options;
    this.child = fork(fileURLToPath(options.worker), [JSON.stringify(options.workerData)], {
      execArgv: [...process.execArgv, `--max-old-space-size=${options.heapMb}`],
    });
    this.child.on('message', (message: FromWorker) => this.message(message));
    this.child.on('error', (error) => this.stop('exit', error));
    this.child.on('exit', (code, signal) => {
      // V8 aborts on a full heap.
      const reason = signal === 'SIGABRT' || code === 134 ? 'memory' : 'exit';
      const stop = () => this.stop(reason, new Error(`the render process exited with ${signal ?? code}`));
      // Messages sent before the exit are still delivered until the channel closes.
      if (this.child.connected) this.child.once('disconnect', stop);
      else stop();
    });
  }

  /** Renders `group`; resolves with the pages left when the process had to stop. */
  run(group: Job[]): Promise<{ left: Job[]; stopped: boolean }> {
    if (this.stopped) return Promise.resolve({ left: group, stopped: true });
    return new Promise((resolve) => {
      this.run_ = { group, resolve };
      this.child.send(group);
    });
  }

  close(): Promise<void> {
    this.stopped = true;
    if (this.child.exitCode !== null || this.child.signalCode !== null) return Promise.resolve();
    return new Promise((resolve) => {
      this.child.once('exit', () => resolve());
      this.child.kill('SIGKILL');
    });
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
    this.child.kill('SIGKILL');
    const run = this.run_;
    if (!run) return;
    if (!run.current) {
      // The process stopped before its first page: nothing in the group can render on it.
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
