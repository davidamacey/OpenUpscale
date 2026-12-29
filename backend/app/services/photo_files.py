"""Facts and pictures of photos, read by another program (photos/look.py) that a damaged file may crash."""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.config import REPO_ROOT, Settings
from app.services.cache import atomic_target
from app.services.errors import Invalid, Unavailable

log = logging.getLogger(__name__)

# The largest result that is taken needs 12 seconds.
TIMEOUT_S = 60
# Every waiting request holds one of the threads that serve all routes; the page asks again.
WAIT_TIMEOUT_S = 2
# Each run may need 1.5 GB of memory for the largest photos.
_SLOTS = threading.BoundedSemaphore(2)
UNREADABLE = "it cannot be read"


class PhotoFacts(BaseModel):
    """What the header of a photo says."""

    width: int
    height: int
    size_bytes: int
    format: Literal["jpeg", "png", "tiff", "webp", "avif", "heic"]
    bits: int
    colour: str
    alpha: bool
    notes: list[str]

    @property
    def pixels(self) -> int:
        return self.width * self.height


@dataclass(frozen=True)
class _Said:
    answers: list[dict[str, Any]]
    in_time: bool


@contextmanager
def _slot() -> Iterator[None]:
    if not _SLOTS.acquire(timeout=WAIT_TIMEOUT_S):
        raise Unavailable("many photos are being read, try again")
    try:
        yield
    finally:
        _SLOTS.release()


def _look(settings: Settings, asked: Sequence[dict[str, Any]], timeout_s: float) -> _Said:
    """The answers that came, in order, and how the program ended."""
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    # Large photos are unpacked into a file; the folder goes away also when the program is killed.
    with tempfile.TemporaryDirectory(prefix="look-", dir=settings.work_dir) as scratch:
        try:
            ended = subprocess.run(
                [sys.executable, "-m", "photos.look"],
                input="".join(json.dumps(line) + "\n" for line in asked).encode(),
                capture_output=True,
                timeout=timeout_s,
                check=False,
                cwd=REPO_ROOT,
                env={**os.environ, "TMPDIR": scratch, "PYTHONPATH": str(REPO_ROOT)},
            )
            out, code = ended.stdout, ended.returncode
            if code == -signal.SIGKILL:
                # By the system, for its memory: the photo may well be read later.
                raise Unavailable("the photo could not be read: the machine is out of memory")
            if code:
                log.warning(
                    "reading photos ended with %d: %s",
                    code,
                    ended.stderr[-500:].decode(errors="replace"),
                )
        except subprocess.TimeoutExpired as error:
            out, code = error.stdout or b"", None
    lines = [line for line in out.splitlines(keepends=True) if line.endswith(b"\n")]
    return _Said([json.loads(line) for line in lines], in_time=code is not None)


def facts_of(
    settings: Settings, photos: Sequence[Path], *, within_s: float = TIMEOUT_S
) -> list[PhotoFacts | str]:
    """The facts of each photo, or why it is not taken. Shorter than `photos` when the time was over."""
    found: list[PhotoFacts | str] = []
    ends = time.monotonic() + within_s
    with _slot():
        while len(found) < len(photos) and (left := ends - time.monotonic()) > 0:
            asked = [{"source": str(photo)} for photo in photos[len(found) :]]
            said = _look(settings, asked, left)
            found += [
                answer["refused"] if "refused" in answer else PhotoFacts.model_validate(answer)
                for answer in said.answers
            ]
            if said.in_time and len(found) < len(photos):
                # The next one ended the program.
                found.append(UNREADABLE)
    return found


# By place, size and time of the file: the page asks again after every change of an option.
_KNOWN: OrderedDict[tuple[str, int, int], PhotoFacts | str] = OrderedDict()
_KNOWN_LOCK = threading.Lock()
MAX_KNOWN = 20_000


def _key(photo: Path) -> tuple[str, int, int]:
    found = photo.stat()
    return str(photo), found.st_size, found.st_mtime_ns


def read(
    settings: Settings, photos: Sequence[Path], *, most: int, within_s: float
) -> dict[Path, PhotoFacts | str]:
    """What is known of these photos, after opening at most so many of the others for so long."""
    found: dict[Path, PhotoFacts | str] = {}
    unknown = {}
    for photo in photos:
        try:
            key = _key(photo)
        except OSError:
            found[photo] = UNREADABLE
            continue
        with _KNOWN_LOCK:
            known = _KNOWN.get(key)
        if known is not None:
            found[photo] = known
        elif len(unknown) < most:
            unknown[photo] = key
    if unknown:
        answers = facts_of(settings, list(unknown), within_s=within_s)
        with _KNOWN_LOCK:
            for (photo, key), answer in zip(unknown.items(), answers, strict=False):
                found[photo] = _KNOWN[key] = answer
            while len(_KNOWN) > MAX_KNOWN:
                _KNOWN.popitem(last=False)
    return found


def facts(settings: Settings, photo: Path) -> PhotoFacts:
    found = read(settings, [photo], most=1, within_s=TIMEOUT_S).get(photo)
    if found is None:
        raise Unavailable("the photo could not be read in time")
    if isinstance(found, str):
        raise Invalid(f"{photo.name} is not taken: {found}")
    return found


def draw(
    settings: Settings,
    source: Path,
    target: Path,
    *,
    area: tuple[int, int, int, int] | None = None,
    max_side: int | None = None,
    lossless: bool = True,
) -> None:
    """Write a photo or a part of it to target as WebP. Raises Invalid when it cannot be read."""
    asked = {
        "source": str(source),
        "target": str(target),
        "area": area,
        "max_side": max_side,
        "lossless": lossless,
    }
    with _slot():
        said = _look(settings, [asked], TIMEOUT_S)
    if not said.in_time:
        raise Unavailable("the picture could not be made in time")
    if not said.answers:
        raise Invalid(UNREADABLE)
    if why := said.answers[0].get("refused"):
        raise Invalid(why)


def keep_drawing(
    settings: Settings, source: Path, target: Path, *, max_side: int, lossless: bool
) -> bool:
    """Draw it unless target is there. False when this photo gives no picture, which is remembered."""
    if target.is_file():
        return True
    failed = target.with_suffix(".none")
    if failed.exists():
        return False
    try:
        with atomic_target(target) as partial:
            draw(settings, source, partial, max_side=max_side, lossless=lossless)
    except Invalid as error:
        log.warning("no picture of %s: %s", source.name, error)
        failed.touch()
        return False
    return True
