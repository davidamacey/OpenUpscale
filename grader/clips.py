"""Which frames of a clip are measured, and the pictures themselves.

The frames are chosen once, on the plain resize, and used for every version of the clip.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

import av

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path

    import numpy as np

FFMPEG_TIMEOUT_S = 600
STILLS = 24
RUN_LENGTH = 12
RUN_CENTRES = (0.25, 0.5, 0.75)
EDGE_S = 0.5
# Frames left out on each side of a cut.
CUT_MARGIN = 2
SCENE_THRESHOLD = 10.0


def frame_values(file: Path, filters: str) -> list[dict[str, float]]:
    """Run an ffmpeg filter chain and return the metadata it leaves on each frame."""
    done = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(file), "-map", "0:v:0",
            "-vf", f"{filters},metadata=mode=print:file=-", "-fps_mode", "passthrough",
            "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S, check=True,
    )  # fmt: skip
    frames: list[dict[str, float]] = []
    for line in done.stdout.splitlines():
        if line.startswith("frame:"):
            frames.append({})
        elif found := re.match(r"lavfi\.([\w.]+)=(.+)", line):
            frames[-1][found[1]] = float(found[2])
    return frames


@dataclass(frozen=True)
class Choice:
    """Frame numbers: single pictures, and runs of neighbours for measuring flicker."""

    stills: list[int]
    runs: list[list[int]]


def choose_frames(count: int, rate: float, cuts: Iterable[int], black: Iterable[int]) -> Choice:
    """cuts are the first frames of new scenes."""
    near_cut = {cut + step for cut in cuts for step in range(-CUT_MARGIN, CUT_MARGIN)}
    skipped = near_cut | set(black)
    edge = round(EDGE_S * rate)
    usable = [n for n in range(edge, count - edge) if n not in skipped]
    if not usable:
        raise ValueError("no frame of the clip can be graded")
    wanted = min(STILLS, len(usable))
    stills = [usable[(2 * i + 1) * len(usable) // (2 * wanted)] for i in range(wanted)]
    allowed = set(usable)
    starts = [n for n in usable if all(n + step in allowed for step in range(RUN_LENGTH))]
    runs = {
        min(starts, key=lambda n, at=at: abs(n + RUN_LENGTH / 2 - at * count))
        for at in RUN_CENTRES
        if starts
    }
    return Choice(stills, [list(range(n, n + RUN_LENGTH)) for n in sorted(runs)])


def survey(baseline: Path) -> Choice:
    """Find cuts and black pictures in the plain resize, then choose the frames."""
    with av.open(str(baseline)) as reader:
        rate = float(reader.streams.video[0].average_rate)
    frames = frame_values(baseline, f"scdet=threshold={SCENE_THRESHOLD},blackframe=98:32")
    cuts = [n for n, values in enumerate(frames) if "scd.time" in values]
    black = [n for n, values in enumerate(frames) if "blackframe.pblack" in values]
    return choose_frames(len(frames), rate, cuts, black)


def read_frames(file: Path, wanted: Sequence[int]) -> dict[int, np.ndarray]:
    """The wanted frames as 8-bit RGB, by frame number."""
    left = set(wanted)
    found: dict[int, np.ndarray] = {}
    with av.open(str(file)) as reader:
        for number, frame in enumerate(reader.decode(video=0)):
            if number in left:
                found[number] = frame.to_ndarray(format="rgb24")
                left.remove(number)
                if not left:
                    return found
    raise ValueError(f"{file.name} is shorter than the plain resize")


class Version:
    """One review copy, with the chosen frames read when first needed."""

    def __init__(self, file: Path, choice: Choice) -> None:
        self.file = file
        self.choice = choice

    @cached_property
    def _frames(self) -> dict[int, np.ndarray]:
        numbers = {*self.choice.stills, *(n for run in self.choice.runs for n in run)}
        return read_frames(self.file, sorted(numbers))

    @property
    def stills(self) -> list[np.ndarray]:
        return [self._frames[n] for n in self.choice.stills]

    @property
    def runs(self) -> list[list[np.ndarray]]:
        return [[self._frames[n] for n in run] for run in self.choice.runs]


@dataclass(frozen=True)
class Clip:
    """What the versions of one clip are compared with."""

    baseline: Version
    # Width and height of the source's stored picture.
    coded_size: tuple[int, int]
    seconds: float
