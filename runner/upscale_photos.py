#!/usr/bin/env python3
"""Enlarge photos with one model loaded for all of them. Two ways to say which:

Without --list, jobs are read from the standard input as lines of JSON while it is open, for the web app's worker:

    {"id": "...", "source": "/a.jpg", "target": "/out/a.jpg", "engine": "x4plus", "scale": 2, "clean": null,
     "format": "same", "quality": 95, "location": true, "area": null}

and answered in the same way, in the order in which they are finished:

    {"id": "...", "state": "started"}
    {"id": "...", "state": "done", "note": "...", "seconds": 7.1, "pixels": 12000000, "target": "/out/a.jpg"}
    {"id": "...", "state": "failed", "note": "why"}

With --list, for openupscale.sh, the files are in a file (photo_batch.py), and the answers are for people.

The work is done by photo_run.py. This program has no library in it that a damaged file could crash: it starts the
other again, and finds the photo that ended it.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from typing import Any

# photos/ is beside this folder, and in the runner image within it.
sys.path.append(str(Path(__file__).resolve().parents[1]))
import photo_batch
from photo_jobs import Job, parse

HERE = Path(__file__).resolve().parent
LOG = logging.getLogger("openupscale.photos")
# Photos that the child has at once: enough for all its threads.
OPEN = 8
# A stage without a sign of life for so long hangs. The slowest models say one for each tile.
SILENCE_S = 600.0
LOOK_EVERY_S = 5.0
# Ends of the child before it was ready, one after the other, that say that it cannot run here.
FALSE_STARTS = 2
# Answers come from two threads.
TELLING = threading.Lock()
Tell = Callable[[dict[str, Any]], None]


@dataclass
class Open:
    """A photo that the child has."""

    job: Job
    heard: float
    # Between two stages a photo waits for others, for as long as they take.
    waits: bool = True


class CannotRun(Exception):
    """The child does not start."""


class Supervisor:
    """Hands jobs to the child and passes its answers on. Every job gets exactly one that is done or failed."""

    def __init__(self, command: list[str], work: Path, tell: Tell, silence_s: float) -> None:
        self._command, self._work, self._tell = command, work, tell
        self._silence_s = silence_s
        # Of three threads: ("job", Job), ("last", error), ("said", (child, line)) and ("gone", child).
        self._events: Queue[tuple[str, Any]] = Queue()
        self._waiting: deque[Job] = deque()
        # Those that were open when the child ended: each is tried again alone.
        self._suspects: deque[Job] = deque()
        self._open: dict[str, Open] = {}
        self._ends: Counter[str] = Counter()
        self._begun: set[str] = set()
        self._child: subprocess.Popen[bytes] | None = None
        self._ready = False
        self._false_starts = 0
        self._more = True

    def run(self, jobs: Iterable[Job]) -> None:
        """Until all jobs have their answer. Raises CannotRun, after every job at hand was told that it failed."""
        ThreadPoolExecutor(1, "jobs").submit(self._take, jobs).add_done_callback(self._last)
        try:
            while self._more or self._open or self._waiting or self._suspects:
                self._hand_out()
                try:
                    kind, what = self._events.get(timeout=LOOK_EVERY_S)
                except Empty:
                    pass
                else:
                    self._handle(kind, what)
                self._end_what_hangs()
        finally:
            self._end_child()

    def _take(self, jobs: Iterable[Job]) -> None:
        for job in jobs:
            self._events.put(("job", job))

    def _last(self, taking: Future[None]) -> None:
        self._events.put(("last", taking.exception()))

    def _handle(self, kind: str, what: Any) -> None:
        if kind == "job":
            if any(what.id == job.id for job in (*self._waiting, *self._suspects)) or (
                what.id in self._open
            ):
                LOG.error("the job %s was given twice", what.id)
            else:
                self._waiting.append(what)
        elif kind == "last":
            self._more = False
            if what:
                raise what
        elif kind == "said" and what[0] is self._child:
            self._hear(what[1])
        elif kind == "gone" and what is self._child:
            self._lose()

    def _hand_out(self) -> None:
        if self._suspects:
            if not self._open:
                self._give(self._suspects.popleft())
            return
        while self._waiting and len(self._open) < OPEN:
            self._give(self._waiting.popleft())

    def _give(self, job: Job) -> None:
        if self._child is None:
            self._child = self._start()
        self._open[job.id] = Open(job, time.monotonic())
        assert self._child.stdin
        try:
            self._child.stdin.write(job.line().encode())
            self._child.stdin.flush()
        except BrokenPipeError:
            pass  # It has ended, which its reader says next.

    def _start(self) -> subprocess.Popen[bytes]:
        self._ready = False
        # In a group of its own: Ctrl-C reaches only this program, and an end takes ExifTool with it.
        child = subprocess.Popen(
            self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True
        )
        threading.Thread(target=self._listen, args=(child,), name="child", daemon=True).start()
        return child

    def _listen(self, child: subprocess.Popen[bytes]) -> None:
        assert child.stdout
        for line in child.stdout:
            self._events.put(("said", (child, line)))
        self._events.put(("gone", child))

    def _hear(self, line: bytes) -> None:
        try:
            row = json.loads(line)
        except ValueError:
            # The child was ended while it wrote.
            return
        if row["state"] == "ready":
            self._ready, self._false_starts = True, 0
            now = time.monotonic()
            for one in self._open.values():
                one.heard = now
            return
        one = self._open[row["id"]]
        one.heard = time.monotonic()
        if row["state"] == "alive":
            one.waits = row["stage"] == "wait"
        elif row["state"] == "started":
            one.waits = False
            if one.job.id not in self._begun:
                self._begun.add(one.job.id)
                self._tell(row)
        else:
            self._close(one.job, row)

    def _close(self, job: Job, answer: dict[str, Any]) -> None:
        self._open.pop(job.id, None)
        self._ends.pop(job.id, None)
        self._begun.discard(job.id)
        self._tell(answer)

    def _fail(self, job: Job, note: str) -> None:
        self._close(job, {"id": job.id, "state": "failed", "note": note})

    def _lose(self) -> None:
        """The child ended by itself, or never became ready."""
        assert self._child
        self._end_child()
        jobs = [one.job for one in self._open.values()]
        self._open.clear()
        if not self._ready:
            # No photo had been touched. One that is tried alone stays so.
            for job in reversed(jobs):
                (self._suspects if self._ends[job.id] else self._waiting).appendleft(job)
            self._false_starts += 1
            if self._false_starts >= FALSE_STARTS:
                self._give_up()
            return
        LOG.warning("the program that enlarges photos ended: starting it again")
        for job in jobs:
            self._ends[job.id] += 1
            if self._ends[job.id] > 1:
                self._fail(job, "it ended the program that enlarges photos, twice")
            else:
                self._suspects.append(job)

    def _give_up(self) -> None:
        for job in (*self._suspects, *self._waiting):
            self._fail(job, "the program that enlarges photos does not start")
        raise CannotRun("the program that enlarges photos does not start: see the messages above")

    def _end_what_hangs(self) -> None:
        now = time.monotonic()
        silent = [one for one in self._open.values() if now - one.heard > self._silence_s]
        if silent and not self._ready:
            self._lose()
            return
        hangs = [one.job for one in silent if not one.waits]
        if not hangs:
            return
        self._end_child()
        others = [one.job for one in self._open.values() if one.job not in hangs]
        self._open.clear()
        self._waiting.extendleft(reversed(others))
        for job in hangs:
            self._fail(job, f"it took too long: no sign of life for {self._silence_s:.0f} s")

    def _end_child(self) -> None:
        """At once, since nothing it writes has its name before it is finished. Removes what it leaves."""
        child, self._child = self._child, None
        if child is None:
            return
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()
        for left in self._work.glob(".ou-*"):
            left.unlink(missing_ok=True)


def tell_line(row: dict[str, Any]) -> None:
    with TELLING:
        sys.stdout.write(json.dumps(row) + "\n")
        sys.stdout.flush()


def jobs_of(lines: Iterable[bytes], tell: Tell) -> Iterable[Job]:
    """A line that is no job is answered at once and does not stop the others."""
    for line in lines:
        if not line.strip():
            continue
        try:
            yield parse(line)
        except ValueError as error:
            tell({"id": id_in(line), "state": "failed", "note": str(error)})


def id_in(line: bytes) -> str | None:
    try:
        return json.loads(line)["id"]
    except (ValueError, KeyError, TypeError):
        return None


def stop(number: int, _frame: object) -> None:
    """End through the clean-up, once: a second signal must not interrupt it."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise SystemExit(128 + number)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--work", type=Path, required=True,
                        help="a folder of this run alone, on the disk of the results")  # fmt: skip
    parser.add_argument("--models", type=Path, default=Path("/models"))
    parser.add_argument("--catalogue", type=Path, default=HERE.parent / "models/engines.tsv")
    parser.add_argument("--version", default="unknown", help="of OpenUpscale, for the history")
    parser.add_argument("--silence", type=float, default=SILENCE_S,
                        help="seconds without a sign of life after which a photo is given up")  # fmt: skip
    photo_batch.add_options(parser)
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    child = [sys.executable, str(HERE / "photo_run.py"), "--work", str(args.work),
             "--models", str(args.models), "--catalogue", str(args.catalogue),
             "--version", args.version]  # fmt: skip
    batch = photo_batch.Batch(args) if args.list else None
    tell = batch.tell if batch else tell_line
    given = batch.jobs() if batch else jobs_of(sys.stdin.buffer, tell)
    try:
        Supervisor(child, args.work, tell, args.silence).run(given)
    except CannotRun as error:
        LOG.error("%s", error)
        return 1
    return batch.finish() if batch else 0


if __name__ == "__main__":
    try:
        CODE: Any = main()
    except SystemExit as error:
        CODE = error.code
    sys.stdout.flush()
    # Not sys.exit: a thread may still wait for a file or for the next job.
    os._exit(CODE if isinstance(CODE, int) else 0)
