"""One excerpt of a video, and the copies of it that the browser plays in step.

The excerpt is cut once, losslessly. Each engine runs openupscale.sh on it, and its result becomes an H.264 MP4
with the source audio. Every review copy has the same frame rate and frame count. The original goes beside them:
the excerpt with only its motion repaired, in its own size.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

from app import schemas
from app.models import Clip, Preview
from app.services import media, probe
from app.worker import process
from app.worker.context import Context

STEP_TIMEOUT_S = 2 * 3600
# Frames per source frame after each way of repairing motion.
RATE_FACTOR = {
    "progressive": Fraction(1),
    "match": Fraction(1),
    "ivtc": Fraction(4, 5),
    "bob": Fraction(2),
}
# x264's quality for a version, and for the original: its own compression damage must be all there is to see.
VERSION_CRF, ORIGINAL_CRF = 16, 8
MOTION_LINE = re.compile(r"^motion: (\w+) \(field order (\w+)\)$", re.MULTILINE)

# Shown in the browser, also for a blind round: they say what happened, never to which version.
NOT_MADE = "a version could not be made, the reason is in the worker's log"
KNOWN_CAUSES = (
    (
        re.compile(r"out of memory|OUT_OF_MEMORY|cannot allocate memory", re.IGNORECASE),
        "a version could not be made: the graphics card or the machine ran out of memory",
    ),
    (
        re.compile(r"no space left on device", re.IGNORECASE),
        "a version could not be made: the disk is full",
    ),
)


class RenderError(Exception):
    """The message is for the log. The reason is for the browser and names no engine."""

    def __init__(self, message: str, reason: str = NOT_MADE) -> None:
        super().__init__(message)
        self.reason = reason


def _reason(done: process.Done) -> str:
    if done.timed_out:
        return "a version could not be made: it took too long"
    return next((text for cause, text in KNOWN_CAUSES if cause.search(done.log)), NOT_MADE)


@dataclass(frozen=True)
class Excerpt:
    """One clip cut from its source, and the timing every review copy must have."""

    file: Path
    motion: str
    parity: str
    rate: Fraction
    frames: int
    # Colour matrix, as ffmpeg's scale filter names it.
    matrix: str

    @property
    def seconds(self) -> Fraction:
        return self.frames / self.rate

    def save(self, target: Path) -> None:
        """For the workers that make the other versions. Whole or not there."""
        partial = target.with_suffix(".part")
        partial.write_text(json.dumps(asdict(self), default=str))
        partial.replace(target)

    @classmethod
    def load(cls, source: Path) -> Excerpt:
        kept = json.loads(source.read_text())
        return cls(**kept | {"file": Path(kept["file"]), "rate": Fraction(kept["rate"])})


def must(context: Context, command: list[str], what: str, env: dict[str, str] | None = None) -> str:
    done = process.run(command, timeout_s=STEP_TIMEOUT_S, env=env, should_stop=context.should_stop)
    if done.stopped:
        raise process.Stopped(what)
    if not done.ok:
        raise RenderError(f"{what} failed:\n{done.log}", _reason(done))
    return done.log


def _script_env(context: Context) -> dict[str, str]:
    return {"MODEL_STORE_DIR": str(context.settings.model_store_dir)}


def detect(context: Context, source: Path, motion: str) -> tuple[str, str]:
    """Motion is judged on the whole file, as a full upscale of it would judge it."""
    log = must(
        context,
        [str(context.settings.openupscale), "info", str(source)],
        "reading",
        _script_env(context),
    )
    found = MOTION_LINE.search(log)
    if not found:
        raise RenderError(f"no motion type in:\n{log}")
    return (found[1] if motion == "auto" else motion), found[2]


def cut_excerpt(context: Context, clip: Clip | Preview, motion: str, folder: Path) -> Excerpt:
    source = media.resolve_video(context.settings, clip.root, clip.path)
    mode, parity = detect(context, source, motion)
    # A folder of its own: openupscale.sh refuses to write inside the folder it reads.
    target = folder / "source" / "excerpt.mkv"
    target.parent.mkdir(parents=True, exist_ok=True)
    must(
        context,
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
    mode = _as_judged(mode, source_rate, clip.frame_rate)
    rate = source_rate * RATE_FACTOR[mode]
    return Excerpt(target, mode, parity, rate, max(1, round(length * rate)), _matrix(video))


def _as_judged(mode: str, source_rate: Fraction, frame_rate: float) -> str:
    """A clip rendered before keeps its timing, also when motion would now be detected differently."""
    modes = [mode, *RATE_FACTOR] if frame_rate else [mode]
    same = (m for m in modes if abs(source_rate * RATE_FACTOR[m] - frame_rate) < 0.01)
    return next(same, mode)


def _matrix(video: dict) -> str:
    """As source_matrix in openupscale.sh, so the original has the colours of the versions."""
    known = {"bt709": "bt709", "smpte170m": "bt601", "bt470bg": "bt601"}
    return known.get(video.get("color_space", ""), "bt709" if video["height"] > 576 else "bt601")


def output_args(written: schemas.OutputSettings) -> list[str]:
    """How openupscale.sh is told the format of the file."""
    return [
        "--codec", written.codec, "--quality", written.quality, "--bits", str(written.bit_depth),
        "--container", written.container, "--audio", written.audio,
    ]  # fmt: skip


def clean_args(steps: Sequence[str]) -> list[str]:
    return ["--clean", ",".join(steps)] if steps else []


@dataclass(frozen=True)
class Made:
    """What openupscale.sh wrote, and what it said."""

    file: Path
    log: str


def render_engine(
    context: Context,
    excerpt: Excerpt,
    engine: str,
    height: int,
    folder: Path,
    written: schemas.OutputSettings | None = None,
    aspect: str = "source",
    cleanup: Sequence[str] = (),
) -> Made:
    """openupscale.sh upscale on the excerpt, in the script's own format or in a job's."""
    master = folder / f"{excerpt.file.stem}.{height}p.{written.container if written else 'mkv'}"
    master.unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    log = must(
        context,
        [
            str(context.settings.openupscale), "upscale", str(excerpt.file), "-o", str(folder),
            "--height", str(height), "--motion", excerpt.motion, "--parity", excerpt.parity,
            "--aspect", aspect, *clean_args(cleanup),
            # It was asked for, whatever the size of the clip.
            "--model", engine, "--force", *(output_args(written) if written else ()),
        ],
        f"upscaling with {engine}",
        _script_env(context),
    )  # fmt: skip
    if not master.is_file():
        raise RenderError(f"{engine} wrote no file")
    return Made(master, log)


def motion_filter(context: Context, excerpt: Excerpt) -> str:
    """What openupscale.sh does to the frames before any engine sees them; empty for progressive."""
    script = context.settings.repo_root / "scripts/motion.sh"
    return must(
        context,
        ["bash", "-c", 'source "$1" && motion_filter "$2" "$3"', "bash", str(script),
         excerpt.motion, excerpt.parity],
        "choosing the motion filter",
    ).strip()  # fmt: skip


def make_original(context: Context, excerpt: Excerpt, target: Path) -> None:
    """The excerpt as every engine gets it, in its own size and shape of pixels. Like the versions it is
    written in BT.709, which is what a browser expects."""
    colour = (
        f"scale=trunc(iw/2)*2:trunc(ih/2)*2:in_color_matrix={excerpt.matrix}:out_color_matrix=bt709"
    )
    first = ",".join(filter(None, (motion_filter(context, excerpt), colour)))
    review_copy(context, excerpt, excerpt.file, target, first=f"{first},", crf=ORIGINAL_CRF)


def review_copy(
    context: Context,
    excerpt: Excerpt,
    master: Path,
    target: Path,
    *,
    first: str = "",
    crf: int = VERSION_CRF,
) -> None:
    seconds = f"{float(excerpt.seconds):.6f}"
    rate = f"{excerpt.rate.numerator}/{excerpt.rate.denominator}"
    partial = target.with_suffix(f".{context.worker}.part.mp4")
    must(
        context,
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(master), "-i", str(excerpt.file),
            "-map", "0:v:0", "-map", "1:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
            # Hold the last picture if an engine came out a frame short.
            "-vf", f"{first}setpts=PTS-STARTPTS,fps={rate},tpad=stop_mode=clone:stop_duration=2",
            "-af", "aresample=async=1:first_pts=0,apad", "-frames:v", str(excerpt.frames),
            "-t", seconds, "-c:v", "libx264", "-crf", str(crf), "-preset", "medium",
            "-colorspace", "bt709",
            # A keyframe at least every 12 frames, so stepping and seeking are quick.
            "-g", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
            "-movflags", "+faststart", str(partial),
        ],
        "making the review copy",
    )  # fmt: skip
    # The file time is sent to the browser and would tell the order of rendering.
    os.utime(partial, (0, 0))
    partial.replace(target)
