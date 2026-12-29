"""The HTTP contract. The backend serves these; the frontend's types are generated from them."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Self, get_args
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, SecretStr, field_validator, model_validator

from app.schemas_photo_values import Area, Media, PhotoKind, PhotoScale, PhotoSettings

MAX_PASSPHRASE_CHARS = 200
MAX_QUERY_CHARS = 200

SourceKind = Literal[
    "live-action", "film", "interlaced", "black-and-white", "animation", "home-video"
]
# A round, a result or a chosen model is of either. No kind is in both lists.
AnyKind = SourceKind | PhotoKind
Motion = Literal["auto", "progressive", "ivtc", "match", "bob"]
Aspect = Literal["source", "4:3", "16:9"]
# In the order in which they run, as in scripts/cleanup.sh.
CleanupStep = Literal["deblock", "denoise", "dehalo", "grain"]
Height = Literal[480, 720, 1080, 2160]
Resolution = Literal["sd", "hd", "uhd"]
Codec = Literal["hevc", "h264", "av1", "av1-cpu"]
Quality = Literal["smaller", "balanced", "best"]
BitDepth = Literal[8, 10]
Container = Literal["mkv", "mp4"]
Audio = Literal["copy", "aac"]
OnExisting = Literal["skip", "keep_both"]
Scope = Literal["path", "season", "show"]
TaskStatus = Literal["idle", "queued", "running", "done", "failed"]
RoundStatus = Literal["rendering", "ready", "scored", "failed", "cancelled"]
JobStatus = Literal["queued", "running", "done", "failed", "cancelled"]
JobStage = Literal["preparing", "repairing", "upscaling", "writing"]
JobView = Literal["now", "waiting", "finished"]
Cost = Literal["light", "medium", "heavy", "extreme"]
ModelState = Literal[
    "built-in",
    "unavailable",
    "missing",
    "waiting",
    "downloading",
    "checking",
    "removing",
    "ready",
    "damaged",
    "failed",
]
GradeStatus = Literal["off", "queued", "running", "done", "failed"]
GradeFlag = Literal["halo", "drift", "invented", "face", "lettering", "flicker"]
GradeMetric = Literal[
    "blockiness",
    "sharpness",
    "arniqa",
    "uvq",
    "halo",
    "source_match",
    "embedding_match",
    "faces",
    "lettering",
    "flicker",
]


def without_nul(value: str) -> str:
    if "\0" in value:
        raise ValueError("must not contain a NUL character")
    return value


def _in_order(steps: list[CleanupStep]) -> list[CleanupStep]:
    """Each once, so that the same choice is always the same list."""
    return [step for step in get_args(CleanupStep) if step in steps]


Cleanup = Annotated[list[CleanupStep], AfterValidator(_in_order)]
# Text that is stored: PostgreSQL cannot hold a NUL character.
StoredText = Annotated[str, AfterValidator(without_nul)]


class OutputSettings(BaseModel):
    """How the finished file is written. The same rules are in scripts/output.sh, for the command line."""

    codec: Codec = "hevc"
    quality: Quality = "balanced"
    bit_depth: BitDepth = 8
    container: Container = "mkv"
    audio: Audio = "copy"

    @model_validator(mode="after")
    def _can_be_played(self) -> Self:
        if self.codec == "h264" and self.bit_depth == 10:
            raise ValueError("H.264 has no 10-bit that common players can show: use HEVC")
        return self


class Choice(BaseModel):
    """One choice of a form, in words."""

    value: str
    label: str
    help: str
    default: bool = False
    supported: bool = True
    reason: str | None = Field(default=None, description="why it cannot be chosen")


class SourceKindChoice(Choice):
    value: SourceKind


class MotionChoice(Choice):
    value: Motion


class AspectChoice(Choice):
    value: Aspect


class CleanupChoice(Choice):
    value: CleanupStep


class HeightChoice(Choice):
    value: Height


class CodecChoice(Choice):
    value: Codec
    bit_depths: list[BitDepth] = []


class QualityChoice(Choice):
    value: Quality


class BitDepthChoice(Choice):
    value: BitDepth


class ContainerChoice(Choice):
    value: Container


class AudioChoice(Choice):
    value: Audio


class OnExistingChoice(Choice):
    value: OnExisting


class ResolutionChoice(Choice):
    value: Resolution


class RoundStatusChoice(Choice):
    value: RoundStatus


class JobStatusChoice(Choice):
    value: JobStatus


class JobStageChoice(Choice):
    value: JobStage


class Options(BaseModel):
    """Every fixed choice, in the order to show it."""

    source_kinds: list[SourceKindChoice]
    motions: list[MotionChoice]
    aspects: list[AspectChoice]
    cleanups: list[CleanupChoice]
    heights: list[HeightChoice]
    codecs: list[CodecChoice]
    qualities: list[QualityChoice]
    bit_depths: list[BitDepthChoice]
    containers: list[ContainerChoice]
    audio: list[AudioChoice]
    on_existing: list[OnExistingChoice]
    resolutions: list[ResolutionChoice]
    round_statuses: list[RoundStatusChoice]
    job_statuses: list[JobStatusChoice]
    job_stages: list[JobStageChoice]


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


class Session(BaseModel):
    """How this machine is protected, and whether this browser may use it."""

    mode: Literal["open", "passphrase", "gate"]
    signed_in: bool
    sign_out_url: str | None = None


class SignInRequest(BaseModel):
    passphrase: SecretStr = Field(max_length=MAX_PASSPHRASE_CHARS)


class Gpu(BaseModel):
    index: int = Field(description="its number on the host, as nvidia-smi gives it")
    uuid: str | None = Field(description="null until it has answered")
    name: str
    memory_used_mb: int
    memory_total_mb: int = Field(description="0 until it has answered")
    online: bool = Field(description="its worker runs")
    enabled: bool = Field(description="off: it finishes its file and takes nothing new")
    busy: bool
    hold: str | None = Field(description="why it takes nothing new now")
    encodes: list[Codec] = Field(
        description="with its own encoder, found by trying; empty until then"
    )


class GpuRequest(BaseModel):
    enabled: bool


class Folder(BaseModel):
    name: str
    path: str
    writable: bool
    free_gb: float
    empty: bool = Field(description="holds nothing: not used, or a share that is away")


class Grading(BaseModel):
    """The AI grade as set up on this machine. Says nothing about any round."""

    status: Literal["off", "not-installed", "ready"]
    faces: Literal["off", "not-installed", "ready"]


class System(BaseModel):
    version: str
    gpus: list[Gpu]
    folders: list[Folder]
    worker_online: bool = Field(description="of any card")
    plex: Literal["off", "connected", "error"]
    grading: Grading


class Task(BaseModel):
    """A background action with a log: GPU smoke test or library index."""

    status: TaskStatus
    log: str = ""


class Engine(BaseModel):
    id: str
    name: str
    scale: int = Field(description="how much larger it makes the picture before the final resize")
    min_lines: int = Field(description="fewest lines of a source it is advised for")
    cost: Cost = Field(description="next to the others, until it has been measured here")
    needs_gb: int = Field(description="graphics memory that has to be free; 0: any card does")
    kinds: list[SourceKind] = Field(description="the videos it is advised for")
    media: list[Media] = Field(default=["video"], description="what it can be used for")
    step: Literal["upscale", "clean"] = Field(
        default="upscale", description="clean: it repairs a photo before another model enlarges it"
    )
    credit: str | None = Field(
        default=None, description="the author's name and the licence, where that asks to show them"
    )
    good_for: str
    weak_at: str
    page: str
    licence: str
    licence_page: str | None
    state: ModelState
    installed: bool = Field(description="it can be used now")
    size_bytes: int = Field(description="of the download; 0 for one that is built in")
    bytes_done: int
    note: str | None = Field(description="why it failed, was not removed or cannot run here")
    removable: bool = Field(description="its file was downloaded by this app")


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


class ListQuery(BaseModel):
    """A part of a list, and the words that everything on it must have."""

    q: str = Field(default="", max_length=MAX_QUERY_CHARS)
    cursor: UUID | None = None
    limit: int = Field(default=25, ge=1, le=25)


class RoundQuery(ListQuery):
    """Searches the name of a round and the paths of its clips."""

    status: RoundStatus | None = None
    source_kind: AnyKind | None = None
    media: Media | None = None


class JobQuery(ListQuery):
    status: JobStatus | None = None
    media: Media | None = None
    view: JobView | None = Field(
        default=None, description="waiting: in the order of the queue; the others newest first"
    )


class BatchQuery(BaseModel):
    active: bool = Field(default=False, description="only those with jobs waiting or running")
    limit: int = Field(default=25, ge=1, le=100)
    cursor: UUID | None = None


class MediaQuery(ListQuery):
    """Searches show, title, episode code (S07E03 or 7x03) and path."""

    root: str | None = Field(default=None, max_length=32)
    resolution: Resolution | None = Field(
        default=None, description="sd: up to 576 lines, hd: up to 1080, uhd: more"
    )
    upscaled: bool | None = None
    limit: int = Field(default=60, ge=1, le=100)


class MediaHit(MediaEntry):
    """A video of the index."""

    id: UUID
    root: str
    show: str | None
    season: int | None
    height: int | None = Field(description="lines of the picture; null if it cannot be read")
    upscaled: bool


class MediaInfo(BaseModel):
    width: int
    height: int
    sample_aspect_ratio: str
    duration_s: float
    video_codec: str
    frame_rate: str
    audio_codecs: list[str]


class ScanRequest(BaseModel):
    root: str
    path: StoredText = Field(max_length=2000)


class Suggestion(BaseModel):
    """Where to start for a video, from what was measured of it. Nothing uses it until a person does."""

    preset_id: str
    cleanup: Cleanup
    reasons: list[str] = Field(description="why, and what could not be told, for people")


class MediaScan(BaseModel):
    status: TaskStatus = Field(description="idle: nobody has looked at this file yet")
    note: str | None = Field(default=None, description="why it failed")
    suggestion: Suggestion | None = None


class ClipRequest(BaseModel):
    root: str
    path: str
    start_s: float = Field(ge=0)
    seconds: int = Field(default=20, ge=2, le=60)


class RoundRequest(BaseModel):
    name: StoredText = Field(min_length=1, max_length=120)
    source_kind: SourceKind
    held_out: bool = False
    height: Height = 1080
    motion: Motion = "auto"
    clips: list[ClipRequest] = Field(min_length=1, max_length=8)
    engines: list[str] = Field(min_length=2, max_length=6)


class GradePart(BaseModel):
    name: GradeMetric
    value: float | None = None
    baseline: float | None = Field(default=None, description="the same for a plain resize")
    state: Literal["better", "same", "worse", "not-applicable", "error"]


class Grade(BaseModel):
    """What the machine measured, against a plain resize of the same clip."""

    score: int | None = Field(description="0 to 100, 50 is a plain resize; null if one part failed")
    version: str
    flags: list[GradeFlag]
    parts: list[GradePart]


class Output(BaseModel):
    """One engine's version of one clip. `engine` and `grade` stay null until the round is scored."""

    id: UUID
    label: str
    status: JobStatus
    video_url: str | None = None
    picture_url: str | None = Field(default=None, description="of a photo, instead of a video")
    engine: str | None = None
    rank: int | None = None
    severe: bool | None = None
    same_picture: bool | None = None
    note: str | None = None
    grade: Grade | None = None


class Original(BaseModel):
    """The excerpt before any upscaling, to compare with. Not an entry: it has no label and no score."""

    status: Literal["queued", "done", "failed"]
    video_url: str | None = None


class Clip(BaseModel):
    """A few seconds of a video, or an area of a photo."""

    id: UUID
    source: str
    start_s: float | None = Field(description="null for a photo")
    seconds: int | None = Field(description="null for a photo")
    area: Area | None = Field(description="null for a video")
    frame_rate: float = Field(
        description="frames per second of the review copies; 0 until the clip has been cut"
    )
    original: Original
    original_picture_url: str | None = Field(
        default=None, description="of a photo, instead of the original's video"
    )
    outputs: list[Output]


class RoundSummary(BaseModel):
    id: UUID
    name: str
    media: Media
    source_kind: AnyKind
    held_out: bool
    status: RoundStatus
    created_at: datetime


class Round(RoundSummary):
    height: Height | None = Field(description="null for photos")
    motion: Motion | None = Field(description="null for photos")
    scale: PhotoScale | None = Field(description="null for videos")
    clips: list[Clip]
    error: str | None = Field(
        default=None, description="why a failed round failed, without naming an engine or a label"
    )
    grade_status: GradeStatus | None = Field(
        default=None, description="null until the round is scored"
    )


class Score(BaseModel):
    output_id: UUID
    rank: int = Field(ge=1, le=6, description="1 is best; ties share a number")
    severe: bool = False
    same_picture: bool | None = Field(
        default=None, description="asked of photos: is it still the same picture?"
    )
    note: StoredText = Field(default="", max_length=500)


class Scores(BaseModel):
    """Every output of the round, once. Saving reveals the engine names."""

    scores: list[Score]


class Result(BaseModel):
    """How an engine did for one kind of source, over scored rounds."""

    source_kind: AnyKind
    engine: str
    clips: int
    wins: int
    held_out_clips: int
    held_out_wins: int
    severe: int
    passes: bool = Field(
        description="at least six of eight held-out clips won and no severe defect"
    )
    graded_clips: int
    median_grade: int | None
    flagged_clips: int


class Agreement(BaseModel):
    """How often the AI grade ordered two versions as the owner did, on scored held-out clips only."""

    source_kind: SourceKind | None = Field(description="null: every kind together")
    pairs: int
    clips: int
    titles: int
    agreement: float | None = Field(description="0 to 1; 0.5 is guessing")
    low: float | None = Field(description="lower end of the 95 percent range")
    high: float | None
    severe: int
    severe_flagged: int
    wrongly_flagged: int = Field(description="versions without a severe defect that were flagged")
    trusted: bool = Field(description="good enough to pre-screen new models")


class ProfileRequest(BaseModel):
    engine: str
    round_id: UUID | None = None


class Profile(ProfileRequest):
    source_kind: AnyKind


class PresetRequest(BaseModel):
    name: StoredText = Field(min_length=1, max_length=120)
    source_kind: SourceKind
    engine: str | None = Field(
        default=None, description="null: the model judged best for this kind of source"
    )
    height: Height = 1080
    motion: Motion = "auto"
    aspect: Aspect = "source"
    cleanup: Cleanup = []
    output_settings: OutputSettings = OutputSettings()

    @field_validator("name")
    @classmethod
    def _says_something(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("give the preset a name")
        return name.strip()


class Preset(PresetRequest):
    """Everything a job needs, for one kind of source."""

    id: str
    built_in: bool = Field(description="cannot be changed")
    source_kind: SourceKind | None
    uses: str = Field(description="the model a job queued now gets")
    basis: Literal["judged", "suggested", "chosen"]
    basis_label: str
    installed: bool = Field(description="that model is downloaded")
    summary: str = Field(description="what will be made, in one line")
    roots: list[str] = Field(description="the media folders that start with this preset")


class Overrides(BaseModel):
    """What to do differently from the preset, for these videos only."""

    engine: str | None = None
    height: Height | None = None
    motion: Motion | None = None
    aspect: Aspect | None = Field(
        default=None, description="the shape of the whole picture, for a file that has it wrong"
    )
    cleanup: Cleanup | None = None
    output_settings: OutputSettings | None = None


class PresetSummary(BaseModel):
    summary: str = Field(description="what will be made, in one line")


class PreviewSetting(BaseModel):
    preset_id: str
    overrides: Overrides = Overrides()


class JobPreviewRequest(BaseModel):
    start_s: float | None = Field(default=None, ge=0, description="null: a fifth of the way in")
    seconds: int = Field(default=8, ge=3, le=15)


class PreviewRequest(JobPreviewRequest):
    root: str
    path: str
    settings: list[PreviewSetting] = Field(min_length=1, max_length=3)


class Range(BaseModel):
    """A rough estimate."""

    low: int
    high: int


class PreviewOutput(BaseModel):
    """What some settings make of the excerpt. Not a blind result: it names its model."""

    id: UUID
    label: str
    status: JobStatus
    video_url: str | None
    picture_url: str | None = Field(default=None, description="of a photo, instead of a video")
    note: str | None
    engine: str
    height: Height | None = Field(description="null for a photo")
    aspect: Aspect
    cleanup: Cleanup
    output_settings: OutputSettings | None = Field(description="null for a photo")
    scale: PhotoScale | None = Field(description="null for a video")
    photo_settings: PhotoSettings | None = Field(description="null for a video")
    time_s: Range | None = Field(description="for the whole video or photo")
    size_bytes: Range | None = Field(description="of the whole video or photo")
    can_queue: bool


class Preview(BaseModel):
    id: UUID
    media: Media
    source: str
    start_s: float | None = Field(description="null for a photo")
    seconds: int | None = Field(description="null for a photo")
    motion: Motion | None = Field(description="null for a photo")
    area: Area | None = Field(description="null for a video")
    status: JobStatus
    frame_rate: float
    waits_for: str | None = Field(description="what goes before it, for people")
    note: str | None
    hidden: bool = Field(
        description="the same part is in a blind round without scores: no video until they are saved"
    )
    created_at: datetime
    original: Original
    original_picture_url: str | None = Field(
        default=None, description="of a photo, instead of the original's video"
    )
    outputs: list[PreviewOutput]


class QueuePreview(BaseModel):
    on_existing: OnExisting = "skip"


class JobRequest(BaseModel):
    root: str
    path: str = Field(description="a video file, or a folder to queue every video in it")
    scope: Scope = Field(
        default="path",
        description="path: that file or folder; season or show: every video of the season or show that the "
        "file at path belongs to, as the index has it",
    )
    needed_only: bool = Field(
        default=False,
        description="leave out videos over 576 lines, and those with any upscale or a job in the queue",
    )
    preset_id: str
    overrides: Overrides = Overrides()
    on_existing: OnExisting = Field(
        default="skip", description="what to do when a finished file has the name already"
    )
    card: int | None = Field(default=None, ge=0, description="the number of a card; null: any")


class JobProgress(BaseModel):
    stage: JobStage
    frames_done: int | None
    frames_total: int | None = Field(description="null while it is not known")
    fps: float | None
    left_s: int | None = Field(description="null until the speed has settled")


class BatchName(BaseModel):
    id: UUID
    label: str


class JobSummary(BaseModel):
    id: UUID
    media: Media
    source: str
    batch: BatchName | None = Field(description="what it was queued with")
    preset: str | None = Field(description="the name of the preset it was queued with")
    engine: str
    height: Height | None = Field(description="null for a photo")
    motion: Motion | None = Field(description="null for a photo")
    aspect: Aspect
    cleanup: Cleanup
    status: JobStatus
    output_settings: OutputSettings | None = Field(description="null for a photo")
    scale: PhotoScale | None = Field(description="null for a video")
    photo_settings: PhotoSettings | None = Field(description="null for a video")
    pixels: int | None = Field(description="of the source; null for a video, or while not known")
    progress: JobProgress | None = Field(description="only while it runs")
    output: str | None
    output_bytes: int | None
    note: str | None = Field(description="why it failed or was skipped, in one line")
    card: int | None = Field(description="the only card that may take it; null: any")
    runs_on: int | None = Field(description="the card that works on it")
    waits_for: str | None = Field(description="what is wrong with the card it waits for")
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class Job(JobSummary):
    log: str


class Batch(BatchName):
    """How many of its jobs have each status. All of them are of one medium."""

    media: Media
    created_at: datetime
    queued: int
    running: int
    done: int
    failed: int
    cancelled: int


class LeftOut(BaseModel):
    already: int = Field(description="videos that were queued or running already")
    finished: int = Field(description="videos left out because their finished file is there")
    hd: int = Field(description="videos left out because they have more than 576 lines")
    skipped: int = Field(description="videos left out because their name is not valid UTF-8")
    too_long: int = Field(
        description="videos left out because the name of their upscale would be longer than 255 bytes"
    )


class QueuedBatch(LeftOut):
    """What became of a request for jobs."""

    batch: Batch | None = Field(description="null when no job was made")


class QueuePlan(LeftOut):
    """What a request for jobs would do now."""

    label: str = Field(description="the folder, show or season")
    new: int = Field(description="videos that would be queued")
    unmeasured: int = Field(
        description="how many of the new ones may be HD already: the index has not read them. 0 when every "
        "video was asked for"
    )


class MoveRequest(BaseModel):
    to: Literal["top"]


class Preferences(BaseModel):
    default_preset: str | None = Field(
        description="what Videos starts with; null: the preset made for the media folder"
    )
    min_free_disk_gb: int = Field(ge=0, le=100_000, description="in the output folder")
    min_free_gpu_mb: int = Field(
        ge=1024, le=1_000_000, description="a card with less takes no work and is waited for"
    )


class Queue(BaseModel):
    paused: bool
    hold: str | None = Field(description="why no waiting job starts now")
    waiting: int
    waiting_s: int | None = Field(
        description="for all that wait, about; null unless a job with the same model and height has "
        "finished for each"
    )
    free_disk_gb: float = Field(description="in the output folder")


class QueueRequest(BaseModel):
    paused: bool = Field(description="the job that runs finishes; none starts. Rounds still run")
