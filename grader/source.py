"""Measure a source before anything is made of it: python -m grader.source <video>. Writes one line of JSON.

Nothing is judged here: what the numbers mean is in backend/app/services/suggestions.py. Needs only ffmpeg.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from statistics import median

from grader.frames import BLOCKINESS, frame_values

PLACES = (0.1, 0.3, 0.5, 0.7, 0.9)
FRAMES = 48
# Mean brightness, where black is 16. A dark picture shows neither blocks nor noise.
TOO_DARK = 24
# The share of noise in the bit worth 4 of 255: compression leaves something in the two below nearly always.
NOISE = "bitplanenoise=bitplane=3"
KEYS = {"blockiness": "block", "noise": "bitplanenoise.0.3", "colour": "signalstats.SATAVG"}


def duration(file: Path) -> float:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(file)],
        capture_output=True, text=True, timeout=60, check=True,
    )  # fmt: skip
    try:
        return float(done.stdout)
    except ValueError:
        return 0.0


def measure(file: Path) -> dict[str, float | None]:
    """The middle value of each measurement over five places. None: no picture was bright enough."""
    whole = duration(file)
    starts = [round(whole * place, 3) for place in PLACES] if whole > 60 else [0.0]
    found: list[dict[str, float]] = []
    for start in starts:
        found += frame_values(
            file, f"{BLOCKINESS},{NOISE},signalstats", start_s=start, frames=FRAMES
        )
    lit = [frame for frame in found if frame.get("signalstats.YAVG", 0) >= TOO_DARK]
    result = {}
    for name, key in KEYS.items():
        values = [frame[key] for frame in lit if math.isfinite(frame.get(key, math.nan))]
        result[name] = round(median(values), 3) if values else None
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    sys.stdout.write(json.dumps(measure(parser.parse_args().file)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
