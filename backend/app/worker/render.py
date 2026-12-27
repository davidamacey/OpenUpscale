"""Render a blind round.

For each clip the exact excerpt is cut once, losslessly. Each engine then runs openupscale.sh on that
excerpt, and its result becomes an H.264 MP4 with the source audio. Every review copy of a clip has
the same frame rate and frame count, so the browser can play them in step.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from uuid import UUID

from app.models import Clip, Round
from app.repositories import rounds as repo
from app.services import media, probe, weights
from app.services.errors import ServiceError
from app.services.rounds import review_path
from app.worker import process
from app.worker.context import Context

LOG = logging.getLogger("openupscale.render")
STEP_TIMEOUT_S = 2 * 3600
# Frames per source frame after each way of repairing motion.
RATE_FACTOR = {
    "progressive": Fraction(1),
    "match": Fraction(1),
    "ivtc": Fraction(4, 5),
    "bob": Fraction(2),
}
MOTION_LINE = re.compile(r"^motion: (\w+) \(field order (\w+)\)$", re.MULTILINE)


class RenderError(Exception):
    pass


@dataclass(frozen=True)
class Excerpt:
    """One clip cut from its source, and the timing every review copy must have."""

    file: Path
    motion: str
    parity: str
    rate: Fraction
    frames: int

    @property
    def seconds(self) -> Fraction:
        return self.frames / self.rate


def _must(command: list[str], what: str, env: dict[str, str] | None = None) -> str:
    done = process.run(command, timeout_s=STEP_TIMEOUT_S, env=env)
    if not done.ok:
        raise RenderError(f"{what} failed:\n{done.log}")
    return done.log


def _script_env(context: Context) -> dict[str, str]:
    return {"MODEL_STORE_DIR": str(context.settings.model_store_dir)}


def _detect(context: Context, source: Path, motion: str) -> tuple[str, str]:
    """Motion is judged on the whole file, as a full upscale of it would judge it."""
    log = _must(
        [str(context.settings.openupscale), "info", str(source)], "reading", _script_env(context)
    )
    found = MOTION_LINE.search(log)
    if not found:
        raise RenderError(f"no motion type in:\n{log}")
    return (found[1] if motion == "auto" else motion), found[2]


def cut_excerpt(context: Context, clip: Clip, motion: str, folder: Path) -> Excerpt:
    source = media.resolve_video(context.settings, clip.root, clip.path)
    mode, parity = _detect(context, source, motion)
    # A folder of its own: openupscale.sh refuses to write inside the folder it reads.
    target = folder / "source" / "excerpt.mkv"
    target.parent.mkdir(parents=True, exist_ok=True)
    _must(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(clip.start_s), "-i", str(source),
            "-t", str(clip.seconds), "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
            "-c:v", "ffv1", "-c:a", "flac", str(target),
        ],
        "cutting the excerpt",
    )  # fmt: skip
    data = probe.ffprobe(target)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    source_rate = next(
        Fraction(video[key])
        for key in ("avg_frame_rate", "r_frame_rate")
        if video.get(key, "0/0") != "0/0"
    )
    length = min(float(clip.seconds), float(data["format"]["duration"]))
    rate = source_rate * RATE_FACTOR[mode]
    return Excerpt(target, mode, parity, rate, max(1, round(length * rate)))


def render_engine(
    context: Context, excerpt: Excerpt, engine: str, height: int, folder: Path
) -> Path:
    """openupscale.sh upscale on the excerpt; returns the lossless-kept master."""
    master = folder / f"{excerpt.file.stem}.{height}p.mkv"
    master.unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    _must(
        [
            str(context.settings.openupscale), "upscale", str(excerpt.file), "-o", str(folder),
            "--height", str(height), "--motion", excerpt.motion, "--parity", excerpt.parity,
            "--model", engine,
        ],
        f"upscaling with {engine}",
        _script_env(context),
    )  # fmt: skip
    if not master.is_file():
        raise RenderError(f"{engine} wrote no file")
    return master


def review_copy(excerpt: Excerpt, master: Path, target: Path) -> None:
    seconds = f"{float(excerpt.seconds):.6f}"
    rate = f"{excerpt.rate.numerator}/{excerpt.rate.denominator}"
    partial = target.with_suffix(".part.mp4")
    _must(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(master), "-i", str(excerpt.file),
            "-map", "0:v:0", "-map", "1:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
            # Hold the last picture if an engine came out a frame short.
            "-vf", f"setpts=PTS-STARTPTS,fps={rate},tpad=stop_mode=clone:stop_duration=2",
            "-af", "aresample=async=1:first_pts=0,apad", "-frames:v", str(excerpt.frames),
            "-t", seconds, "-c:v", "libx264", "-crf", "16", "-preset", "medium",
            # A keyframe at least every 12 frames, so stepping and seeking are quick.
            "-g", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
            "-movflags", "+faststart", str(partial),
        ],
        "making the review copy",
    )  # fmt: skip
    # The file time is sent to the browser and would tell the order of rendering.
    os.utime(partial, (0, 0))
    partial.replace(target)


def render_round(context: Context, round_id: UUID) -> None:
    with context.sessions() as session:
        round_ = repo.get(session, round_id)
    if round_ is None or round_.status != "rendering":
        return
    for clip in round_.clips:
        _render_clip(context, round_, clip)
    _finish(context, round_id)


def _render_clip(context: Context, round_: Round, clip: Clip) -> None:
    folder = context.settings.work_dir / "rounds" / str(round_.public_id) / str(clip.public_id)
    pending = [output for output in clip.outputs if output.status in ("queued", "running")]
    if not pending:
        return
    excerpt = None
    try:
        # Not emptied: after a restart it still holds the masters of the outputs already done.
        folder.mkdir(parents=True, exist_ok=True)
        excerpt = cut_excerpt(context, clip, round_.motion, folder)
        with context.sessions.begin() as session:
            repo.set_frame_rate(session, clip.id, float(excerpt.rate))
    except (RenderError, ServiceError, OSError, KeyError, StopIteration, ValueError):
        LOG.exception("cannot cut clip %s", clip.public_id)
    for output in pending:
        with context.sessions.begin() as session:
            if not repo.claim_output(session, output.id):
                continue
        status = "failed"
        if excerpt:
            try:
                master = render_engine(
                    context, excerpt, output.engine, round_.height, folder / str(output.public_id)
                )
                review_copy(
                    excerpt,
                    master,
                    review_path(context.settings, round_.public_id, output.public_id),
                )
                status = "done"
            except (RenderError, OSError):
                LOG.exception("output %s failed", output.public_id)
        with context.sessions.begin() as session:
            repo.set_output_status(session, output.id, status)


def _finish(context: Context, round_id: UUID) -> None:
    with context.sessions.begin() as session:
        round_ = repo.get(session, round_id, lock=True)
        states = {output.status for clip in round_.clips for output in clip.outputs}
        if round_.status == "rendering" and not states & {"queued", "running"}:
            round_.status = "ready" if states == {"done"} else "failed"
            # Only marked here: the grade is a task of its own, after the videos are published.
            if round_.status == "ready" and weights.grading(context.settings).status == "ready":
                round_.grade_status = "queued"
