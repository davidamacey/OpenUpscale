"""Pictures of a file in showing order, each with its time."""

from __future__ import annotations

import heapq
from collections import deque
from fractions import Fraction
from typing import TYPE_CHECKING

import av
from job import Source

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from pathlib import Path

    from measure import Stopwatch

# H.264 allows no more than this many frames between storing order and showing order.
MAX_REORDER = 16
DECODE_THREADS = 4


def in_order(frames: Iterator[av.VideoFrame]) -> Iterator[tuple[av.VideoFrame, int]]:
    """Each frame with its time. Frames arrive in showing order, but AVI has no showing times, so with
    B-frames the decoder's guesses are right as a set and swapped between neighbours."""
    held: deque[av.VideoFrame] = deque()
    times: list[int] = []
    for frame in frames:
        held.append(frame)
        heapq.heappush(times, frame.pts)
        if len(held) > MAX_REORDER:
            yield held.popleft(), heapq.heappop(times)
    while held:
        yield held.popleft(), heapq.heappop(times)


def decode(path: Path, watch: Stopwatch) -> Generator[tuple[av.VideoFrame, int, Source]]:
    with av.open(str(path)) as reader:
        video = reader.streams.video[0]
        # Decode several frames at once as well as several slices. The frames themselves do not change.
        video.codec_context.thread_type = "AUTO"
        # Several times faster than any engine already, and gentle on a shared machine.
        video.codec_context.thread_count = DECODE_THREADS
        rate = video.average_rate or Fraction(30000, 1001)
        total = video.frames or None
        if total is None and reader.duration:
            total = round(reader.duration / av.time_base * rate)
        source = Source(rate, video.time_base, total)
        for frame, pts in in_order(reader.decode(video)):
            watch.lap("decode")
            yield frame, pts, source
        watch.lap("decode")
