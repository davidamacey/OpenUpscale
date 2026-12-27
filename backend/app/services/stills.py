"""One still frame of a video, made with ffmpeg."""

from __future__ import annotations

import logging
import subprocess
import threading
from pathlib import Path

from app.services import probe
from app.services.cache import atomic_target
from app.services.errors import Invalid, Unavailable

log = logging.getLogger(__name__)

WIDTH = 480
AT = 0.2
FFMPEG_TIMEOUT_S = 60
# Every waiting request holds one of the threads that serve all routes; the page asks again.
WAIT_TIMEOUT_S = 1
# At most two ffmpeg runs at once.
_SLOTS = threading.BoundedSemaphore(2)


def _extract(video: Path, at_s: float, target: Path) -> None:
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file",
        "-ss", f"{at_s:.3f}", "-i", str(video), "-map", "0:V:0", "-frames:v", "1",
        # dar is the shape as displayed, so anamorphic video is not squeezed.
        "-vf", f"scale={WIDTH}:trunc({WIDTH}/dar/2)*2,setsar=1", "-threads", "1",
        "-f", "image2", "-c:v", "mjpeg", "-update", "1", str(target),
    ]  # fmt: skip
    subprocess.run(command, capture_output=True, timeout=FFMPEG_TIMEOUT_S, check=True)


def make(video: Path, target: Path) -> bool:
    """Write the still to target unless it is there. False when this video gives none."""
    if target.is_file():
        return True
    failed = target.with_suffix(".none")
    if failed.exists():
        return False
    if not _SLOTS.acquire(timeout=WAIT_TIMEOUT_S):
        raise Unavailable("many pictures are being made, try again")
    try:
        if target.is_file():
            return True
        duration = float(probe.ffprobe(video).get("format", {}).get("duration") or 0)
        with atomic_target(target) as partial:
            _extract(video, duration * AT, partial)
        return True
    except (Invalid, subprocess.CalledProcessError, FileNotFoundError) as error:
        # The file itself is the problem, so do not try it again until it changes.
        log.warning("no still from %s: %s", video.name, type(error).__name__)
        failed.parent.mkdir(parents=True, exist_ok=True)
        failed.touch()
        return False
    except subprocess.TimeoutExpired:
        log.warning("no still from %s: ffmpeg took too long", video.name)
        return False
    finally:
        _SLOTS.release()
