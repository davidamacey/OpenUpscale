"""How far a job is, read from what openupscale.sh prints."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

# The runner's line (runner/measure.py). What follows each number is part of it, so that a line read while it
# was being written is not half a number.
FRAME = re.compile(r"^frame (?P<done>\d+)(?: of (?P<total>\d+) \(\d+%\))?, (?P<fps>[\d.]+) fps")
# ffmpeg -stats: https://ffmpeg.org/ffmpeg.html#Main-options
WRITTEN = re.compile(r"^frame= *(?P<done>\d+) fps= *(?P<fps>[\d.]+) .*speed=")


@dataclass(frozen=True)
class Progress:
    stage: str = "preparing"
    frames_done: int | None = None
    frames_total: int | None = None
    fps: float | None = None


def measured_fps(log: str) -> float | None:
    """From the runner's report of a whole run, which leaves out loading and warming up."""
    for line in reversed(log.splitlines()):
        if line.startswith('{"engine":'):
            return json.loads(line)["fps"]
    return None


def read(log: str) -> Progress:
    """From the last thing said that is understood."""
    found, by_model = Progress(), False
    for line in log.splitlines():
        if line.startswith("motion: "):
            found = Progress("repairing")
        elif line.startswith("upscaling "):
            found = Progress("upscaling")
        elif said := FRAME.match(line):
            total = int(said["total"]) if said["total"] else None
            found = Progress("upscaling", int(said["done"]), total, float(said["fps"]))
            by_model = True
        elif said := WRITTEN.match(line):
            # Without a model ffmpeg's one run does it all.
            total = found.frames_total
            stage = "writing" if by_model else "upscaling"
            found = Progress(stage, int(said["done"]), total, float(said["fps"]))
    return found
