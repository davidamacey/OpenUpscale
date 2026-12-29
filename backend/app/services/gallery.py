"""Titles and pictures for the media browser: Plex, then a file beside the video, then a still."""

from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from app import schemas
from app.config import Settings
from app.services import cache, media, photo_files, stills
from app.services.errors import NotFound
from app.services.plex import PlexLibrary
from app.services.plex_index import Art

log = logging.getLogger(__name__)

FOLDER_STEMS = ("poster", "folder", "cover")
FOLDER_SUFFIXES = (".jpg", ".png")
MEDIA_TYPES = {".jpg": "image/jpeg", ".png": "image/png"}
MAX_ARTWORK_BYTES = 20_000_000
POSTER_SIZE = (320, 480)
WIDE_SIZE = (480, 270)
FRESH_S = 86_400
# A picture that stands in for Plex's is asked for again soon.
STAND_IN_S = 60


@dataclass(frozen=True)
class Image:
    path: Path
    media_type: str
    max_age_s: int


def thumb_url(root: str, path: str, art: Art | None, mtime_ns: int) -> str:
    # The version only makes the address change when the picture does.
    version = str(mtime_ns)
    if art and art.thumb:
        version = hashlib.sha256(art.thumb.encode()).hexdigest()[:12]
    return f"/api/media/thumb?{urlencode({'root': root, 'path': path, 'v': version})}"


def browse(
    settings: Settings,
    plex: PlexLibrary,
    root: str,
    path: str,
    cursor: str | None,
    limit: int,
) -> schemas.Page[schemas.MediaEntry]:
    page, _ = media.browse(settings, root, path, cursor, limit)
    base = media.root_dir(settings, root)
    for item in page.items:
        art = plex.folder(item.path) if item.is_dir else plex.file(item.path)
        item.poster = item.is_dir
        if art:
            item.title, item.subtitle, item.summary = art.title, art.subtitle, art.summary
            item.poster = item.is_dir or art.poster
        try:
            changed = 0 if art and art.thumb else (base / item.path).stat().st_mtime_ns
        except OSError:
            continue
        item.thumb_url = thumb_url(root, item.path, art, changed)
    return page


def _beside(base: Path, folder: Path, names: list[str]) -> Path | None:
    """The first of names in folder, case ignored, that is a modest file inside the root."""
    try:
        with os.scandir(folder) as scan:
            found = {entry.name.lower(): entry.path for entry in scan}
    except OSError:
        return None
    for name in names:
        if name not in found:
            continue
        try:
            real = Path(found[name]).resolve(strict=True)
            usable = real.is_file() and real.stat().st_size <= MAX_ARTWORK_BYTES
        except (OSError, RuntimeError):
            continue
        if usable and real.is_relative_to(base) and real.suffix.lower() in MEDIA_TYPES:
            return real
    return None


def _from_plex(
    settings: Settings,
    plex: PlexLibrary,
    root: str,
    path: str,
    source: os.stat_result,
    is_dir: bool,
) -> tuple[Path | None, bool]:
    """(cached picture or None, whether Plex has one for this path)."""
    art = plex.folder(path) if is_dir else plex.file(path)
    if art is None or art.thumb is None:
        return None, False
    target = cache.target(settings, root, path, source, art.thumb)
    if not target.is_file():
        data = plex.image(art.thumb, *(POSTER_SIZE if art.poster else WIDE_SIZE))
        if data is None:
            return None, True
        with cache.atomic_target(target) as partial:
            partial.write_bytes(data)
    return target, True


def _of_photo(settings: Settings, root: str, path: str, real: Path) -> Image:
    target = cache.target(settings, root, path, real.stat(), suffix=".webp")
    try:
        if photo_files.keep_drawing(settings, real, target, max_side=stills.WIDTH, lossless=False):
            return Image(target, "image/webp", FRESH_S)
    except OSError as error:
        log.warning("the picture cache cannot be used: %s", type(error).__name__)
    raise NotFound(f"no picture for {path}")


def thumbnail(settings: Settings, plex: PlexLibrary, root: str, path: str) -> Image:
    real = media.resolve(settings, root, path)
    is_dir = real.is_dir()
    if media.PHOTO_RE.search(real.name) and not is_dir:
        return _of_photo(settings, root, path, real)
    if not is_dir:
        media.resolve_video(settings, root, path)
    base = media.root_dir(settings, root)
    source = real.stat()
    try:
        cached, expected = _from_plex(settings, plex, root, path, source, is_dir)
        if cached:
            return Image(cached, "image/jpeg", FRESH_S)
        max_age = STAND_IN_S if expected else FRESH_S

        asked = base / path
        if is_dir:
            folder = asked
            names = [f"{stem}{end}" for stem in FOLDER_STEMS for end in FOLDER_SUFFIXES]
        else:
            folder = asked.parent
            names = [f"{asked.stem}.jpg".lower(), f"{asked.stem}-thumb.jpg".lower()]
        if found := _beside(base, folder, names):
            return Image(found, MEDIA_TYPES[found.suffix.lower()], max_age)

        if not is_dir:
            target = cache.target(settings, root, path, source)
            if stills.make(real, target):
                return Image(target, "image/jpeg", max_age)
    except OSError as error:
        log.warning("the picture cache cannot be used: %s", type(error).__name__)
    raise NotFound(f"no picture for {path}")
