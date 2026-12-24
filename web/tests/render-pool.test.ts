import { execFileSync } from 'node:child_process';
import { readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { type Job, type Outcome, runPool } from '../render/pool';

const job = (path: string): Job => ({ path, key: `${path.slice(1)}index.html`, fixed: [] });

async function run(groups: string[][], timeoutMs = 5_000): Promise<Map<string, Outcome>> {
  const outcomes = new Map<string, Outcome>();
  await runPool(
    groups.map((group) => group.map(job)),
    {
      worker: new URL('./fixtures/render/worker.mjs', import.meta.url),
      workerData: {},
      processes: 2,
      heapMb: 32,
      timeoutMs,
      onOutcome: (outcome) => outcomes.set(outcome.path, outcome),
    },
  );
  return outcomes;
}

describe('runPool', () => {
  it('renders every page of every group', async () => {
    const outcomes = await run([['/a/', '/a/fr/'], ['/b/'], ['/c/']]);
    expect([...outcomes.values()].map((o) => o.type)).toEqual(['done', 'done', 'done', 'done']);
  });

  it('skips a page that runs out of memory and goes on with its group', async () => {
    const outcomes = await run([['/a/', '/oom/', '/a/fr/'], ['/b/']]);
    expect(outcomes.get('/oom/')).toMatchObject({ type: 'skipped', reason: 'memory' });
    expect(outcomes.get('/a/')?.type).toBe('done');
    expect(outcomes.get('/a/fr/')?.type).toBe('done');
    expect(outcomes.get('/b/')?.type).toBe('done');
  }, 30_000);

  it('goes on when a page aborts its process', async () => {
    const outcomes = await run([['/a/', '/abort/', '/a/fr/'], ['/b/']]);
    expect(outcomes.get('/abort/')).toMatchObject({ type: 'skipped', reason: 'memory' });
    expect(outcomes.get('/a/')?.type).toBe('done');
    expect(outcomes.get('/a/fr/')?.type).toBe('done');
    expect(outcomes.get('/b/')?.type).toBe('done');
  });

  it('skips a page past the time cap and reports one that fails', async () => {
    const outcomes = await run([['/slow/', '/a/'], ['/throw/', '/b/']], 300);
    expect(outcomes.get('/slow/')).toMatchObject({ type: 'skipped', reason: 'time' });
    expect(outcomes.get('/throw/')).toMatchObject({ type: 'failed', error: 'boom' });
    expect(outcomes.get('/a/')?.type).toBe('done');
    expect(outcomes.get('/b/')?.type).toBe('done');
  });
});

describe('the runner', () => {
  // Node runs render/*.ts by stripping types: syntax it cannot strip fails only there.
  it.each(readdirSync(new URL('../render/', import.meta.url)).filter((name) => name.endsWith('.ts')))(
    'render/%s runs in strip-only mode',
    (name) => {
      execFileSync(process.execPath, ['--check', fileURLToPath(new URL(`../render/${name}`, import.meta.url))]);
    },
  );
});
