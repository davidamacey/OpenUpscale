"""Database tables. Integer keys join rows; only public UUIDs leave the backend."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}
# For the rows from before the settings were stored.
OUTPUT_DEFAULTS = (
    '{"codec": "hevc", "quality": "balanced", "bit_depth": 8, "container": "mkv", "audio": "copy"}'
)
# SQLite (tests) only auto-numbers a column declared INTEGER.
BigKey = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Keyed:
    id: Mapped[int] = mapped_column(BigKey, Identity(always=True), primary_key=True)


class Public(Keyed):
    public_id: Mapped[uuid.UUID] = mapped_column(Uuid, default=uuid.uuid4, unique=True)


class Timed:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Leased:
    """Work in progress says so here again and again. NULL: nobody is working on it."""

    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Shared(Leased):
    """Work that any of several workers may take. Its own worker takes it over at once after a restart, another
    one only when the lease has run out (repositories/lease.py)."""

    # Who took it last.
    worker: Mapped[str | None] = mapped_column(String(32))


class OfMedium:
    """A table that holds both video and photo rows. Which columns a row then has is in its table's check."""

    media: Mapped[str] = mapped_column(String(8), default="video", server_default="video")


class WithArea:
    """The part of a photo that is shown, in pixels of the source once it is upright. NULL for a video."""

    area_x: Mapped[int | None]
    area_y: Mapped[int | None]
    area_w: Mapped[int | None]
    area_h: Mapped[int | None]


class ForPhotos:
    """What is made of a photo. NULL for a video."""

    # How many times wider and higher: 2 or 4.
    scale: Mapped[int | None]
    # schemas.PhotoSettings, as they were when it was asked for.
    photo_settings: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


def _shape(video: str, photo: str) -> CheckConstraint:
    """Every column named must be there: a check that comes out as NULL would let the row in."""
    return CheckConstraint(
        f"(media = 'video' AND {video}) OR (media = 'photo' AND {photo})", name="media_shape"
    )


SCALED = "scale IS NOT NULL AND scale IN (2, 4)"
AREA = (
    "area_x IS NOT NULL AND area_x >= 0 AND area_y IS NOT NULL AND area_y >= 0"
    " AND area_w IS NOT NULL AND area_w > 0 AND area_h IS NOT NULL AND area_h > 0"
)


def _trigrams(table: str, column: str) -> Index:
    """For search: finds a word anywhere in the text."""
    return Index(
        f"ix_{table}_{column}_trgm",
        column,
        postgresql_using="gin",
        postgresql_ops={column: "gin_trgm_ops"},
    )


class Round(Public, Timed, Shared, OfMedium, Base):
    """Its lease is that of the grade. While it is rendered each output has its own."""

    __tablename__ = "rounds"
    # The worker's sweep reads the rounds still rendering, and those waiting for a grade.
    __table_args__ = (
        Index(None, "status", "id"),
        Index(None, "grade_status", "id"),
        # The list of one medium, newest first.
        Index(None, "media", "id"),
        _trigrams("rounds", "search"),
        _shape("height IS NOT NULL AND motion IS NOT NULL", SCALED),
    )

    name: Mapped[str] = mapped_column(String(120))
    # What it can be found by: its name and its clips' paths. Never its engines, which are not told before the scores.
    search: Mapped[str] = mapped_column(Text, default="", server_default="")
    source_kind: Mapped[str] = mapped_column(String(32))
    held_out: Mapped[bool]
    # NULL for photos, which have a scale instead.
    height: Mapped[int | None]
    motion: Mapped[str | None] = mapped_column(String(16))
    scale: Mapped[int | None]
    status: Mapped[str] = mapped_column(String(16))
    # Shown for a failed round, so it never names an engine or a label.
    error: Mapped[str | None] = mapped_column(Text)
    # Never leaves the backend before the round is scored.
    grade_status: Mapped[str] = mapped_column(String(16), default="off", server_default="off")
    clips: Mapped[list[Clip]] = relationship(order_by="Clip.position", cascade="all, delete-orphan")


class Clip(Public, OfMedium, WithArea, Base):
    """A few seconds of a video, or an area of a photo."""

    __tablename__ = "clips"
    __table_args__ = (
        UniqueConstraint("round_id", "position"),
        # The worker's sweep looks for originals still to be made.
        Index(
            "ix_clips_original_queued",
            "round_id",
            postgresql_where=text("original_status = 'queued'"),
            sqlite_where=text("original_status = 'queued'"),
        ),
        _shape("start_s IS NOT NULL AND seconds IS NOT NULL", AREA),
    )

    round_id: Mapped[int] = mapped_column(BigKey, ForeignKey("rounds.id"))
    position: Mapped[int]
    root: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    start_s: Mapped[float | None]
    seconds: Mapped[int | None]
    # Of the review copies; 0 until the excerpt is cut.
    frame_rate: Mapped[float] = mapped_column(default=0.0)
    # The unscaled excerpt shown beside the outputs: queued, done or failed.
    original_status: Mapped[str] = mapped_column(
        String(16), default="queued", server_default="queued"
    )
    outputs: Mapped[list[Output]] = relationship(
        order_by="Output.label", cascade="all, delete-orphan"
    )


class Output(Public, Shared, Base):
    __tablename__ = "outputs"
    __table_args__ = (UniqueConstraint("clip_id", "label"),)

    clip_id: Mapped[int] = mapped_column(BigKey, ForeignKey("clips.id"))
    label: Mapped[str] = mapped_column(String(2))
    engine: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    rank: Mapped[int | None]
    severe: Mapped[bool | None]
    # Asked of photos only: is it still the same picture?
    same_picture: Mapped[bool | None]
    note: Mapped[str | None] = mapped_column(String(500))


class OutputGrade(Keyed, Timed, Base):
    """An output's AI grade. In a table of its own, so reading a round does not load it."""

    __tablename__ = "output_grades"
    __table_args__ = (UniqueConstraint("output_id", "version"),)

    output_id: Mapped[int] = mapped_column(BigKey, ForeignKey("outputs.id"))
    version: Mapped[str] = mapped_column(String(16))
    grade: Mapped[float | None]
    flags: Mapped[list] = mapped_column(JSON)
    # Raw values of the version and of the plain resize, so new rules can be tried without a GPU.
    metrics: Mapped[dict] = mapped_column(JSON)


class Batch(Public, Timed, Base):
    """What was queued together: one video or photo, or those of a folder."""

    __tablename__ = "batches"

    label: Mapped[str] = mapped_column(Text)


class Job(Public, Timed, Shared, OfMedium, ForPhotos, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        # The worker's sweep reads jobs by status.
        Index(None, "status", "id"),
        # The order of the queue, as it is shown.
        Index(
            "ix_jobs_waiting",
            "position",
            "id",
            postgresql_where=text("status = 'queued'"),
            sqlite_where=text("status = 'queued'"),
        ),
        # The same for each medium: its next job, however many of the other wait before it.
        *(
            Index(
                f"ix_jobs_waiting_{media}",
                "position",
                "id",
                postgresql_where=text(f"status = 'queued' AND media = '{media}'"),
                sqlite_where=text(f"status = 'queued' AND media = '{media}'"),
            )
            for media in ("video", "photo")
        ),
        # The list of one medium, newest first.
        Index(None, "media", "id"),
        Index(None, "batch_id", "status"),
        _trigrams("jobs", "path"),
        # The finished jobs of a medium that time estimates read, newest first.
        Index(
            "ix_jobs_finished",
            "media",
            "id",
            postgresql_where=text(
                "status = 'done' AND started_at IS NOT NULL AND output_bytes IS NOT NULL"
            ),
            sqlite_where=text(
                "status = 'done' AND started_at IS NOT NULL AND output_bytes IS NOT NULL"
            ),
        ),
        # Two live jobs must never write the same file.
        Index(
            "uq_jobs_live_target",
            "target",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
            sqlite_where=text("status IN ('queued', 'running')"),
        ),
        _shape(
            "height IS NOT NULL AND motion IS NOT NULL",
            f"{SCALED} AND photo_settings IS NOT NULL",
        ),
    )

    root: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    # The name of the preset it was queued with; what follows is what that meant then.
    preset: Mapped[str | None] = mapped_column(String(120))
    engine: Mapped[str] = mapped_column(String(32))
    # This, motion, aspect, cleanup and output_settings are about videos, and say nothing of a photo.
    height: Mapped[int | None]
    motion: Mapped[str | None] = mapped_column(String(16))
    # The shape of the whole picture, for a file that has it wrong: source, 4:3 or 16:9.
    aspect: Mapped[str] = mapped_column(String(8), default="source", server_default="source")
    cleanup: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(String(16), default="queued")
    target: Mapped[str] = mapped_column(Text)
    # schemas.OutputSettings, as they were when the job was queued.
    output_settings: Mapped[dict] = mapped_column(JSON, server_default=OUTPUT_DEFAULTS)
    # Of the source, for the estimates; NULL for a video, and until a photo has been read.
    pixels: Mapped[int | None] = mapped_column(BigInteger)
    log: Mapped[str] = mapped_column(Text, default="")
    # One line for people: why it failed or was skipped.
    note: Mapped[str | None] = mapped_column(Text)
    # Lowest first, then the oldest.
    position: Mapped[int] = mapped_column(default=0, server_default="0")
    batch_id: Mapped[int | None] = mapped_column(BigKey, ForeignKey("batches.id"))
    batch: Mapped[Batch | None] = relationship()
    # The only graphics card that may take it, by its number; NULL: any.
    card: Mapped[int | None]
    stage: Mapped[str | None] = mapped_column(String(16))
    frames_done: Mapped[int | None]
    frames_total: Mapped[int | None]
    fps: Mapped[float | None]
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # How often its worker stopped during it (repositories/jobs.py).
    interrupted: Mapped[int] = mapped_column(default=0, server_default="0")


class Preview(Public, Timed, Shared, OfMedium, WithArea, Base):
    """A few seconds of a video, or an area of a photo, with some settings, to look at before the whole is made."""

    __tablename__ = "previews"
    __table_args__ = (
        Index(None, "status", "id"),
        _shape(
            "start_s IS NOT NULL AND seconds IS NOT NULL AND duration_s IS NOT NULL"
            " AND motion IS NOT NULL",
            AREA,
        ),
    )

    root: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    start_s: Mapped[float | None]
    seconds: Mapped[int | None]
    # Of the whole video, for the estimates.
    duration_s: Mapped[float | None]
    motion: Mapped[str | None] = mapped_column(String(16))
    # Of the whole photo, for the estimates; NULL for a video.
    pixels: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    # Of the copies for the browser; 0 until the excerpt is cut, and for a photo.
    frame_rate: Mapped[float]
    note: Mapped[str | None] = mapped_column(Text)
    outputs: Mapped[list[PreviewOutput]] = relationship(
        order_by="PreviewOutput.position", cascade="all, delete-orphan"
    )


class PreviewOutput(Public, ForPhotos, Base):
    """One of the settings compared. The first is a plain resize."""

    __tablename__ = "preview_outputs"
    __table_args__ = (
        UniqueConstraint("preview_id", "position"),
        CheckConstraint(
            "(height IS NOT NULL AND output_settings IS NOT NULL)"
            f" OR ({SCALED} AND photo_settings IS NOT NULL)",
            name="media_shape",
        ),
    )

    preview_id: Mapped[int] = mapped_column(BigKey, ForeignKey("previews.id", ondelete="CASCADE"))
    position: Mapped[int]
    label: Mapped[str] = mapped_column(String(160))
    # As in jobs: what the preset meant when the preview was asked for.
    preset: Mapped[str] = mapped_column(String(120))
    engine: Mapped[str] = mapped_column(String(32))
    height: Mapped[int | None]
    aspect: Mapped[str] = mapped_column(String(8), default="source", server_default="source")
    cleanup: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    output_settings: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # The finished file of a job, below the output folder: it is shown instead of rendering anything.
    finished: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)
    # Of the excerpt in the chosen format, and how long and how fast it was made.
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    seconds_taken: Mapped[float | None]
    fps: Mapped[float | None]


class UploadSet(Public, Timed, OfMedium, Base):
    """Photos or videos that were uploaded together, in a folder of their own."""

    __tablename__ = "upload_sets"
    # The list of one medium, newest first.
    __table_args__ = (Index(None, "media", "id"),)

    # What people call it, such as the folder it was.
    name: Mapped[str] = mapped_column(String(120))
    # Its folder below the upload folder.
    folder: Mapped[str] = mapped_column(String(32), unique=True)
    # Of its files, kept with them, so that a new file is weighed against a handful of rows. The bytes are those that
    # were declared, also while they arrive; a refused file has none.
    files: Mapped[int] = mapped_column(default=0, server_default="0")
    bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    last_used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class UploadFile(Public, Timed, Leased, Base):
    """One uploaded file. Its lease is that of the check; its public id is also the id of its transfer."""

    __tablename__ = "upload_files"
    __table_args__ = (
        UniqueConstraint("set_id", "path"),
        # The files of a set in their order, and how many have each status.
        Index(None, "set_id", "id"),
        # The sweep reads those that arrive and those to be checked.
        Index(None, "status", "id"),
    )

    set_id: Mapped[int] = mapped_column(BigKey, ForeignKey("upload_sets.id", ondelete="CASCADE"))
    set: Mapped[UploadSet] = relationship()
    # Below the folder of its set.
    path: Mapped[str] = mapped_column(Text)
    # As the browser named it.
    original: Mapped[str] = mapped_column(Text)
    bytes: Mapped[int] = mapped_column(BigInteger)
    # When it was changed last on the sender's machine: with the name and the size it tells a file that is chosen again.
    modified_ms: Mapped[int] = mapped_column(BigInteger)
    # receiving, checking, ready or refused.
    status: Mapped[str] = mapped_column(String(16))
    # Why it was refused, for people.
    note: Mapped[str | None] = mapped_column(Text)


class MediaFile(Public, Base):
    """One video of the media folders, as the indexer last saw it. Only for search: a path from the browser is
    always resolved on the disk."""

    __tablename__ = "media_files"
    __table_args__ = (
        UniqueConstraint("root", "path"),
        # The order of the list.
        Index(None, "sort", "id"),
        # The same for the few that have an upscale.
        Index(
            "ix_media_files_upscaled",
            "sort",
            "id",
            postgresql_where=text("upscaled"),
            sqlite_where=text("upscaled"),
        ),
        # A whole show or season.
        Index(None, "root", "show", "season"),
        _trigrams("media_files", "search"),
    )

    root: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mtime_ns: Mapped[int] = mapped_column(BigInteger)
    # Lines of the picture; NULL for a file that cannot be read.
    height: Mapped[int | None]
    upscaled: Mapped[bool]
    show: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    season: Mapped[int | None]
    episode: Mapped[int | None]
    # Everything it can be found by, in lower case.
    search: Mapped[str] = mapped_column(Text)
    sort: Mapped[str] = mapped_column(Text)


class MediaScan(Keyed, Leased, Base):
    """What was measured of a video, to suggest settings for it. One row a video, which the next look replaces."""

    __tablename__ = "media_scans"
    __table_args__ = (UniqueConstraint("root", "path"), Index(None, "status", "id"))

    root: Mapped[str] = mapped_column(String(32))
    path: Mapped[str] = mapped_column(Text)
    # Of the file that was measured: one that differs now is another file.
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mtime_ns: Mapped[int] = mapped_column(BigInteger)
    # queued, running, done or failed.
    status: Mapped[str] = mapped_column(String(16))
    # The numbers themselves, so that a new rule needs no new look.
    found: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class Profile(Keyed, Base):
    __tablename__ = "profiles"
    __table_args__ = (Index(None, "round_id"),)

    source_kind: Mapped[str] = mapped_column(String(32), unique=True)
    engine: Mapped[str] = mapped_column(String(32))
    round_id: Mapped[int | None] = mapped_column(BigKey, ForeignKey("rounds.id"))


class Preset(Public, OfMedium, ForPhotos, Base):
    """Saved by a person. The built-in ones are in presets.toml."""

    __tablename__ = "presets"
    __table_args__ = (
        _shape(
            "height IS NOT NULL AND motion IS NOT NULL AND output_settings IS NOT NULL",
            f"{SCALED} AND photo_settings IS NOT NULL",
        ),
    )

    name: Mapped[str] = mapped_column(String(120), unique=True)
    source_kind: Mapped[str] = mapped_column(String(32))
    # NULL: the model judged best for the kind of source.
    engine: Mapped[str | None] = mapped_column(String(32))
    height: Mapped[int | None]
    motion: Mapped[str | None] = mapped_column(String(16))
    aspect: Mapped[str] = mapped_column(String(8), default="source", server_default="source")
    cleanup: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    output_settings: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class TaskRun(Keyed, Shared, Base):
    """Latest run of a background action: GPU smoke test, library index or clean-up."""

    __tablename__ = "task_runs"

    kind: Mapped[str] = mapped_column(String(16), unique=True)
    status: Mapped[str] = mapped_column(String(16))
    log: Mapped[str] = mapped_column(Text, default="")


class ModelFile(Keyed, Leased, Base):
    """What is known of one file of models/manifest.tsv in the model store. No row: nobody has looked yet."""

    __tablename__ = "model_files"

    name: Mapped[str] = mapped_column(String(64), unique=True)
    # absent, queued, running, ready, damaged or failed.
    status: Mapped[str] = mapped_column(String(16))
    # What is queued or running: download, check or remove.
    task: Mapped[str | None] = mapped_column(String(16))
    bytes_done: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    # Of the file when it was checked last. One that differs now is another file.
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    mtime_ns: Mapped[int | None] = mapped_column(BigInteger)
    # Downloaded by this app, which may therefore remove it: other programs may use the same store.
    managed: Mapped[bool] = mapped_column(default=False, server_default=false())
    note: Mapped[str | None] = mapped_column(Text)


class WorkerState(Keyed, Base):
    """What the worker of a graphics card last reported: the API container has no GPU. One worker, one card."""

    __tablename__ = "worker_state"

    name: Mapped[str] = mapped_column(String(32), unique=True)
    # The number that nvidia-smi gives the card on the host. Inside a container the only card is always 0.
    card: Mapped[int]
    # Of nvidia-smi: uuid, name and memory. NULL while the card has not answered.
    gpu: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    # Set in the app: off takes nothing new.
    enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    busy: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Why it takes nothing now, for people.
    hold: Mapped[str | None] = mapped_column(Text)
    # NULL until they have been tried.
    encoders: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    # The models its installation cannot run, each with the reason. NULL until it has said so.
    lacks: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Preferences(Base):
    """What people set in the app. One row; the machine's settings are in .env."""

    __tablename__ = "preferences"
    __table_args__ = (CheckConstraint("id = 1", name="one_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    queue_paused: Mapped[bool] = mapped_column(default=False, server_default=false())
    min_free_disk_gb: Mapped[int] = mapped_column(default=10, server_default="10")
    # The id of a built-in or saved preset; NULL: by media folder.
    default_preset: Mapped[str | None] = mapped_column(String(36))
    # The id of a saved photo preset; NULL: the settings the app starts with.
    default_photo_preset: Mapped[str | None] = mapped_column(String(36))
    # The largest model measured needs 3 GB, and 2 GB are left to the others on the card.
    min_free_gpu_mb: Mapped[int] = mapped_column(default=5120, server_default="5120")
