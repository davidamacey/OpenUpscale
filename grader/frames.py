"""What ffmpeg's measuring filters say of each frame. Needs nothing but ffmpeg, so every image can use it."""

from __future__ import annotations

import re
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

FFMPEG_TIMEOUT_S = 600
# Edges on a grid of 8 pixels. https://ffmpeg.org/ffmpeg-filters.html#blockdetect-1
BLOCKINESS = "blockdetect=period_min=7:period_max=9"


def frame_values(
    file: Path, filters: str, *, start_s: float = 0, frames: int | None = None
) -> list[dict[str, float]]:
    """Run an ffmpeg filter chain and return the metadata it leaves on each frame."""
    seek = ["-ss", f"{start_s:.3f}"] if start_s else []
    limit = ["-frames:v", str(frames)] if frames else []
    done = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", *seek, "-i", str(file), "-map", "0:v:0", *limit,
            "-vf", f"{filters},metadata=mode=print:file=-", "-fps_mode", "passthrough",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S, check=True,
    )  # fmt: skip
    found: list[dict[str, float]] = []
    for line in done.stdout.splitlines():
        if line.startswith("frame:"):
            found.append({})
        elif value := re.match(r"lavfi\.([\w.]+)=(.+)", line):
            found[-1][value[1]] = float(value[2])
    return found
