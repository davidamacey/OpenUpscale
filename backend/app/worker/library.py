"""Index the videos of the media folders, so that they can be searched.

A run reads only files that are new or have changed (size or time), and what it has read is there at once, so an
interrupted run goes on where it stopped.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path

from app.config import UPLOADS
from app.models import utcnow
from app.repositories import library as repo
from app.repositories import state
from app.services import media, names, probe
from app.services.errors import Invalid
from app.worker.context import Context
from app.worker.lease import closed_on_error, stored, tried

LOG = logging.getLogger("openupscale.library")
KIND = "index"
WORKER = "download"
READ_AT_ONCE = 4
BATCH = 40
KNOWN_PAGE = 1000
# An index entry of PostgreSQL holds at most 2704 bytes.
MAX_PATH_BYTES = 2000
# The names that services/jobs.py gives: <source>.<height>p.<engine>[.<motion>][.<shape>][.<clean-up>][ (<number>)].<container>
MADE = re.compile(r"^(.+)\.\d+p(?:\.[^.]+){0,4}\.(?:mkv|mp4)$")


def index(context: Context) -> None:
    if not stored(context, lambda s: state.claim_task(s, KIND, WORKER, utcnow())):
        return

    def progress(count: int) -> None:
        log = f"{count} videos"
        tried(
            context,
            lambda s: state.update_task(s, KIND, log=log, heartbeat_at=utcnow()),
            otherwise=None,
        )

    def close(status: str) -> None:
        # The time stays: the sweep starts the next run an hour after it.
        stored(context, lambda s: state.update_task(s, KIND, status=status, heartbeat_at=utcnow()))

    with closed_on_error(lambda: close("failed")):
        progress(scan(context, progress))
        close("done")


def scan(context: Context, progress: Callable[[int], None]) -> int:
    """How many videos there are."""
    count = 0
    for root, base in context.settings.media_roots().items():
        # Uploads come and go, and have a list of their own.
        if root != UPLOADS and base.is_dir():
            count = _scan_root(context, root, count, progress)
    return count


def _known(context: Context, root: str) -> dict:
    found, after = {}, ""
    while page := stored(context, lambda s, a=after: repo.known(s, root, a, KNOWN_PAGE)):
        found |= {row.path: row for row in page}
        after = page[-1].path
    return found


def _made(output_dir: Path) -> set[str]:
    """Every upscale in the output folder, as the path it was made from without what the job added."""
    return {
        str(Path(folder.relative_to(output_dir), match[1]))
        for folder, _, files in output_dir.walk()
        if ".staging" not in folder.parts
        for file in files
        if (match := MADE.match(file))
    }


def _scan_root(context: Context, root: str, before: int, progress: Callable[[int], None]) -> int:
    base = media.root_dir(context.settings, root)
    known, made = _known(context, root), _made(context.settings.output_dir)
    seen, errors, turned = set(), [], {True: [], False: []}

    def changed():
        for path in media.walk(base, base, onerror=errors.append):
            if len(path.encode()) > MAX_PATH_BYTES:
                continue
            try:
                found = (base / path).stat()
            except OSError as error:
                errors.append(error)
                continue
            seen.add(path)
            whole = Path(root, path)
            upscaled = not made.isdisjoint((str(whole), str(whole.with_suffix(""))))
            old = known.get(path)
            if old is None or (old.size_bytes, old.mtime_ns) != (found.st_size, found.st_mtime_ns):
                yield {
                    "root": root,
                    "path": path,
                    "size_bytes": found.st_size,
                    "mtime_ns": found.st_mtime_ns,
                    "upscaled": upscaled,
                }
            elif old.upscaled != upscaled:
                turned[upscaled].append(old.id)

    with ThreadPoolExecutor(READ_AT_ONCE) as pool:
        for batch in batched(changed(), BATCH):
            heights = pool.map(lambda row: _height(base / row["path"]), batch)
            rows = [
                {**row, **names.from_path(root, row["path"]), "height": height}
                for row, height in zip(batch, heights, strict=True)
            ]
            stored(context, lambda s, new=rows: repo.save(s, new))
            progress(before + len(seen))
    for upscaled, keys in turned.items():
        for some in batched(keys, KNOWN_PAGE):
            stored(context, lambda s, k=list(some), u=upscaled: repo.set_upscaled(s, k, u))
    if errors or not seen:
        # A share that is away looks like an empty or an unreadable folder.
        LOG.warning("%s: nothing is taken out of the index (%d errors)", root, len(errors))
    else:
        gone = [row.id for path, row in known.items() if path not in seen]
        for some in batched(gone, KNOWN_PAGE):
            stored(context, lambda s, k=list(some): repo.remove(s, k))
    progress(before + len(seen))
    return before + len(seen)


def _height(path: Path) -> int | None:
    """Lines of the picture, whichever way up it was filmed. None for a file that cannot be read."""
    try:
        info = probe.media_info(path)
    except Invalid:
        return None
    return min(info.width, info.height) or None
