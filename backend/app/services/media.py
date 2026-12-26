"""Browse the mounted media. Every path from the browser is resolved here and kept inside its root."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from pathlib import Path

from app import schemas
from app.config import Settings
from app.services.errors import Invalid, NotFound

# The same list as VIDEO_RE in openupscale.sh.
VIDEO_RE = re.compile(r"\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv)$", re.IGNORECASE)
MAX_FOLDER_JOBS = 500


def roots(settings: Settings) -> list[str]:
    return list(settings.media_roots())


def root_dir(settings: Settings, root: str) -> Path:
    base = settings.media_roots().get(root)
    if base is None:
        raise NotFound(f"no media folder named {root}")
    return base.resolve()


def resolve(settings: Settings, root: str, path: str) -> Path:
    """The real file or folder for root and relative path; refuses anything outside the root."""
    base = root_dir(settings, root)
    relative = Path(path)
    if "\0" in path or relative.is_absolute() or ".." in relative.parts:
        raise Invalid("the path must stay inside its media folder")
    try:
        real = (base / relative).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise NotFound(f"no such file or folder: {path}") from error
    if not real.is_relative_to(base):
        raise Invalid("the path must stay inside its media folder")
    return real


def resolve_video(settings: Settings, root: str, path: str) -> Path:
    real = resolve(settings, root, path)
    # The real name, not the link's: a link called x.mkv must not reach a non-video file.
    if not real.is_file() or not VIDEO_RE.search(real.name):
        raise Invalid(f"not a video file: {path}")
    return real


def _inside(entry: os.DirEntry, base: Path) -> bool:
    if not entry.is_symlink():
        return True
    try:
        return Path(entry.path).resolve(strict=True).is_relative_to(base)
    except (OSError, RuntimeError):
        return False


def _entry(entry: os.DirEntry, prefix: str, base: Path) -> schemas.MediaEntry | None:
    if entry.name.startswith(".") or not _inside(entry, base):
        return None
    try:
        is_dir = entry.is_dir()
        if not is_dir and not (entry.is_file() and VIDEO_RE.search(entry.name)):
            return None
        size = 0 if is_dir else entry.stat().st_size
        # A name that is not valid UTF-8 cannot be sent to the browser.
        entry.name.encode()
    except (OSError, UnicodeEncodeError):
        return None
    return schemas.MediaEntry(
        name=entry.name, path=f"{prefix}{entry.name}", is_dir=is_dir, size_bytes=size
    )


def _sort_key(entry: schemas.MediaEntry) -> tuple[bool, str]:
    return (not entry.is_dir, entry.name)


def _decode_cursor(cursor: str) -> tuple[bool, str]:
    try:
        is_file, name = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        return (bool(is_file), str(name))
    except (binascii.Error, ValueError, TypeError) as error:
        raise Invalid("bad cursor") from error


def browse(
    settings: Settings, root: str, path: str, cursor: str | None, limit: int
) -> schemas.Page[schemas.MediaEntry]:
    base = root_dir(settings, root)
    folder = resolve(settings, root, path)
    if not folder.is_dir():
        raise Invalid(f"not a folder: {path}")
    prefix = f"{path.strip('/')}/" if path.strip("/") not in ("", ".") else ""
    with os.scandir(folder) as scan:
        entries = [item for found in scan if (item := _entry(found, prefix, base))]
    entries.sort(key=_sort_key)
    if cursor:
        after = _decode_cursor(cursor)
        entries = [item for item in entries if _sort_key(item) > after]
    items = entries[:limit]
    more = len(entries) > limit
    next_cursor = (
        base64.urlsafe_b64encode(json.dumps(_sort_key(items[-1])).encode()).decode()
        if more
        else None
    )
    return schemas.Page[schemas.MediaEntry](items=items, next_cursor=next_cursor)


def videos_in(settings: Settings, root: str, path: str) -> list[str]:
    """Relative paths of the video at path, or of every video under that folder."""
    base = root_dir(settings, root)
    target = resolve(settings, root, path)
    if target.is_file():
        resolve_video(settings, root, path)
        return [Path(path).as_posix()]
    asked = base / Path(path)
    found: list[str] = []
    for folder, dirs, files in os.walk(asked):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            file = Path(folder, name)
            if name.startswith(".") or not VIDEO_RE.search(name):
                continue
            real = file.resolve()
            if not (real.is_relative_to(base) and real.is_file() and VIDEO_RE.search(real.name)):
                continue
            found.append(file.relative_to(base).as_posix())
            if len(found) > MAX_FOLDER_JOBS:
                raise Invalid(f"more than {MAX_FOLDER_JOBS} videos: choose a smaller folder")
    if not found:
        raise Invalid("no video files in that folder")
    return found
