// A stand-in render process for render/pool.ts's tests: /oom/ runs out of
// heap, /abort/ dies as V8 does on a full heap, /slow/ never finishes, /throw/ fails, anything else renders.
process.on('message', async (group) => {
  for (const job of group) {
    process.send({ type: 'start', path: job.path });
    if (job.path === '/oom/') {
      const hold = [];
      for (;;) hold.push(new Array(1e6).fill(hold.length));
    }
    if (job.path === '/abort/') process.abort();
    if (job.path === '/slow/') await new Promise(() => {});
    if (job.path === '/throw/') {
      process.send({ type: 'failed', path: job.path, error: 'boom' });
      continue;
    }
    process.send({
      type: 'done', path: job.path, status: 200, inputs: {}, written: true, bytes: 1, ms: 0, heapMb: 0,
    });
  }
  process.send({ type: 'group' });
});
