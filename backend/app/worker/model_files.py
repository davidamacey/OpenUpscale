"""Download, check and remove the files of the models. Only the downloader runs this: nobody else may write the
model store, which other programs may share.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from datetime import datetime
from pathlib import Path

from app.models import ModelFile, utcnow
from app.repositories import model_files as repo
from app.services import engines, weights
from app.services.model_files import in_use
from app.worker import process
from app.worker.context import Context
from app.worker.lease import closed_on_error, stored, tried

LOG = logging.getLogger("openupscale.model_files")
DOWNLOAD_TIMEOUT_S = 4 * 3600
# Left free on the disk of the store after a download.
SPARE_BYTES = 500_000_000
UNEXPECTED = "stopped by an unexpected error, the reason is in the downloader's log"


def run_waiting(context: Context) -> None:
    """Everything that is asked for, one file after the other."""
    while row := stored(context, lambda s: repo.claim_next(s, utcnow())):
        name = row.name
        with closed_on_error(lambda name=name: _close(context, name, "failed", note=UNEXPECTED)):
            item = weights.manifest(context.settings).get(name)
            if item is None:
                _close(context, name, "failed", note="it is not in the list of models any more")
                continue
            try:
                {"download": _download, "check": _check, "remove": _remove}[row.task](
                    context, row, item
                )
            except OSError as error:
                LOG.exception("%s of %s", row.task, name)
                _close(context, name, "failed", note=f"the model store: {error.strerror or error}")


def _close(context: Context, name: str, status: str, **values: str | int | bool | None) -> None:
    values = {"note": None, "task": None, "heartbeat_at": None} | values
    stored(context, lambda s: repo.update_file(s, name, status=status, **values))


def _seen(context: Context, item: weights.Weights) -> dict[str, int | None]:
    size, mtime_ns = weights.on_disk(context.settings, item) or (None, None)
    return {"size_bytes": size, "mtime_ns": mtime_ns}


def _part(context: Context, item: weights.Weights) -> Path:
    return context.settings.model_store_dir / f"{item.file}.part"


def _length(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _download(context: Context, row: ModelFile, item: weights.Weights) -> None:
    settings, part = context.settings, _part(context, item)
    needed = item.size_bytes - _length(part) + SPARE_BYTES
    free = shutil.disk_usage(settings.model_store_dir).free
    if free < needed:
        why = f"not enough space in the model store: {needed / 1e9:.1f} GB are needed, {free / 1e9:.1f} GB are free"
        _close(context, item.name, "failed", note=why, **_seen(context, item))
        return
    before = weights.on_disk(settings, item)

    def progress(_log: str) -> None:
        # Called every few seconds while the script runs, so it is the heartbeat too.
        values = {"bytes_done": _length(part), "heartbeat_at": utcnow()}
        tried(context, lambda s: repo.update_file(s, item.name, **values), otherwise=None)

    done = process.run(
        [str(settings.repo_root / "scripts" / "fetch_models.sh"), item.name],
        timeout_s=DOWNLOAD_TIMEOUT_S,
        env={"MODEL_STORE_DIR": str(settings.model_store_dir)},
        on_log=progress,
    )
    seen = _seen(context, item)
    if done.ok and seen["size_bytes"] is not None:
        # The script has checked it. One that was there before is not this app's to remove later.
        managed = row.managed or before is None
        _close(context, item.name, "ready", managed=managed, **seen)
        return
    LOG.warning("%s was not downloaded:\n%s", item.name, done.log)
    failed = [line for line in done.log.splitlines() if line.startswith("FAIL ")]
    said = (failed or done.log.splitlines() or ["no reason was given"])[-1]
    _close(context, item.name, "failed", note=said.removeprefix(f"FAIL {item.name}: "), **seen)


def _right(context: Context, item: weights.Weights) -> bool:
    with (context.settings.model_store_dir / item.file).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == item.sha256


def _check(
    context: Context, _row: ModelFile, item: weights.Weights, note: str | None = None
) -> None:
    # Looked at first: a file that changes meanwhile then differs from the note, and is checked again.
    seen = _seen(context, item)
    if seen["size_bytes"] is None:
        _close(context, item.name, "absent", managed=False, **seen)
        return
    _close(context, item.name, "ready" if _right(context, item) else "damaged", note=note, **seen)


def _why_kept(context: Context, row: ModelFile, item: weights.Weights) -> str | None:
    store = context.settings.model_store_dir
    path = store / item.file
    if path.is_symlink() or path.resolve().parent != store.resolve():
        return "it is a link to a file elsewhere"
    if not row.managed or weights.on_disk(context.settings, item) != (row.size_bytes, row.mtime_ns):
        return "it is not the file that this app downloaded"
    users = [e.id for e in engines.catalogue().values() if item.name in e.weights]
    whys = stored(context, lambda s: [in_use(s, engine) for engine in users])
    return next(filter(None, whys), None)


def _remove(context: Context, row: ModelFile, item: weights.Weights) -> None:
    if why := _why_kept(context, row, item):
        _check(context, row, item, note=f"Not removed: {why}.")
        return
    (context.settings.model_store_dir / item.file).unlink()
    _part(context, item).unlink(missing_ok=True)
    _close(context, item.name, "absent", managed=False, **_seen(context, item))


def look(context: Context, stale_before: datetime) -> bool:
    """Take up what was interrupted, and compare the store with what is known. True when there is work."""
    settings = context.settings
    with context.sessions.begin() as session:
        repo.requeue_stale(session, stale_before)
    with context.sessions.begin() as session:
        rows = repo.listing(session)
        for item in weights.in_groups(
            settings, *weights.wanted_groups(settings), weights.PHOTO_TRIAL
        ):
            row, found = rows.get(item.name), weights.on_disk(settings, item)
            if row and row.status in repo.BUSY:
                continue
            if found is None:
                if row and row.status in ("ready", "damaged"):
                    row.status, row.managed, row.note = "absent", False, None
            elif row is None:
                repo.add(session, ModelFile(name=item.name, status="queued", task="check"))
            elif found != (row.size_bytes, row.mtime_ns):
                # Whoever changed it, it was not this app.
                row.status, row.task, row.managed, row.note = "queued", "check", False, None
        session.flush()
        return any(row.status == "queued" for row in repo.listing(session).values())
