// A stand-in render thread for render/pool.ts's tests: /oom/ runs out of
// heap, /slow/ never finishes, /throw/ fails, anything else renders.
import { parentPort } from 'node:worker_threads';

parentPort.on('message', async (group) => {
  for (const job of group) {
    parentPort.postMessage({ type: 'start', path: job.path });
    if (job.path === '/oom/') {
      const hold = [];
      for (;;) hold.push(new Array(1e6).fill(hold.length));
    }
    if (job.path === '/slow/') await new Promise(() => {});
    if (job.path === '/throw/') {
      parentPort.postMessage({ type: 'failed', path: job.path, error: 'boom' });
      continue;
    }
    parentPort.postMessage({
      type: 'done', path: job.path, status: 200, inputs: {}, written: true, bytes: 1, ms: 0, heapMb: 0,
    });
  }
  parentPort.postMessage({ type: 'group' });
});
