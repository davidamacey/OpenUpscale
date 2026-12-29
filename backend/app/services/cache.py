"""The picture cache under the work folder."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.config import Settings


def target(
    settings: Settings,
    root: str,
    path: str,
    source: os.stat_result,
    *extra: str,
    folder: str = "thumbs",
    suffix: str = ".jpg",
) -> Path:
    """Where the picture of this version of the file or folder is kept."""
    key = json.dumps([root, path, source.st_size, source.st_mtime_ns, *extra])
    return settings.work_dir / folder / f"{hashlib.sha256(key.encode()).hexdigest()}{suffix}"


@contextmanager
def atomic_target(final: Path) -> Iterator[Path]:
    """A temporary path that becomes final only when the block succeeds."""
    final.parent.mkdir(parents=True, exist_ok=True)
    partial = final.with_name(f"{final.stem}.{uuid.uuid4().hex}.part")
    try:
        yield partial
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
