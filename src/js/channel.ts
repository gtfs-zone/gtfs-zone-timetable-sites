// A page-wide value that modules set and follow without importing each other.
// The latest value is kept, so a late follower reads it with get().

export interface Channel<T> {
  get(): T;
  /** Sets the value and calls the followers, unless it is the same as before. */
  set(value: T): void;
  on(fn: (value: T) => void): void;
}

export function channel<T>(
  initial: T,
  same: (a: T, b: T) => boolean = Object.is
): Channel<T> {
  let value = initial;
  const followers: ((value: T) => void)[] = [];
  return {
    get: () => value,
    set(next) {
      if (same(value, next)) return;
      value = next;
      for (const fn of followers) fn(value);
    },
    on(fn) {
      followers.push(fn);
    },
  };
}
