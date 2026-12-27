"""Have a video measured (worker/source_scan.py), and tell what that suggests."""

from __future__ import annotations

import logging
from pathlib import PurePosixPath

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import Settings
from app.models import MediaScan
from app.repositories import scans as repo
from app.services import media, suggestions
from app.services.dispatch import Dispatcher
from app.services.errors import Conflict, Unavailable

LOG = logging.getLogger("openupscale.scans")
FAILED = "the video could not be read, the reason is in the downloader's log"


def _on_disk(settings: Settings, root: str, path: str) -> dict:
    """What the row of the file must say."""
    found = media.resolve_video(settings, root, path).stat()
    return {"size_bytes": found.st_size, "mtime_ns": found.st_mtime_ns}


def _is_of(row: MediaScan, file: dict) -> bool:
    return (row.size_bytes, row.mtime_ns) == (file["size_bytes"], file["mtime_ns"])


def _to_wire(row: MediaScan) -> schemas.MediaScan:
    return schemas.MediaScan(
        status=row.status,
        note=FAILED if row.status == "failed" else None,
        suggestion=suggestions.suggest(row.root, row.found) if row.found else None,
    )


def get(session: Session, settings: Settings, root: str, path: str) -> schemas.MediaScan:
    file = _on_disk(settings, root, path)
    row = repo.get(session, root, PurePosixPath(path).as_posix())
    if row is None or not _is_of(row, file):
        return schemas.MediaScan(status="idle")
    return _to_wire(row)


def start(
    session: Session, settings: Settings, dispatcher: Dispatcher, request: schemas.ScanRequest
) -> schemas.MediaScan:
    """Nothing to do for a file that is known or being measured already."""
    file = _on_disk(settings, request.root, request.path)
    path = PurePosixPath(request.path).as_posix()
    row = repo.get(session, request.root, path, lock=True)
    if row and _is_of(row, file) and row.status != "failed":
        return _to_wire(row)
    if row is None:
        row = MediaScan(root=request.root, path=path)
        repo.add(session, row)
    row.status, row.found, row.heartbeat_at = "queued", None, None
    row.size_bytes, row.mtime_ns = file["size_bytes"], file["mtime_ns"]
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("the video was asked for at the same moment, try again") from error
    try:
        dispatcher.scans()
    except Unavailable:
        LOG.warning("the worker could not be called; its next sweep finds the video")
    return _to_wire(row)
