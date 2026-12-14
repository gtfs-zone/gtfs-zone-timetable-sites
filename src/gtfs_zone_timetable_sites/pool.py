"""Run one function over many items in worker processes, each capped in memory
and time, so one oversized or pathological feed fails alone instead of taking
the host down or holding up the rest."""

import multiprocessing
import resource
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from multiprocessing.connection import Connection


class WorkerError(Exception):
    """An item's failure, as "ExceptionType: message"."""


def limit_memory(max_bytes: int | None) -> None:
    """Cap this process's address space; allocations past it raise MemoryError."""
    if max_bytes:
        resource.setrlimit(resource.RLIMIT_AS, (max_bytes, max_bytes))


def guarded[T, R](fn: Callable[[T], R], item: T) -> R | WorkerError:
    """The result or a WorkerError. The error is formatted inside `except` and
    returned after it, so the failed call's frames, and the memory they hold,
    are gone before the result is sent back."""
    try:
        return fn(item)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    return WorkerError(error)


def child[T, R](
    fn: Callable[[T], R], item: T, max_bytes: int | None, send: Connection
) -> None:
    """The worker process: cap memory, run, send back the result."""
    limit_memory(max_bytes)
    send.send(guarded(fn, item))
    send.close()


def isolated[T, R](
    fn: Callable[[T], R],
    item: T,
    max_bytes: int | None,
    timeout: float | None = None,
) -> R | WorkerError:
    """`fn(item)` in a process of its own, so a crash fails only this item,
    killed when it has not finished after `timeout` seconds."""
    context = multiprocessing.get_context("forkserver")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=child, args=(fn, item, max_bytes, send))
    process.start()
    send.close()
    try:
        if not receive.poll(timeout):
            process.kill()
            return WorkerError(f"Timeout: no result after {timeout:g} s")
        return receive.recv()
    except EOFError:
        return WorkerError("BrokenProcessPool: worker died")
    finally:
        receive.close()
        process.join()


def run_all[T, R](
    fn: Callable[[T], R],
    items: Iterable[T],
    workers: int,
    max_bytes: int | None = None,
    timeout: float | None = None,
) -> Iterator[tuple[T, R | WorkerError]]:
    """(item, result or WorkerError) as each finishes, `workers` at a time,
    each item given `timeout` seconds. `workers` <= 1 runs in this process,
    uncapped."""
    if workers <= 1:
        for item in items:
            yield item, guarded(fn, item)
        return
    # The forkserver imports fn's module once, so each worker forks with it loaded.
    multiprocessing.get_context("forkserver").set_forkserver_preload(
        [getattr(fn, "func", fn).__module__]
    )
    with ThreadPoolExecutor(max_workers=workers) as threads:
        futures = {
            threads.submit(isolated, fn, item, max_bytes, timeout): item
            for item in items
        }
        for future in as_completed(futures):
            yield futures[future], future.result()
