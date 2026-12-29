"""Browse the mounted media. Every path from the browser is resolved here and kept inside its root."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from app import schemas
from app.config import UPLOADS, Settings
from app.services.errors import Invalid, NotFound, ServiceError
from photos import formats

# The same list as VIDEO_RE in openupscale.sh.
VIDEO_RE = re.compile(
    r"\.(avi|mkv|mp4|m4v|mov|mpg|mpeg|ts|wmv|vob|3gp|mts|m2ts|dv|mod|tod|flv|asf|webm|m2v)$",
    re.IGNORECASE,
)


def _ending_in(extensions: Iterable[str]) -> re.Pattern[str]:
    names = "|".join(sorted(extension.removeprefix(".") for extension in extensions))
    return re.compile(rf"\.({names})$", re.IGNORECASE)


PHOTO_RE = _ending_in(formats.PHOTO_EXTENSIONS)
# With those that are never taken: they are named with the reason instead of being left out.
PHOTO_LIKE_RE = _ending_in(formats.PHOTO_EXTENSIONS | formats.REFUSED_EXTENSIONS)
MAX_FOLDER_JOBS = 2000


def is_empty(folder: Path) -> bool:
    """Hidden files do not count: one keeps the folder that Compose mounts for an unused root."""
    try:
        with os.scandir(folder) as entries:
            return all(entry.name.startswith(".") for entry in entries)
    except OSError:
        return True


def roots(settings: Settings) -> list[str]:
    """The mounted media folders with something in them."""
    found = settings.media_roots()
    return [name for name, path in found.items() if name != UPLOADS and not is_empty(path)]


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


def resolve_photo(settings: Settings, root: str, path: str) -> Path:
    """Raises Invalid with the reason for a file that is never taken."""
    real = resolve(settings, root, path)
    if real.is_file() and (why := formats.refused_by_name(real.suffix)):
        raise Invalid(f"{real.name} is not taken: {why}")
    if not real.is_file() or not PHOTO_RE.search(real.name):
        raise Invalid(f"not a photo: {path}")
    return real


def same_file(settings: Settings, one: tuple[str, str], other: tuple[str, str]) -> bool:
    """Whether two (root, path) are one file, also through a link. A file that is gone is known by its name."""
    if one == other:
        return True
    try:
        return resolve(settings, *one).samefile(resolve(settings, *other))
    except (OSError, ServiceError):
        return False


def _inside(entry: os.DirEntry, base: Path) -> bool:
    if not entry.is_symlink():
        return True
    try:
        return Path(entry.path).resolve(strict=True).is_relative_to(base)
    except (OSError, RuntimeError):
        return False


def _entry(
    entry: os.DirEntry, prefix: str, base: Path, kind: re.Pattern[str]
) -> schemas.MediaEntry | None:
    if entry.name.startswith(".") or not _sendable(entry.name) or not _inside(entry, base):
        return None
    try:
        is_dir = entry.is_dir()
        if not is_dir and not (entry.is_file() and kind.search(entry.name)):
            return None
        size = 0 if is_dir else entry.stat().st_size
    except OSError:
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


def _is_other(entry: os.DirEntry, kind: re.Pattern[str]) -> bool:
    return not entry.name.startswith(".") and not kind.search(entry.name) and entry.is_file()


def browse(
    settings: Settings,
    root: str,
    path: str,
    cursor: str | None,
    limit: int,
    kind: re.Pattern[str] = VIDEO_RE,
) -> tuple[schemas.Page[schemas.MediaEntry], int]:
    """Folders and the files of this kind; and how many files are not."""
    base = root_dir(settings, root)
    folder = resolve(settings, root, path)
    if not folder.is_dir():
        raise Invalid(f"not a folder: {path}")
    prefix = f"{path.strip('/')}/" if path.strip("/") not in ("", ".") else ""
    with os.scandir(folder) as scan:
        inside = list(scan)
    entries = [item for found in inside if (item := _entry(found, prefix, base, kind))]
    others = sum(_is_other(found, kind) for found in inside)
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
    return schemas.Page[schemas.MediaEntry](items=items, next_cursor=next_cursor), others


def _sendable(name: str) -> bool:
    """A name that is not valid UTF-8 can neither be sent to the browser nor stored."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def walk(
    base: Path,
    asked: Path,
    onerror: Callable[[OSError], None] | None = None,
    skipped: Callable[[str], None] | None = None,
    kind: re.Pattern[str] = VIDEO_RE,
) -> Iterator[str]:
    """The path below base of every file of this kind under asked. Skipped hears of names that are not valid UTF-8."""
    for folder, dirs, files in os.walk(asked, onerror=onerror):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            file = Path(folder, name)
            if name.startswith(".") or not kind.search(name):
                continue
            real = file.resolve()
            if not (real.is_relative_to(base) and real.is_file() and kind.search(real.name)):
                continue
            relative = file.relative_to(base).as_posix()
            if _sendable(relative):
                yield relative
            elif skipped:
                skipped(relative)


def videos_in(settings: Settings, root: str, path: str) -> tuple[list[str], int]:
    """Relative paths of the video at path, or of every video under that folder; and how many were
    left out because their name is not valid UTF-8."""
    base = root_dir(settings, root)
    target = resolve(settings, root, path)
    if target.is_file():
        resolve_video(settings, root, path)
        return [Path(path).as_posix()], 0
    asked = base / Path(path)
    found: list[str] = []
    skipped: list[str] = []
    for video in walk(base, asked, skipped=skipped.append):
        found.append(video)
        if len(found) > MAX_FOLDER_JOBS:
            raise Invalid(f"more than {MAX_FOLDER_JOBS} videos: choose a smaller folder")
    if not found:
        why = f": {len(skipped)} have a name that is not valid UTF-8" if skipped else ""
        raise Invalid(f"no video files in that folder{why}")
    return found, len(skipped)
