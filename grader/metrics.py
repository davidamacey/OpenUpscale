"""The interface of a measurement, and the measurements that need no model.

Every value is raw: which direction is better, the scales and the limits are in backend/app/grading/.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from typing import TYPE_CHECKING, Protocol

import cv2
import numpy as np

from grader.clips import frame_values

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from grader.clips import Clip, Version


@dataclass(frozen=True)
class Reading:
    """A version, the plain resize, and the middle difference between them frame by frame."""

    value: float
    baseline: float
    delta: float


Readings = dict[str, "Reading | None"]


class Metric(Protocol):
    """prepare() reads the plain resize once; measure() may then be called for each version.

    A reading of None means the question does not apply to the clip, for example no face in it.
    """

    names: tuple[str, ...]

    def prepare(self, clip: Clip) -> None: ...

    def measure(self, version: Version) -> Readings: ...


def compare(
    values: Sequence[float],
    baseline: Sequence[float],
    difference: Callable[[float, float], float] = lambda value, base: value - base,
) -> Reading:
    pairs = [
        (v, b)
        for v, b in zip(values, baseline, strict=True)
        if math.isfinite(v) and math.isfinite(b)
    ]
    if not pairs:
        raise ValueError("no frame gave a number")
    return Reading(
        median(v for v, _ in pairs),
        median(b for _, b in pairs),
        median(difference(v, b) for v, b in pairs),
    )


def grey(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


class Encoding:
    """Blockiness at the source's size, where the blocks are still 8 pixels wide, and blur as shown."""

    names = ("blockiness", "sharpness")
    # blockdetect gives 0 on a flat picture.
    FLOOR = 0.01

    def _read(self, version: Version) -> dict[str, list[float]]:
        width, height = self.size
        chosen = "+".join(f"eq(n\\,{n})" for n in version.choice.stills)
        frames = frame_values(
            version.file,
            f"select='{chosen}',blurdetect,scale={width}:{height},"
            "blockdetect=period_min=7:period_max=9",
        )
        return {key: [f.get(key, math.nan) for f in frames] for key in ("block", "blur")}

    def prepare(self, clip: Clip) -> None:
        self.size = clip.coded_size
        self.baseline = self._read(clip.baseline)

    def _ratio(self, value: float, base: float) -> float:
        return math.log(max(value, self.FLOOR)) - math.log(max(base, self.FLOOR))

    def measure(self, version: Version) -> Readings:
        found = self._read(version)
        return {
            "blockiness": compare(found["block"], self.baseline["block"], self._ratio),
            "sharpness": compare(found["blur"], self.baseline["blur"]),
        }


class Halo:
    """Share of pixels outside the range of the 3x3 source pixels around them: ringing."""

    names = ("halo",)
    TOLERANCE = 8

    def prepare(self, clip: Clip) -> None:
        self.ranges = [self._range(grey(rgb), clip.coded_size) for rgb in clip.baseline.stills]
        self.baseline = self._shares(clip.baseline)

    def _range(self, picture: np.ndarray, size: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
        source = cv2.resize(picture, size, interpolation=cv2.INTER_AREA)
        around = np.ones((3, 3), np.uint8)
        shown = picture.shape[::-1]
        low, high = (
            cv2.resize(edge(source, around), shown, interpolation=cv2.INTER_NEAREST)
            for edge in (cv2.erode, cv2.dilate)
        )
        # Saturating, unlike numpy's 8-bit arithmetic.
        return cv2.subtract(low, self.TOLERANCE), cv2.add(high, self.TOLERANCE)

    def _shares(self, version: Version) -> list[float]:
        return [
            1 - float(cv2.inRange(grey(rgb), low, high).mean()) / 255
            for rgb, (low, high) in zip(version.stills, self.ranges, strict=True)
        ]

    def measure(self, version: Version) -> Readings:
        return {"halo": compare(self._shares(version), self.baseline)}


class Flicker:
    """Change between neighbouring frames that motion does not explain. Motion is the plain resize's."""

    names = ("flicker",)

    def prepare(self, clip: Clip) -> None:
        self.flow = cv2.DISOpticalFlow.create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.motion = [
            self._motion(grey(before), grey(after))
            for run in clip.baseline.runs
            for before, after in pairwise(run)
        ]
        self.baseline = self._errors(clip.baseline)

    def _motion(self, before: np.ndarray, after: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """For each pixel of `after`: where it was in `before`, and whether that is to be trusted."""
        back = self.flow.calc(after, before, None)
        forth = self.flow.calc(before, after, None)
        rows, columns = np.indices(after.shape, dtype=np.float32)
        origin = np.dstack((columns, rows)) + back
        returned = cv2.remap(forth, origin, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # Forward-backward check of Sundaram et al., ECCV 2010: what fails it is hidden or misread.
        mismatch = ((back + returned) ** 2).sum(axis=2)
        length = (back**2).sum(axis=2) + (returned**2).sum(axis=2)
        return origin, mismatch < 0.01 * length + 0.5

    def _errors(self, version: Version) -> list[float]:
        pairs = (pair for run in version.runs for pair in pairwise(run))
        errors = []
        for (before, after), (origin, visible) in zip(pairs, self.motion, strict=True):
            moved = cv2.remap(
                grey(before), origin, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
            change = cv2.absdiff(moved, grey(after))[visible]
            errors.append(float(change.mean()) / 255 if change.size else math.nan)
        return errors

    def measure(self, version: Version) -> Readings:
        if not self.motion:
            return {"flicker": None}
        return {"flicker": compare(self._errors(version), self.baseline)}
