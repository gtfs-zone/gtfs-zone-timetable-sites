// What a page render read, for deciding later whether the page must render
// again: each data path (or a part of one, `path#part`) with the sha256 of
// what was read, "" for a file that was not there.
import { AsyncLocalStorage } from 'node:async_hooks';
import { createHash } from 'node:crypto';

export type Inputs = Map<string, string>;

const store = new AsyncLocalStorage<Inputs>();

/** Runs `fn`, noting in `inputs` each input read meanwhile. */
export function trackInputs<T>(inputs: Inputs, fn: () => Promise<T>): Promise<T> {
  return store.run(inputs, fn);
}

export function recordInput(key: string, hash: string): void {
  store.getStore()?.set(key, hash);
}

/** The hash a part of a document is recorded with: of its JSON as parsed, keys in file order. */
export function partHash(value: unknown): string {
  return value === undefined ? '' : createHash('sha256').update(JSON.stringify(value)).digest('hex');
}

/** The input key of a part of a site-wide document. */
export function partKey(path: string, part: string): string {
  return `${path}#${part}`;
}
