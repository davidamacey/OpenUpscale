"""The HTTP contract. The backend serves these; the frontend's types are generated from them."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

SourceKind = Literal[
    "live-action", "film", "interlaced", "black-and-white", "animation", "home-video"
]
Motion = Literal["auto", "progressive", "ivtc", "match", "bob"]
Height = Literal[480, 720, 1080, 2160]
TaskStatus = Literal["idle", "queued", "running", "done", "failed"]
RoundStatus = Literal["rendering", "ready", "scored", "failed"]
JobStatus = Literal["queued", "running", "done", "failed", "cancelled"]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class Gpu(BaseModel):
    index: int
    name: str
    memory_used_mb: int
    memory_total_mb: int


class Folder(BaseModel):
    name: str
    path: str
    writable: bool
    free_gb: float


class System(BaseModel):
    gpus: list[Gpu]
    folders: list[Folder]
    worker_online: bool
    plex: Literal["off", "connected", "error"]


class Task(BaseModel):
    """A background action with a log: engine download or GPU smoke test."""

    status: TaskStatus
    log: str = ""


class Engine(BaseModel):
    id: str
    name: str
    description: str
    licence: str
    installed: bool


class MediaEntry(BaseModel):
    name: str
    path: str
    is_dir: bool
    size_bytes: int
    thumb_url: str | None = None
    title: str | None = None
    subtitle: str | None = Field(default=None, description="for example S7 E3, or the year")
    summary: str | None = None
    poster: bool = Field(default=False, description="upright picture (2:3) instead of 16:9")


class MediaInfo(BaseModel):
    width: int
    height: int
    sample_aspect_ratio: str
    duration_s: float
    video_codec: str
    frame_rate: str
    audio_codecs: list[str]


class ClipRequest(BaseModel):
    root: str
    path: str
    start_s: float = Field(ge=0)
    seconds: int = Field(default=20, ge=2, le=60)


class RoundRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source_kind: SourceKind
    held_out: bool = False
    height: Height = 1080
    motion: Motion = "auto"
    clips: list[ClipRequest] = Field(min_length=1, max_length=8)
    engines: list[str] = Field(min_length=2, max_length=6)


class Output(BaseModel):
    """One engine's version of one clip. `engine` stays null until the round is scored."""

    id: UUID
    label: str
    status: JobStatus
    video_url: str | None = None
    engine: str | None = None
    rank: int | None = None
    severe: bool | None = None
    note: str | None = None


class Clip(BaseModel):
    id: UUID
    source: str
    start_s: float
    seconds: int
    frame_rate: float = Field(
        description="frames per second of the review copies; 0 until the clip has been cut"
    )
    outputs: list[Output]


class RoundSummary(BaseModel):
    id: UUID
    name: str
    source_kind: SourceKind
    held_out: bool
    status: RoundStatus
    created_at: datetime


class Round(RoundSummary):
    height: Height
    motion: Motion
    clips: list[Clip]


class Score(BaseModel):
    output_id: UUID
    rank: int = Field(ge=1, le=6, description="1 is best; ties share a number")
    severe: bool = False
    note: str = Field(default="", max_length=500)


class Scores(BaseModel):
    """Every output of the round, once. Saving reveals the engine names."""

    scores: list[Score]


class Result(BaseModel):
    """How an engine did for one kind of source, over scored rounds."""

    source_kind: SourceKind
    engine: str
    clips: int
    wins: int
    held_out_clips: int
    held_out_wins: int
    severe: int
    passes: bool = Field(
        description="at least six of eight held-out clips won and no severe defect"
    )


class ProfileRequest(BaseModel):
    engine: str
    round_id: UUID | None = None


class Profile(ProfileRequest):
    source_kind: SourceKind


class JobRequest(BaseModel):
    root: str
    path: str = Field(description="a video file, or a folder to queue every video in it")
    engine: str
    height: Height = 1080
    motion: Motion = "auto"


class Job(BaseModel):
    id: UUID
    source: str
    engine: str
    height: Height
    status: JobStatus
    output: str | None = None
    log: str = ""
    created_at: datetime
