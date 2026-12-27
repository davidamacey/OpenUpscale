"""Read, work and write at the same time: three threads joined by two bounded queues."""

from __future__ import annotations

import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator
    from concurrent.futures import Future

# How long a thread that waits on a queue may take to notice that the run has ended.
POLL_S = 0.1


class Stopped(Exception):
    """Another stage ended the run."""


class Pipe[T]:
    """A bounded queue whose two ends both give up once stop is set."""

    def __init__(self, depth: int, stop: threading.Event) -> None:
        self._items: queue.Queue[T | None] = queue.Queue(depth)
        self._stop = stop

    def put(self, item: T | None) -> None:
        """None ends the stream."""
        while not self._stop.is_set():
            try:
                return self._items.put(item, timeout=POLL_S)
            except queue.Full:
                continue
        raise Stopped

    def __iter__(self) -> Iterator[T]:
        while not self._stop.is_set():
            try:
                item = self._items.get(timeout=POLL_S)
            except queue.Empty:
                continue
            if item is None:
                return
            yield item
        raise Stopped


def run_overlapped[A, B, R](
    read: Generator[A],
    work: Callable[[Iterator[A]], Iterator[B]],
    write: Callable[[Iterator[B]], R],
    depth: int,
) -> R:
    """Pass everything read yields through work to write, in order, and return what write returns.

    read and write each run in a thread of their own; work runs in the caller's, which is also where
    Python delivers signals. The first failure in any of the three ends the others and is raised here.
    """
    stop = threading.Event()
    incoming: Pipe[A] = Pipe(depth, stop)
    outgoing: Pipe[B] = Pipe(depth, stop)

    def read_all() -> None:
        with closing(read):
            for item in read:
                incoming.put(item)
        incoming.put(None)

    def stop_on_failure(done: Future) -> None:
        if done.exception():
            stop.set()

    with ThreadPoolExecutor(2, thread_name_prefix="runner") as pool:
        try:
            reading, writing = pool.submit(read_all), pool.submit(write, iter(outgoing))
            reading.add_done_callback(stop_on_failure)
            writing.add_done_callback(stop_on_failure)
            for made in work(iter(incoming)):
                outgoing.put(made)
            outgoing.put(None)
            return writing.result()
        except Stopped:
            failures = [stage.exception() for stage in (reading, writing)]
            raise next(e for e in failures if e and not isinstance(e, Stopped)) from None
        finally:
            # Also when work fails or a signal arrives: leaving the pool waits for both threads.
            stop.set()
