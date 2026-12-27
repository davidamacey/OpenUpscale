"""Pictures of a file in showing order, repaired and each with its time."""

from __future__ import annotations

import heapq
import logging
from collections import deque
from fractions import Fraction
from typing import TYPE_CHECKING, Any

import av
from av.filter import Graph
from job import Source

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from av.codec.hwaccel import HWAccel
    from job import Job
    from measure import Stopwatch

LOG = logging.getLogger("openupscale.decode")
# H.264 allows no more than this many frames between storing order and showing order.
MAX_REORDER = 16
DECODE_THREADS = 4


class CardDecodeFailed(RuntimeError):
    """The card gave up in the middle of a file: do it again with the CPU."""


def whole_pictures(
    reader: av.container.InputContainer, video: av.VideoStream
) -> Iterator[av.VideoFrame]:
    """Every picture that can be decoded. A damaged packet costs its picture and not the file, as in ffmpeg; in the
    last few packets it also costs those the decoder's threads still hold."""
    rejected = 0
    for packet in reader.demux(video):
        try:
            made = packet.decode()
        except av.error.InvalidDataError:
            rejected += 1
            continue
        yield from made
    if rejected:
        # upscale.py in the web app's worker looks for this line.
        LOG.warning("%d damaged packet%s left out", rejected, " was" if rejected == 1 else "s were")


def in_order[T](pictures: Iterator[tuple[T, int]]) -> Iterator[tuple[T, int]]:
    """Each picture with its time. They arrive in showing order, but AVI has no showing times, so with
    B-frames the decoder's guesses are right as a set and swapped between neighbours."""
    held: deque[T] = deque()
    times: list[int] = []
    for picture, pts in pictures:
        held.append(picture)
        heapq.heappush(times, pts)
        if len(held) > MAX_REORDER:
            yield held.popleft(), heapq.heappop(times)
    while held:
        yield held.popleft(), heapq.heappop(times)


class Filters:
    """A chain of ffmpeg filters, such as "fieldmatch=order=tff,decimate"."""

    def __init__(self, chain: str, video: av.VideoStream) -> None:
        context = video.codec_context
        self._graph = Graph()
        self._graph.threads = DECODE_THREADS
        # With the frame rate, which decimate asks for and add_buffer() cannot give.
        self._input = last = self._graph.add(
            "buffer",
            f"video_size={context.width}x{context.height}:pix_fmt={context.pix_fmt}:time_base={video.time_base}"
            f":frame_rate={video.guessed_rate or video.average_rate}:colorspace={int(context.colorspace)}:range={int(context.color_range)}",
        )
        for step in chain.split(","):
            name, _, options = step.partition("=")
            added = self._graph.add(name, options or None)
            last.link_to(added)
            last = added
        self._output = self._graph.add("buffersink")
        last.link_to(self._output)
        self._graph.configure()

    def _ready(self) -> Iterator[av.VideoFrame]:
        while True:
            try:
                yield self._output.pull()
            except (av.error.BlockingIOError, av.error.EOFError):
                return

    def __call__(
        self, pictures: Iterator[tuple[av.VideoFrame, int]]
    ) -> Iterator[tuple[av.VideoFrame, int]]:
        for picture, pts in pictures:
            picture.pts = pts
            self._input.push(picture)
            for made in self._ready():
                yield made, made.pts
        self._input.push(None)
        for made in self._ready():
            yield made, made.pts


def decode(
    job: Job,
    watch: Stopwatch,
    chain: str = "",
    hwaccel: HWAccel | None = None,
    take: Callable[[av.VideoFrame], Any] = lambda frame: frame,
) -> Generator[tuple[Any, int, Source]]:
    """chain: filters for the pictures. take: called with each picture as it leaves the decoder, and gives what
    is passed on; a card needs its few buffers back at once."""
    with av.open(str(job.source), hwaccel=hwaccel) as reader:
        video = reader.streams.video[0]
        if hwaccel is None:
            # Decode several frames at once as well as several slices. The frames themselves do not change.
            video.codec_context.thread_type = "AUTO"
            # Several times faster than any engine already, and gentle on a shared machine.
            video.codec_context.thread_count = DECODE_THREADS
        rate = video.average_rate or Fraction(30000, 1001)
        total = video.frames or None
        if total is None and reader.duration:
            total = round(reader.duration / av.time_base * rate)
        # What the card says is damaged is left to the CPU, from the beginning.
        frames = reader.decode(video) if hwaccel else whole_pictures(reader, video)
        pictures = in_order((take(frame), frame.pts) for frame in frames)
        time_base = Fraction(video.time_base)
        if chain:
            pictures = Filters(chain, video)(pictures)
        source: Source | None = None
        for picture, pts in pictures:
            if source is None:
                # A filter may count time in smaller steps than the file does.
                time_base = Fraction(picture.time_base) if chain else time_base
                source = Source(rate * job.yields, time_base, total and round(total * job.yields))
            watch.lap("decode")
            yield picture, pts, source
        watch.lap("decode")
