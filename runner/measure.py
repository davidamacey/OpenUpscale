"""Where the time of a run goes."""

from __future__ import annotations

import time
from collections import defaultdict

# Frames left out of the timings, while the GPU, its memory and the decoder settle.
WARM_UP = 50


class Stopwatch:
    """Splits one thread's time into named stages, with nothing left over."""

    def __init__(self) -> None:
        self.frames = 0
        self.warm = False
        self._restart()

    def _restart(self) -> None:
        self.skipped = self.frames
        self.seconds: defaultdict[str, float] = defaultdict(float)
        self.began = self.last = time.perf_counter()

    def lap(self, stage: str) -> None:
        """Book the time since the previous lap to this stage."""
        now = time.perf_counter()
        self.seconds[stage] += now - self.last
        self.last = now

    def start(self, frames: int) -> None:
        """Call before the work on some frames. Timing starts over once the warm-up is behind."""
        if not self.warm and self.frames >= WARM_UP:
            self.warm = True
            self._restart()
        self.frames += frames

    @property
    def timed_frames(self) -> int:
        return self.frames - self.skipped

    @property
    def wall(self) -> float:
        return self.last - self.began

    def report(self) -> dict[str, float]:
        return {stage: round(spent, 3) for stage, spent in self.seconds.items()}
