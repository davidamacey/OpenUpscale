"""Uploads: the sets, and the tus protocol that brings their files.

https://tus.io/protocols/resumable-upload  tuspyserver has the routes of the protocol. What it is given here, and the
bounds around it, are the only places that know it: tusd, the reference server, could take its place.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import PurePath
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool
from tuspyserver import create_tus_router
from tuspyserver.storage.local import LocalFileStorage

from app import schemas, schemas_uploads
from app.api.deps import Config, Db, SignIn
from app.api.errors import Error
from app.config import Settings
from app.services import uploads

router = APIRouter(prefix="/uploads", tags=["uploads"])
TOO_LARGE = {413: {"model": Error}}
# Requests with a part, of all browsers together: each holds its part in memory (tuspyserver's storage).
MAX_TRANSFERS = 16
TRANSFER_ID = re.compile(r"[0-9a-f]{32}")
# The server's own clock; the clean-up (worker/uploads.py) removes a file that stopped arriving long before.
TRANSFER_DAYS = 30


@router.get("/limits")
def upload_limits(db: Db, settings: Config, household: SignIn) -> schemas_uploads.UploadLimits:
    open_to_all = household is None and settings.gate_secret_file is None
    return uploads.limits(db, settings, open_to_all=open_to_all)


@router.get("")
def list_uploads(
    db: Db, settings: Config, query: Annotated[schemas_uploads.UploadQuery, Query()]
) -> schemas.Page[schemas_uploads.UploadSet]:
    return uploads.page(db, settings, query)


@router.post("", responses=TOO_LARGE)
def create_upload(
    request: schemas_uploads.UploadRequest, db: Db, settings: Config
) -> schemas_uploads.UploadSet:
    return uploads.create(db, settings, request)


@router.delete("/files/{file_id}", status_code=204)
def delete_uploaded_file(file_id: UUID, db: Db, settings: Config) -> None:
    """Also ends a transfer, as the protocol has it."""
    uploads.remove_file(db, settings, file_id)


@router.get("/{set_id}")
def get_upload(set_id: UUID, db: Db, settings: Config) -> schemas_uploads.UploadSet:
    return uploads.get(db, settings, set_id)


@router.get("/{set_id}/files")
def list_uploaded_files(
    set_id: UUID,
    db: Db,
    settings: Config,
    query: Annotated[schemas_uploads.UploadFileQuery, Query()],
) -> schemas.Page[schemas_uploads.UploadFile]:
    return uploads.files(db, settings, set_id, query)


@router.delete("/{set_id}", status_code=204)
def delete_upload(
    set_id: UUID,
    db: Db,
    settings: Config,
    results: Annotated[bool, Query(description="also what was made of its files")] = False,
) -> None:
    uploads.remove(db, settings, set_id, results=results)


class _Storage(LocalFileStorage):
    """Writes in a thread and not on the event loop, unlike the default of tuspyserver."""

    async def exists(self, uid: str) -> bool:
        """Also when the finished file has been moved away: a sender that missed the last answer asks again, and must
        not send all of it a second time."""
        return await run_in_threadpool(os.path.exists, self._info_path(uid))


class _Bounds:
    """What the protocol allows and we do not, and how much may come in at the same time."""

    def __init__(self) -> None:
        # Of this process, to spare its memory. The order of the parts is kept by the storage's lock and offsets.
        self._arriving: set[str] = set()

    async def __call__(self, request: Request, response: Response) -> AsyncIterator[None]:
        headers = request.headers
        if "x-http-method-override" in headers:
            raise HTTPException(400, "the method cannot be replaced")
        transfer = request.path_params.get("uuid")
        if transfer is not None and not TRANSFER_ID.fullmatch(transfer):
            raise HTTPException(404, "no such file")
        if request.method == "POST":
            _check_creation(request)
        if request.method == "PATCH" and transfer:
            self._begin(transfer, headers.get("content-length"))
            try:
                yield
            finally:
                self._arriving.discard(transfer)
        else:
            yield
        if location := response.headers.get("location"):
            # Without the server's name, which it can only guess behind a proxy.
            response.headers["location"] = urlsplit(location).path
        if "tus-extension" in response.headers:
            response.headers["tus-extension"] = "creation,expiration,termination"

    def _begin(self, transfer: str, length: str | None) -> None:
        if length is None:
            raise HTTPException(411, "the length of the part is missing")
        if int(length) > uploads.MAX_PART_BYTES:
            raise HTTPException(413, f"a part may have {uploads.MAX_PART_BYTES >> 20} MB")
        if transfer in self._arriving:
            raise HTTPException(423, "a part of this file is still arriving")
        if len(self._arriving) >= MAX_TRANSFERS:
            raise HTTPException(503, "many files are arriving, try again", {"Retry-After": "2"})
        self._arriving.add(transfer)


def _check_creation(request: Request) -> None:
    headers = request.headers
    if headers.get("content-length", "0") != "0" or "transfer-encoding" in headers:
        raise HTTPException(400, "a file is announced before it is sent")
    if "upload-concat" in headers or "upload-defer-length" in headers:
        raise HTTPException(400, "a file is sent as one, with its size told first")
    if not headers.get("upload-length", "").isdecimal():
        raise HTTPException(400, "the size of the file is missing")


Metadata = dict[str, str]


def _number(text: str) -> int:
    """Of milliseconds; what is not one is only not recognised later."""
    return int(text) if text.isascii() and text.isdecimal() and len(text) < 16 else 0


def _asked(metadata: Metadata, size: int) -> uploads.Asked:
    name = metadata.get("path") or metadata.get("filename") or ""
    if not name or len(name) > 4096 or "\0" in name:
        raise HTTPException(400, "the file has no usable name")
    if not (metadata.get("filename") and metadata.get("filetype")):
        # Without them the protocol's own routes would not let the transfer go on after a break.
        raise HTTPException(400, "the file needs a filename and a filetype")
    try:
        set_id = UUID(metadata.get("set", ""))
    except ValueError:
        raise HTTPException(400, "the file does not say to which upload it belongs") from None
    return uploads.Asked(set_id, name, size, _number(metadata.get("modified", "")))


def _booking(request: Request) -> Callable[[Metadata, dict], Awaitable[None]]:
    state = request.app.state

    def book(asked: uploads.Asked) -> UUID:
        with state.sessions() as session:
            return uploads.book(session, state.settings, asked)

    async def before(metadata: Metadata, sent: dict) -> None:
        request.state.file_id = await run_in_threadpool(book, _asked(metadata, sent["size"]))

    return before


def _place(request: Request) -> Callable[[Metadata], dict[str, str]]:
    """A new transfer has the id of its row."""

    def place(_metadata: Metadata) -> dict[str, str]:
        booked = getattr(request.state, "file_id", None)
        return {"uid": booked.hex} if booked else {}

    return place


def _finish(request: Request) -> Callable[[str, Metadata], Awaitable[None]]:
    state = request.app.state

    def store(file_id: UUID) -> None:
        with state.sessions() as session:
            uploads.arrived(session, state.dispatcher, file_id)

    async def after(path: str, _metadata: Metadata) -> None:
        await run_in_threadpool(store, UUID(PurePath(path).name))

    return after


def transfers(settings: Settings) -> APIRouter:
    """The routes of the protocol. They speak in headers, so they are not in the contract."""
    made = create_tus_router(
        prefix=uploads.TRANSFERS,
        max_size=settings.upload_max_total_gb * uploads.GB,
        days_to_keep=TRANSFER_DAYS,
        storage=_Storage(str(uploads.incoming(settings))),
        pre_create_dep=_booking,
        file_dep=_place,
        upload_complete_dep=_finish,
    )
    bounded = APIRouter(dependencies=[Depends(_Bounds(), scope="function")])
    bounded.include_router(made, include_in_schema=False)
    return bounded
