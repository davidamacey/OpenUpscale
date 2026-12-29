"""Finished files, to save them where the browser is."""

from __future__ import annotations

import threading
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import FileResponse, StreamingResponse
from starlette.types import Receive, Scope, Send

from app import schemas_uploads
from app.api.deps import Config, Db
from app.services import downloads
from app.services.errors import Unavailable

router = APIRouter(tags=["downloads"])
FILE = {
    200: {"content": {"application/octet-stream": {}}},
    206: {"content": {"application/octet-stream": {}}},
}
ZIP = {200: {"content": {"application/zip": {}}}}
# Each reads the disk as fast as its browser takes it, and holds a thread while it reads.
_ARCHIVES = threading.BoundedSemaphore(2)
BUSY = "two batches are being downloaded already: wait until one of them is finished"


class _ArchiveResponse(StreamingResponse):
    """Gives its place back however the sending ends."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            _ARCHIVES.release()


@router.get("/jobs/{job_id}/file", response_class=FileResponse, responses=FILE)
def download_job(job_id: UUID, db: Db, settings: Config) -> FileResponse:
    file = downloads.file_of_job(db, settings, job_id)
    return FileResponse(file, filename=file.name, headers={"Cache-Control": "private, no-cache"})


@router.get("/batches/{batch_id}/files")
def get_batch_files(batch_id: UUID, db: Db, settings: Config) -> schemas_uploads.BatchFiles:
    """What the archive would hold. Asked first, because a browser cannot show why a download failed."""
    found = downloads.of_batch(db, settings, batch_id)
    if not _ARCHIVES.acquire(blocking=False):
        raise Unavailable(BUSY)
    _ARCHIVES.release()
    return found


@router.get("/batches/{batch_id}/archive", response_class=StreamingResponse, responses=ZIP)
def download_batch(batch_id: UUID, db: Db, settings: Config) -> StreamingResponse:
    if not _ARCHIVES.acquire(blocking=False):
        raise Unavailable(BUSY)
    try:
        made = downloads.archive(db, settings, batch_id)
        headers = {
            "Content-Length": str(made.size),
            "Content-Disposition": f"attachment; filename*=utf-8''{quote(made.name)}",
            "Cache-Control": "no-store",
        }
        return _ArchiveResponse(made.content, media_type="application/zip", headers=headers)
    except BaseException:
        _ARCHIVES.release()
        raise
