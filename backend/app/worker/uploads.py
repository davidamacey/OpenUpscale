"""Look at what was uploaded and put it where it is used, and delete what nobody needs any more. The downloader runs
this: it is the only worker that may write the upload folder.

The content of a file decides what it is, not its name. Only its header is read, by another program.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import UploadFile, utcnow
from app.repositories import uploads as repo
from app.services import photo_files, probe, uploads
from app.services.errors import Invalid, Unavailable
from app.services.wire import aware
from app.worker.context import Context
from app.worker.lease import closed_on_error, stored
from photos import formats

LOG = logging.getLogger("openupscale.uploads")
# Photos that one program looks at.
AT_ONCE = 50
# Since its last part.
UNFINISHED_KEPT_FOR = timedelta(days=1)
# Of a folder that no set has: the database may be one that is being restored.
UNKNOWN_KEPT_FOR = timedelta(days=7)
FOLDER = re.compile(r"\d{4}-\d\d-\d\d_[0-9a-f]{8}")
PART = re.compile(r"([0-9a-f]{32})(?:\.info(?:\.tmp)?)?")
# How videos are stored. Not in it: lists of other files (HLS, concat, DASH), by which an upload could show any file of
# this machine, and single pictures. https://ffmpeg.org/ffmpeg-formats.html#Format-Options
VIDEO_FORMATS = "matroska,mov,avi,mpeg,mpegts,mpegvideo,m4v,asf,flv,dv,h264,hevc"
LOST = "it did not arrive in full: send it again"


def run_waiting(context: Context) -> None:
    while rows := stored(context, lambda s: repo.claim_checks(s, utcnow(), AT_ONCE)):
        try:
            _check(context, rows)
        except Unavailable as error:
            # Nothing is wrong with the files. The sweep asks for them again.
            LOG.warning("uploads are checked later: %s", error)
            stored(context, lambda s, keys=[row.id for row in rows]: repo.release(s, keys))
            return


def _check(context: Context, rows: list[UploadFile]) -> None:
    left = {row.id: row for row in rows}

    def refuse_the_rest() -> None:
        for row in left.values():
            _refuse(context, row, "it could not be checked")

    photo = rows[0].set.media == "photo"
    verdicts = (_photos if photo else _videos)(context, rows)
    with closed_on_error(refuse_the_rest):
        for row, verdict in verdicts:
            if verdict is None:
                stored(context, lambda s, key=row.id: repo.release(s, [key]))
            elif verdict.refused:
                _refuse(context, row, verdict.refused)
            else:
                _publish(context, row, verdict.suffix)
            del left[row.id]


@dataclass(frozen=True)
class _Verdict:
    """Why it is not taken, or the ending that its content asks for."""

    refused: str = ""
    suffix: str | None = None


def _suffix(row: UploadFile, format_: str) -> str:
    named = PurePosixPath(row.path).suffix
    its = formats.EXTENSIONS[format_]
    return named if named.lower() in its else its[0]


def _photos(context: Context, rows: list[UploadFile]) -> list[tuple[UploadFile, _Verdict | None]]:
    """What to do with each photo; None: look again later."""
    parts = {row.id: uploads.part(context.settings, row.public_id) for row in rows}
    there = [row for row in rows if parts[row.id].is_file()]
    found = (
        photo_files.facts_of(context.settings, [parts[row.id] for row in there]) if there else []
    )
    if there and not found:
        # Nothing else was looked at in all that time.
        found = ["reading it takes too long"]
    said = dict(zip((row.id for row in there), found, strict=False))

    def of(row: UploadFile) -> _Verdict | None:
        if not parts[row.id].is_file():
            return _moved(context, row)
        facts = said.get(row.id)
        if facts is None:
            return None
        if isinstance(facts, str):
            return _Verdict(refused=facts)
        return _Verdict(suffix=_suffix(row, facts.format))

    return [(row, of(row)) for row in rows]


def _videos(context: Context, rows: list[UploadFile]) -> Iterator[tuple[UploadFile, _Verdict]]:
    for row in rows:
        file = uploads.part(context.settings, row.public_id)
        yield row, _video(file) if file.is_file() else _moved(context, row)


def _video(file: Path) -> _Verdict:
    try:
        info = probe.media_info(file, formats=VIDEO_FORMATS)
    except Invalid:
        return _Verdict(refused="it is not a video that can be read")
    if not (info.width and info.height):
        return _Verdict(refused="its picture has no size")
    return _Verdict()


def _place(context: Context, row: UploadFile, path: str) -> Path:
    return context.settings.upload_dir / row.set.folder / path


def _moved(context: Context, row: UploadFile) -> _Verdict:
    """It was put into its place already, and the answer to that was lost."""
    there = _place(context, row, row.path).is_file()
    return _Verdict() if there else _Verdict(refused=LOST)


def _publish(context: Context, row: UploadFile, suffix: str | None) -> None:
    """Its name is settled first, so that this can be done twice."""

    def name(session: Session) -> str | None:
        file = repo.lock_file(session, row.public_id)
        if file is None:
            return None
        wanted = PurePosixPath(file.path)
        if suffix is not None and wanted.suffix != suffix:
            renamed = (
                wanted.with_suffix(suffix)
                if wanted.suffix
                else wanted.with_name(wanted.name + suffix)
            )
            file.path = uploads.free_path(session, file.set_id, renamed)
        return file.path

    path = stored(context, name)
    part = uploads.part(context.settings, row.public_id)
    if path is None:
        # Deleted meanwhile.
        uploads.remove_parts(context.settings, row.public_id)
        return
    if part.is_file():
        place = _place(context, row, path)
        try:
            place.parent.mkdir(parents=True, exist_ok=True)
            os.replace(part, place)
        except OSError as error:
            LOG.warning("%s could not be stored: %s", row.public_id, error)
            _refuse(context, row, "it could not be stored under its name")
            return
    _close(context, row, repo.READY)


def _refuse(context: Context, row: UploadFile, why: str) -> None:
    uploads.part(context.settings, row.public_id).unlink(missing_ok=True)
    _close(context, row, repo.REFUSED, why)


def _close(context: Context, row: UploadFile, status: str, note: str | None = None) -> None:
    def close(session: Session) -> None:
        file = repo.lock_file(session, row.public_id)
        if file is None or file.status != repo.CHECKING:
            return
        file.status, file.note, file.heartbeat_at = status, note, None
        if status == repo.REFUSED:
            repo.unbook(session, file.set_id, file.bytes)

    stored(context, close)


def look(context: Context, stale_before: datetime) -> bool:
    """Whether files are to be checked: also those whose last answer the api could not store."""
    with context.sessions.begin() as session:
        repo.requeue_stale(session, stale_before)
        for file_id, size, _ in repo.receiving(session):
            if uploads.received(context.settings, file_id) == size:
                repo.arrived(session, file_id)
        return repo.any_to_check(session)


def clean(context: Context, now: datetime) -> None:
    if not context.settings.upload_dir.is_dir():
        return
    _clean_unfinished(context, now)
    _clean_unused(context, now)
    _clean_unknown(context, now)


def _changed(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=utcnow().tzinfo)
    except OSError:
        return None


def _clean_unfinished(context: Context, now: datetime) -> None:
    with context.sessions() as session:
        waiting = repo.receiving(session)
    for file_id, _, created_at in waiting:
        last = _changed(uploads.info(context.settings, file_id)) or aware(created_at)
        if now - last <= UNFINISHED_KEPT_FOR:
            continue
        with context.sessions.begin() as session:
            row = repo.lock_file(session, file_id)
            if row is None or row.status != repo.RECEIVING:
                continue
            repo.remove_file(session, row)
        uploads.remove_parts(context.settings, file_id)


def _clean_unused(context: Context, now: datetime) -> None:
    kept = timedelta(days=context.settings.upload_keep_days)
    with context.sessions() as session:
        old = repo.unused_since(session, now - UNFINISHED_KEPT_FOR)
        for row in old:
            if not row.files:
                uploads.forget(session, context.settings, row)
                continue
            if now - aware(row.last_used_at) <= kept:
                continue
            row.last_used_at = (
                now if repo.in_use(session, row.folder) else uploads.used_until(session, row)
            )
            if now - aware(row.last_used_at) > kept:
                LOG.info("deleting the upload %s, which nobody used for %s", row.folder, kept)
                uploads.forget(session, context.settings, row)
            else:
                session.commit()


def _clean_unknown(context: Context, now: datetime) -> None:
    """What a crash left, and the notes of transfers that are over."""
    root = context.settings.upload_dir
    parts: dict[UUID, list[Path]] = {}
    for path in uploads.incoming(context.settings).glob("*"):
        changed = _changed(path)
        if (match := PART.fullmatch(path.name)) and changed and now - changed > UNFINISHED_KEPT_FOR:
            parts.setdefault(UUID(match[1]), []).append(path)
    with context.sessions() as session:
        alive = {file_id for file_id, *_ in repo.receiving(session)}
        folders = repo.folders(session)
        known = repo.known(session, list(parts)) if parts else set()
    for file_id, paths in parts.items():
        if file_id in alive:
            continue
        for path in paths:
            # The bytes of a file that waits for its check stay.
            if path.suffix or file_id not in known:
                path.unlink(missing_ok=True)
    for path in root.iterdir():
        changed = _changed(path)
        ours = FOLDER.fullmatch(path.name) and path.is_dir() and not path.is_symlink()
        # An empty database is a new or a wrong one, and says nothing about these folders.
        if (
            ours
            and folders
            and path.name not in folders
            and changed
            and now - changed > UNKNOWN_KEPT_FOR
        ):
            LOG.info("deleting %s, which belongs to no upload", path)
            uploads.delete_folder(path)
