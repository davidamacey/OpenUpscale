"""The HTTP contract of uploads and downloads. The bytes of an upload are sent with the tus protocol
(https://tus.io/protocols/resumable-upload), which is not described here."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.schemas import without_nul
from app.schemas_photo_values import Media

MAX_FILES = 5000

UploadStatus = Literal["receiving", "checking", "ready", "refused"]
SetName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=120),
    AfterValidator(without_nul),
]


class UploadLimits(BaseModel):
    enabled: bool
    reason: str | None = Field(description="why nothing can be uploaded now, for people")
    max_total_bytes: int = Field(description="of all uploads together")
    used_bytes: int
    free_bytes: int = Field(description="what can still be uploaded")
    max_photo_bytes: int
    max_files: int = Field(description="in one upload")
    keep_days: int = Field(description="after the last use")
    part_bytes: int = Field(description="how much of a file is sent in one request")
    at_once: int = Field(description="how many files are sent side by side")
    endpoint: str = Field(description="the address of the tus protocol")
    open_to_all: bool = Field(description="no sign-in: whoever opens the page can use the uploads")


class UploadRequest(BaseModel):
    """An upload before its files."""

    media: Media
    name: SetName = Field(default="", description="such as the folder; empty: the date")
    files: int = Field(ge=1, le=MAX_FILES)
    bytes: int = Field(
        ge=1, le=2**62, description="of all of them, to refuse at once what cannot fit"
    )


class UploadQuery(BaseModel):
    media: Media | None = None
    cursor: UUID | None = None
    limit: int = Field(default=25, ge=1, le=100)


class UploadSet(BaseModel):
    """What was uploaded together. Its photos or videos are in a folder, which is used as one of the media folders."""

    id: UUID
    media: Media
    name: str
    root: str
    path: str = Field(description="its folder in that root")
    bytes: int
    receiving: int = Field(description="files that have not arrived in full")
    checking: int
    ready: int
    refused: int
    created_at: datetime
    kept_until: datetime = Field(description="unless it is used before")


class UploadFileQuery(BaseModel):
    status: UploadStatus | None = None
    cursor: UUID | None = None
    limit: int = Field(default=100, ge=1, le=500)


class UploadFile(BaseModel):
    id: UUID
    name: str = Field(description="as the browser named it, with its folders")
    path: str = Field(description="in the root of its set")
    bytes: int
    received: int
    modified_ms: int = Field(description="when it was changed last, as the browser said")
    status: UploadStatus
    note: str | None = Field(description="why it was refused")
    url: str = Field(description="where the rest of it is sent")


class BatchFiles(BaseModel):
    """What can be downloaded of a batch."""

    files: int
    bytes: int
    missing: int = Field(description="finished, but no longer in the output folder")
