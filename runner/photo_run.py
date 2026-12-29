#!/usr/bin/env python3
"""The child of upscale_photos.py: reads photos, enlarges them on the card and writes them, three stages at once.

Jobs come in and results go out as lines of JSON (photo_jobs.py). A damaged file can end this program from within a
C library; the parent starts it again. What it writes has a name in --work until it is checked, so it can also be
killed at any time.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from queue import Queue
from typing import Any

# photos/ is beside this folder, and in the runner image within it.
sys.path.append(str(Path(__file__).resolve().parents[1]))
from photo_jobs import Area, Job, parse
from photo_models import hold_to, photo_model
from tiles import NoRoom, enlarge

from photos.check import CheckFailed, check
from photos.formats import SUFFIXES, Refused, check_result, output_format
from photos.inspect import Facts, inspect
from photos.libvips import pyvips
from photos.metadata import Enhancement, MetadataError, transfer
from photos.read import Photo, load
from photos.write import place, write

LOG = logging.getLogger("openupscale.photos")
READERS, WRITERS = 2, 4
# Millions of pixels, of sources and results together, that may be in memory. One photo over it runs alone.
ROOM_MP = 400
# So much of the card, and no more: a video can run beside it.
CARD_GB = 3
# Of a file name, in bytes: the limit of Linux file systems.
LONGEST_NAME = 255
PLAIN = "lanczos"
# A sign of life for each photo at most so often.
SIGN_EVERY_S = 1.0


class Voice:
    """Tells the parent, from any thread."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def say(self, job: Job, state: str, **more: Any) -> None:
        with self._lock:
            self._stream.write(json.dumps({"id": job.id, "state": state, **more}) + "\n")
            self._stream.flush()


class Room:
    """Bounds what is in memory. First come, first served, so a large photo is not passed by small ones for ever."""

    def __init__(self, size: float) -> None:
        self._size = size
        self._used = 0.0
        self._turn = threading.Lock()
        self._changed = threading.Condition()

    def take(self, amount: float) -> None:
        with self._turn, self._changed:
            self._changed.wait_for(lambda: not self._used or self._used + amount <= self._size)
            self._used += amount

    def give(self, amount: float) -> None:
        with self._changed:
            self._used -= amount
            self._changed.notify_all()


class Models:
    """The models on the card: those of the latest photo, so that the next one finds them loaded."""

    def __init__(self, folder: Path, catalogue: Path) -> None:
        hold_to(CARD_GB)
        self._folder, self._catalogue = folder, catalogue
        self._loaded: dict[str, Any] = {}

    def chain(self, names: tuple[str, ...]) -> list[Any]:
        # The others go first, to make room. A plain resize needs none.
        if names != (PLAIN,):
            self._loaded = {name: model for name, model in self._loaded.items() if name in names}
        for name in names:
            if name not in self._loaded:
                self._loaded[name] = photo_model(name, self._folder, self._catalogue)
        return [self._loaded[name] for name in names]


@dataclass
class Task:
    """A photo on its way through the three stages."""

    job: Job
    # The photo itself, or a link to it that libvips can open.
    source: Path
    facts: Facts | None = None
    pixels: int = 0
    # What it takes of the Room, and whether it has it.
    amount: float = 0.0
    held: bool = False
    target: Path = Path()
    photo: Photo | None = None
    made: Photo | None = None
    # Seconds of each stage, without the waiting in between.
    stages: dict[str, float] = field(default_factory=dict)


def cut(photo: Photo, area: Area) -> Photo:
    down, across = slice(area.y, area.y + area.h), slice(area.x, area.x + area.w)
    alpha = None if photo.alpha is None else photo.alpha[down, across]
    return replace(photo, pixels=photo.pixels[down, across], alpha=alpha)


def size_of(facts: Facts, area: Area | None) -> tuple[int, int]:
    """Width and height of what is enlarged."""
    if area is None:
        return facts.width, facts.height
    inside = area.x + area.w <= facts.width and area.y + area.h <= facts.height
    if min(area.x, area.y) < 0 or min(area.w, area.h) < 1 or not inside:
        raise Refused(f"the area is not within its {facts.width} x {facts.height} pixels")
    return area.w, area.h


def check_disk(folder: Path, pixels: int, facts: Facts, output: str) -> None:
    """Refuse before the card works for a file that will not fit. Without compression, or half of that for a JPEG."""
    channels = facts.channels + facts.alpha
    need = pixels * channels * (0.5 if output == "jpeg" else facts.depth / 8)
    free = shutil.disk_usage(folder).free
    if free < need:
        raise Refused(
            f"not enough disk space: up to {need / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free"
        )


class PhotoRun:
    def __init__(self, voice: Voice, models: Models, work: Path, version: str) -> None:
        self._voice, self._models = voice, models
        self._work, self._version = work, version
        self._room = Room(ROOM_MP)
        self._read: Queue[Task | None] = Queue()
        self._lines = ThreadPoolExecutor(1, "jobs")
        self._readers = ThreadPoolExecutor(READERS, "read")
        self._writers = ThreadPoolExecutor(WRITERS, "write")

    def run(self, lines: Iterable[bytes]) -> None:
        """Until the input ends. The card is this thread's."""
        self._lines.submit(self._take, lines).add_done_callback(end_if_broken)
        while (task := self._read.get()) is not None:
            if self._stage(task, "card", self._enlarge):
                self._writers.submit(self._write, task).add_done_callback(end_if_broken)
        self._writers.shutdown()

    def _take(self, lines: Iterable[bytes]) -> None:
        for line in lines:
            job = parse(line)
            task = Task(job, self._readable(job.source))
            self._readers.submit(self._open, task).add_done_callback(end_if_broken)
        self._readers.shutdown()
        self._read.put(None)

    def _readable(self, source: Path) -> Path:
        """pyvips takes only names in UTF-8, and old files can have others."""
        try:
            os.fspath(source).encode()
        except UnicodeEncodeError:
            suffix = source.suffix.encode(errors="ignore").decode()
            link = self._work / f".ou-{uuid.uuid4().hex[:16]}{suffix}"
            link.symlink_to(source)
            return link
        return source

    def _open(self, task: Task) -> None:
        self._voice.say(task.job, "started")
        if not self._stage(task, "read", self._look):
            return
        self._voice.say(task.job, "alive", stage="wait")
        self._room.take(task.amount)
        task.held = True
        if self._stage(task, "read", self._load):
            self._voice.say(task.job, "alive", stage="wait")
            self._read.put(task)

    def _write(self, task: Task) -> None:
        if not self._stage(task, "write", self._save):
            return
        notes = task.photo.notes if task.photo else ()
        self._leave(task)
        self._voice.say(
            task.job, "done", note="; ".join(notes), seconds=round(sum(task.stages.values()), 2),
            pixels=task.pixels, target=os.fspath(task.target),
            stages={name: round(seconds, 3) for name, seconds in task.stages.items()},
        )  # fmt: skip

    def _leave(self, task: Task) -> None:
        # Another thread may hold the task until its next one comes.
        task.photo = task.made = None
        if task.source != task.job.source:
            task.source.unlink(missing_ok=True)
        if task.held:
            self._room.give(task.amount)
            task.held = False

    def _stage(self, task: Task, name: str, work: Callable[[Task], None]) -> bool:
        """False when the photo failed, which is said then."""
        self._voice.say(task.job, "alive", stage=name)
        began = time.perf_counter()
        try:
            work(task)
        except (Refused, CheckFailed, MetadataError, NoRoom, OSError) as error:
            note = str(error)
        except (RuntimeError, TypeError, ValueError, MemoryError, pyvips.Error) as error:
            if "CUDA error" in str(error):
                # Nothing works on the card after one of these, so end: the parent begins again.
                raise
            LOG.exception("%s: %s failed", task.job.source, name)
            note = str(error).strip() or type(error).__name__
        else:
            spent = time.perf_counter() - began
            task.stages[name] = task.stages.get(name, 0.0) + spent
            return True
        self._leave(task)
        self._voice.say(task.job, "failed", note=note)
        return False

    def _look(self, task: Task) -> None:
        """Everything that can be refused before the photo is decoded."""
        job = task.job
        task.facts = facts = inspect(task.source)
        width, height = size_of(facts, job.area)
        output = output_format(facts.format, alpha=facts.alpha, wanted=job.format)
        check_result(width, height, job.scale, output)
        task.target = job.named(SUFFIXES[output])
        if len(os.fsencode(task.target.name)) > LONGEST_NAME:
            raise Refused(f"the name of its result would be longer than {LONGEST_NAME} bytes")
        if os.path.lexists(task.target):
            raise Refused(f"{task.target.name} is there already")
        task.pixels = width * height
        large = task.pixels * job.scale**2
        check_disk(self._work, large, facts, output)
        # With an area the whole photo is read, and most of it dropped again.
        task.amount = (facts.width * facts.height + large) / 1e6

    def _load(self, task: Task) -> None:
        assert task.facts
        photo = load(task.source, task.facts)
        task.photo = cut(photo, task.job.area) if task.job.area else photo

    def _enlarge(self, task: Task) -> None:
        assert task.photo
        job, said = task.job, time.monotonic()

        def sign() -> bool:
            """Asked before each tile. No photo is given up here: the parent ends the program instead."""
            nonlocal said
            if time.monotonic() - said > SIGN_EVERY_S:
                said = time.monotonic()
                self._voice.say(job, "alive", stage="card")
            return False

        chain = self._models.chain(job.chain)
        task.made = enlarge(task.photo, chain, job.scale, sign)

    def _save(self, task: Task) -> None:
        assert task.photo and task.made
        job, made, target = task.job, task.made, task.target
        temporary = write(made, self._work / f"photo{target.suffix}", quality=job.quality)
        try:
            if job.area is None:
                size = (made.pixels.shape[1], made.pixels.shape[0])
                settings = job.settings(target.suffix)
                done = Enhancement(job.engine, job.scale, self._version, settings)
                transfer(job.source, temporary, size=size, done=done, location=job.location)
            check(temporary, task.photo, job.scale)
            target.parent.mkdir(parents=True, exist_ok=True)
            place(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)


def end_if_broken(stage: Future) -> None:
    """A fault that no stage expects would leave its photo without an answer."""
    if error := stage.exception():
        LOG.error("stopping", exc_info=error)
        os._exit(70)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.WARNING)
    # The lines have the output to themselves: what a library prints goes to the log.
    stream = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    run = PhotoRun(Voice(stream), Models(args.models, args.catalogue), args.work, args.version)
    stream.write('{"state": "ready"}\n')
    stream.flush()
    run.run(sys.stdin.buffer)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("stopping")
        # At once: threads that wait for their turn would keep the program.
        os._exit(70)
