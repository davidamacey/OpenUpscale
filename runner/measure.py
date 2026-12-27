"""Where the time of a run goes, and how much of it is left."""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import TextIO

# Frames left out of the timings, while the GPU, its memory and the decoder settle.
WARM_UP = 50
# Seconds between progress lines: on a terminal, and in a log.
TERMINAL_S = 1
LOG_S = 10


class Stopwatch:
    """Splits one thread's time into named stages, with nothing left over."""

    def __init__(self) -> None:
        self.frames = self.skipped = 0
        self.warm_up = WARM_UP
        self.warm = False
        self.seconds: defaultdict[str, float] = defaultdict(float)
        self.began = self.last = time.perf_counter()
        self._latest = ("", 0.0)

    def lap(self, stage: str) -> None:
        """Book the time since the previous lap to this stage."""
        now = time.perf_counter()
        self._latest = (stage, now - self.last)
        self.seconds[stage] += now - self.last
        self.last = now

    def start(self, frames: int) -> None:
        """Call before the work on some frames. Timing starts over once the warm-up is behind, but the wait for
        these frames, the latest lap, counts: it can be that for a whole window of them."""
        if not self.warm and self.frames >= self.warm_up:
            self.warm, self.skipped = True, self.frames
            stage, waited = self._latest
            self.seconds = defaultdict(float, {stage: waited})
            self.began = self.last - waited
        self.frames += frames

    @property
    def timed_frames(self) -> int:
        return self.frames - self.skipped

    @property
    def wall(self) -> float:
        return self.last - self.began

    def report(self) -> dict[str, float]:
        return {stage: round(spent, 3) for stage, spent in self.seconds.items()}


class Progress:
    """One line, redrawn in place, with speed and time left. A log gets it rarely and as a single line."""

    def __init__(
        self, total: int | None, out: TextIO, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.total = total
        self.out = out
        self.clock = clock
        self.every = TERMINAL_S if out.isatty() else LOG_S
        self.began: float | None = None
        self.drawn: float | None = None
        self.first = 0

    def update(self, done: int) -> None:
        now = self.clock()
        if self.began is None:
            # The first pictures also paid for loading the model, so count from after them.
            self.began, self.first = now, done
        elif now - (self.drawn or self.began) >= self.every:
            self.drawn = now
            self._draw(done, (done - self.first) / (now - self.began))

    def _draw(self, done: int, fps: float) -> None:
        line = f"frame {done}, {fps:.1f} fps"
        if self.total:
            share = min(100, 100 * done // self.total)
            left = timedelta(seconds=round(max(0, self.total - done) / fps))
            line = f"frame {done} of {self.total} ({share}%), {fps:.1f} fps, {left} left"
        # Padded, so that a shorter line covers the one before it.
        self.out.write(f"\r{line:<70}")
        self.out.flush()

    def close(self) -> None:
        if self.drawn is not None:
            self.out.write("\n")
            self.out.flush()
