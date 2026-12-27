"""Where the time of a run goes."""

from __future__ import annotations

import time
from collections import defaultdict

# Frames left out of the timings, while the GPU, its memory and the decoder settle.
WARM_UP = 50


class Stopwatch:
    """Splits one thread's time into named stages, with nothing left over."""

    def __init__(self) -> None:
        self.restart()

    def restart(self) -> None:
        self.seconds: defaultdict[str, float] = defaultdict(float)
        self.began = self.last = time.perf_counter()

    def lap(self, stage: str) -> None:
        """Book the time since the previous lap to this stage."""
        now = time.perf_counter()
        self.seconds[stage] += now - self.last
        self.last = now

    @property
    def wall(self) -> float:
        return self.last - self.began
