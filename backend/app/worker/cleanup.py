"""Delete what rounds and previews no longer need from the work folder.

The excerpt and the lossless masters go once the round is rendered and no grade is waiting; the review copies
stay. A failed or cancelled round shows no video, so its whole folder goes. So does a folder without a row.

Previews are kept for a week, and the newest for as long as they fit.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from app.repositories import previews, rounds
from app.services.wire import aware
from app.worker.context import Context
from app.worker.lease import EXPIRES_AFTER

LOG = logging.getLogger("openupscale.cleanup")
# A folder without a row may belong to a database that is being restored.
UNKNOWN_KEPT_FOR = timedelta(days=7)
BATCH = 500
PREVIEWS_KEPT_FOR = timedelta(days=7)
PREVIEWS_MAX_BYTES = 20_000_000_000


def _folders(parent: Path) -> dict[UUID, Path]:
    """Real folders named as rounds and previews are. Anything else is not ours to delete."""
    found = {}
    if parent.is_dir():
        for path in parent.iterdir():
            try:
                round_id = UUID(path.name)
            except ValueError:
                continue
            if str(round_id) == path.name and path.is_dir() and not path.is_symlink():
                found[round_id] = path
    return found


def _delete(path: Path) -> None:
    LOG.info("deleting %s", path)
    shutil.rmtree(path, onexc=lambda _, where, error: LOG.warning("kept %s: %s", where, error))


def _is_old(path: Path, now: datetime) -> bool:
    return now.timestamp() - path.stat().st_mtime > UNKNOWN_KEPT_FOR.total_seconds()


def _clean_round(folder: Path, status: str, grade_status: str) -> None:
    if status in ("failed", "cancelled"):
        _delete(folder)
    elif status in ("ready", "scored") and grade_status not in ("queued", "running"):
        # The review copies are files; every folder beside them holds intermediate work.
        for path in folder.iterdir():
            if path.is_dir() and not path.is_symlink():
                _delete(path)


def _size(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def _clean_previews(context: Context, now: datetime) -> None:
    folders = _folders(context.settings.work_dir / "previews")
    room, gone = PREVIEWS_MAX_BYTES, []
    with context.sessions.begin() as session:
        rows = previews.newest_first(session)
        for preview_id, status, created_at in rows:
            if status in previews.LIVE:
                continue
            folder = folders.get(preview_id)
            room -= _size(folder) if folder else 0
            if room < 0 or now - aware(created_at) > PREVIEWS_KEPT_FOR:
                gone.append(preview_id)
        for first in range(0, len(gone), BATCH):
            previews.remove(session, gone[first : first + BATCH])
    known = {preview_id for preview_id, *_ in rows}
    for preview_id, folder in folders.items():
        if preview_id in gone or (preview_id not in known and _is_old(folder, now)):
            _delete(folder)


def clean(context: Context, now: datetime) -> None:
    _clean_previews(context, now)
    _clean_rounds(context, now)


def _clean_rounds(context: Context, now: datetime) -> None:
    folders = _folders(context.settings.work_dir / "rounds")
    names = list(folders)
    states: dict[UUID, tuple] = {}
    with context.sessions() as session:
        for first in range(0, len(names), BATCH):
            states |= rounds.states(session, names[first : first + BATCH])
        # An empty database is a new or a wrong one, and says nothing about these folders.
        has_rounds = rounds.any_exist(session)
    for round_id, folder in folders.items():
        if round_id not in states:
            if has_rounds and _is_old(folder, now):
                _delete(folder)
            continue
        status, grade_status, *heartbeats = states[round_id]
        # A cancelled round is still being stopped while its heartbeat is fresh.
        if all(beat is None or now - aware(beat) > EXPIRES_AFTER for beat in heartbeats):
            _clean_round(folder, status, grade_status)
