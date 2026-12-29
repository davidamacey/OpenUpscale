"""Uploads: what may come in, where it goes, and when it goes away again.

Parts of a file wait in a hidden folder until all of it is there. The downloader then looks at it (worker/uploads.py)
and moves it into the folder of its set, which is used like a mounted media folder.
"""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app import schemas, schemas_uploads
from app.config import UPLOADS, Settings
from app.models import UploadFile, UploadSet, utcnow
from app.repositories import state
from app.repositories import uploads as repo
from app.schemas_photo_values import Media
from app.services import media, upload_names
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Invalid, NotFound, TooLarge, Unavailable
from app.services.wire import aware
from photos import formats

LOG = logging.getLogger("openupscale.uploads")
INCOMING = ".incoming"
# The address of the tus protocol, below the prefix of the API.
TRANSFERS = "/uploads/files"
# One request is held in memory until it is on the disk. A phone that loses its connection sends this much again.
PART_BYTES = 8 * 2**20
MAX_PART_BYTES = 2 * PART_BYTES
AT_ONCE = 4
OFF = "uploads are turned off: set UPLOADS=on in the .env file and start the app again"
GB = 10**9


@dataclass(frozen=True)
class Asked:
    """A file as the browser describes it."""

    set_id: UUID
    name: str
    size: int
    modified_ms: int


def incoming(settings: Settings) -> Path:
    return settings.upload_dir / INCOMING


def part(settings: Settings, file_id: UUID) -> Path:
    """What has arrived of a file. What is known of its transfer is beside it (info)."""
    return incoming(settings) / file_id.hex


def info(settings: Settings, file_id: UUID) -> Path:
    return incoming(settings) / f"{file_id.hex}.info"


def received(settings: Settings, file_id: UUID) -> int:
    """How much of it is safely on the disk, as its sender was told."""
    try:
        return int(json.loads(info(settings, file_id).read_text())["offset"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def _still_to_come(session: Session, settings: Settings) -> int:
    """Declared, but not on the disk yet."""
    rows = repo.receiving(session)
    return sum(max(row.bytes - received(settings, row.public_id), 0) for row in rows)


def _room(session: Session, settings: Settings, keep_free_gb: int) -> tuple[int, str]:
    """What can still be uploaded, and why it is not more."""
    allowed = settings.upload_max_total_gb * GB - repo.booked_bytes(session)
    disk = shutil.disk_usage(settings.upload_dir).free
    disk -= keep_free_gb * GB + _still_to_come(session, settings)
    if disk < allowed:
        return max(disk, 0), f"{keep_free_gb} GB of the disk are to stay free"
    return max(allowed, 0), (
        f"all uploads together may have {settings.upload_max_total_gb} GB: delete some that you no longer need"
    )


def _off(settings: Settings) -> str | None:
    if not settings.uploads:
        return OFF
    if not settings.upload_dir.is_dir():
        return "the folder for uploads is missing: run ./setup-openupscale.sh again"
    return None


def limits(
    session: Session, settings: Settings, *, open_to_all: bool
) -> schemas_uploads.UploadLimits:
    reason = _off(settings)
    free = 0
    if reason is None:
        free, why = _room(session, settings, state.preferences(session).min_free_disk_gb)
        reason = None if free else f"there is no room: {why}"
    return schemas_uploads.UploadLimits(
        enabled=reason is None,
        reason=reason,
        max_total_bytes=settings.upload_max_total_gb * GB,
        used_bytes=repo.booked_bytes(session),
        free_bytes=free,
        max_photo_bytes=formats.MAX_SOURCE_BYTES,
        max_files=schemas_uploads.MAX_FILES,
        keep_days=settings.upload_keep_days,
        part_bytes=PART_BYTES,
        at_once=AT_ONCE,
        endpoint=f"/api{TRANSFERS}",
        open_to_all=open_to_all,
    )


def _require_room(session: Session, settings: Settings, size: int) -> None:
    """The lock lets one file after the other be weighed: two together may not take the last room twice."""
    free, why = _room(session, settings, state.preferences(session, lock=True).min_free_disk_gb)
    if size > free:
        raise TooLarge(
            f"there is room for {free / GB:.1f} GB and not for {size / GB:.1f} GB: {why}"
        )


def _require_on(settings: Settings) -> None:
    if why := _off(settings):
        raise Invalid(why)


def readable(session: Session, label: str) -> str:
    """The name of the set, where a label begins with its folder."""
    root, _, rest = label.partition("/")
    folder, slash, inside = rest.partition("/")
    name = repo.name_of(session, folder) if root == UPLOADS and folder else None
    if name is None:
        return label
    return name if name == inside else f"{name}{slash}{inside}"


def create(
    session: Session, settings: Settings, asked: schemas_uploads.UploadRequest
) -> schemas_uploads.UploadSet:
    _require_on(settings)
    _require_room(session, settings, asked.bytes)
    now, public_id = utcnow(), uuid4()
    row = UploadSet(
        public_id=public_id,
        media=asked.media,
        name=asked.name or f"{now:%Y-%m-%d %H:%M}",
        folder=f"{now:%Y-%m-%d}_{public_id.hex[:8]}",
    )
    repo.add_set(session, row)
    session.commit()
    return _to_wire(session, settings, [row])[0]


def _refused_by_name(asked: Asked, medium: Media) -> str | None:
    """Before a byte is sent. A photo without an ending gets the right one from its content."""
    suffix = PurePosixPath(asked.name).suffix
    if medium == "video":
        return None if media.VIDEO_RE.search(asked.name) else "it is not a video that can be read"
    if why := formats.refused_by_name(suffix):
        return why
    if suffix and not media.PHOTO_RE.search(asked.name):
        return "it is not a photo"
    if asked.size > formats.MAX_SOURCE_BYTES:
        return f"it is over {formats.MAX_SOURCE_BYTES / GB:.0f} GB"
    return None


def free_path(session: Session, set_key: int, wanted: PurePosixPath) -> str:
    """A phone calls every picture of its camera image.jpg."""
    names = [str(wanted), *(upload_names.numbered(wanted, number) for number in range(2, 100))]
    taken = repo.taken_paths(session, set_key, names)
    return next(
        (name for name in names if name not in taken),
        upload_names.numbered(wanted, uuid4().hex[:8]),
    )


def book(session: Session, settings: Settings, asked: Asked) -> UUID:
    """Takes the room for a file before its first byte."""
    _require_on(settings)
    if asked.size <= 0:
        raise Invalid("it is empty")
    _require_room(session, settings, asked.size)
    of_set = repo.get_set(session, asked.set_id, lock=True)
    if of_set is None:
        raise NotFound("this upload was deleted: start a new one")
    if why := _refused_by_name(asked, of_set.media):
        raise Invalid(why)
    if of_set.files >= schemas_uploads.MAX_FILES:
        raise TooLarge(f"an upload has at most {schemas_uploads.MAX_FILES:,} files")
    row = UploadFile(
        public_id=uuid4(),
        set_id=of_set.id,
        path=free_path(session, of_set.id, upload_names.safe_path(asked.name)),
        original=asked.name,
        bytes=asked.size,
        modified_ms=asked.modified_ms,
        status=repo.RECEIVING,
    )
    repo.add_file(session, row)
    repo.book(session, of_set.id, asked.size, utcnow())
    session.commit()
    return row.public_id


def arrived(session: Session, dispatcher: Dispatcher, file_id: UUID) -> None:
    changed = repo.arrived(session, file_id)
    session.commit()
    if changed:
        # Otherwise the sweep of the downloader finds it.
        with contextlib.suppress(Unavailable):
            dispatcher.uploads()


def _to_wire(
    session: Session, settings: Settings, rows: list[UploadSet]
) -> list[schemas_uploads.UploadSet]:
    counts = repo.counts(session, [row.id for row in rows])
    kept = timedelta(days=settings.upload_keep_days)
    states = (repo.RECEIVING, repo.CHECKING, repo.READY, repo.REFUSED)
    return [
        schemas_uploads.UploadSet(
            id=row.public_id,
            media=row.media,
            name=row.name,
            root=UPLOADS,
            path=row.folder,
            bytes=row.bytes,
            created_at=aware(row.created_at),
            kept_until=aware(row.last_used_at) + kept,
            **{status: counts[row.id].get(status, 0) for status in states},
        )
        for row in rows
    ]


def page(
    session: Session, settings: Settings, asked: schemas_uploads.UploadQuery
) -> schemas.Page[schemas_uploads.UploadSet]:
    rows = repo.page(session, asked.media, asked.cursor, asked.limit + 1)
    items = _to_wire(session, settings, rows[: asked.limit])
    more = len(rows) > asked.limit
    return schemas.Page[schemas_uploads.UploadSet](
        items=items, next_cursor=str(items[-1].id) if more else None
    )


def _set(session: Session, set_id: UUID, *, lock: bool = False) -> UploadSet:
    row = repo.get_set(session, set_id, lock=lock)
    if row is None:
        raise NotFound("no such upload")
    return row


def get(session: Session, settings: Settings, set_id: UUID) -> schemas_uploads.UploadSet:
    return _to_wire(session, settings, [_set(session, set_id)])[0]


def files(
    session: Session, settings: Settings, set_id: UUID, asked: schemas_uploads.UploadFileQuery
) -> schemas.Page[schemas_uploads.UploadFile]:
    of_set = _set(session, set_id)
    rows = repo.files(session, of_set.id, asked.status, asked.cursor, asked.limit + 1)
    items = [
        schemas_uploads.UploadFile(
            id=row.public_id,
            name=row.original,
            path=f"{of_set.folder}/{row.path}",
            bytes=row.bytes,
            received=(
                received(settings, row.public_id) if row.status == repo.RECEIVING else row.bytes
            ),
            modified_ms=row.modified_ms,
            status=row.status,
            note=row.note,
            url=f"/api{TRANSFERS}/{row.public_id.hex}",
        )
        for row in rows[: asked.limit]
    ]
    more = len(rows) > asked.limit
    return schemas.Page[schemas_uploads.UploadFile](
        items=items, next_cursor=str(items[-1].id) if more else None
    )


def remove_parts(settings: Settings, file_id: UUID) -> None:
    for path in (part(settings, file_id), info(settings, file_id)):
        path.unlink(missing_ok=True)


def remove_file(session: Session, settings: Settings, file_id: UUID) -> None:
    """Takes back a file that is not wanted, or that was refused."""
    row = repo.lock_file(session, file_id)
    if row is None:
        raise NotFound("no such file")
    if row.status == repo.CHECKING:
        raise Conflict("it is being checked: try again in a moment")
    folder, path = row.set.folder, row.path
    if row.status == repo.READY and repo.in_use(session, folder):
        raise Conflict(IN_USE)
    ready = row.status == repo.READY
    repo.remove_file(session, row)
    session.commit()
    remove_parts(settings, file_id)
    if ready:
        (settings.upload_dir / folder / path).unlink(missing_ok=True)


IN_USE = (
    "a job, a preview or a blind round still needs it: wait until it is done, or cancel it first"
)


def delete_folder(folder: Path) -> None:
    if folder.is_dir():
        shutil.rmtree(
            folder, onexc=lambda _, where, error: LOG.warning("kept %s: %s", where, error)
        )


def remove(session: Session, settings: Settings, set_id: UUID, *, results: bool) -> None:
    """The files that were uploaded; with results also what was made of them, and its place in the history."""
    row = _set(session, set_id, lock=True)
    if repo.in_use(session, row.folder):
        raise Conflict(IN_USE)
    forget(session, settings, row, results=results)


def forget(session: Session, settings: Settings, row: UploadSet, *, results: bool = False) -> None:
    """Commits. What a crash leaves on the disk is found by the clean-up (worker/uploads.py)."""
    folder, file_ids = row.folder, repo.file_ids(session, row.id)
    if results:
        repo.remove_jobs(session, folder)
    repo.remove_set(session, row.id)
    session.commit()
    for file_id in file_ids:
        remove_parts(settings, file_id)
    delete_folder(settings.upload_dir / folder)
    if results:
        delete_folder(settings.output_dir / UPLOADS / folder)


def used_until(session: Session, row: UploadSet) -> datetime:
    """The last use of a set, as far as the database tells."""
    return max(
        aware(time) for time in (row.last_used_at, repo.last_used(session, row.folder)) if time
    )
