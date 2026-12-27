"""The finished video file: one encode, on the card where possible, with every time kept."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import av
from av.codec.hwaccel import HWAccel

if TYPE_CHECKING:
    from job import Job, Source

LOG = logging.getLogger("openupscale.runner")
BT709 = 1
LIMITED_RANGE = 1
# Join the CUDA context that PyTorch made instead of asking for one with other flags, which fails.
SHARED_CONTEXT = {"primary_ctx": "0", "current_ctx": "1"}


class Picture(Protocol):
    """A finished picture, wherever it is."""

    def frame(self, on_card: bool) -> av.VideoFrame: ...


@dataclass(frozen=True)
class Encoder:
    name: str
    codec: str
    pixel_format: str
    options: dict[str, str]

    @property
    def on_card(self) -> bool:
        return self.pixel_format == "cuda"


def encoders(job: Job, on_card: bool) -> list[Encoder]:
    """What to try, best first."""
    if job.lossless:
        return [Encoder("ffv1", "ffv1", "yuv420p", {})]
    quality = str(job.quality)
    nvenc = {"preset": "p6", "rc": "vbr", "cq": quality, "b": "0"}
    x265 = {"preset": "medium", "crf": quality, "x265-params": "log-level=error"}
    choices = [Encoder("x265", "libx265", "yuv420p", x265)]
    if job.nvenc:
        choices.insert(0, Encoder("nvenc-cpu", "hevc_nvenc", "yuv420p", nvenc))
        if on_card:
            choices.insert(0, Encoder("nvenc-gpu", "hevc_nvenc", "cuda", nvenc))
    return choices


class VideoFile:
    """Opens with the first picture, with the first encoder that takes it."""

    def __init__(self, job: Job, source: Source, choices: list[Encoder]) -> None:
        self.job = job
        self.source = source
        self.choices = choices
        self.used: Encoder | None = None
        # Why better encoders were not used.
        self.reasons: list[str] = []
        self._writer: Any = None
        self._stream: Any = None
        # Pictures whose packet is not out yet, by time.
        self._reading: dict[int, Picture] = {}

    def close(self) -> None:
        if self._writer:
            self._writer.close()

    def _open(self, encoder: Encoder) -> None:
        self._writer = av.open(str(self.job.target), "w")
        hwaccel = HWAccel("cuda", device="0", options=SHARED_CONTEXT) if encoder.on_card else None
        self._stream = self._writer.add_stream(
            encoder.codec, rate=self.source.rate, options=encoder.options, hwaccel=hwaccel
        )
        context = self._stream.codec_context
        context.width, context.height = self.job.width, self.job.height
        context.pix_fmt = encoder.pixel_format
        context.time_base = self.source.time_base
        context.sample_aspect_ratio = 1
        context.colorspace = BT709
        context.color_range = LIMITED_RANGE

    def _encode(self, picture: Picture, pts: int, encoder: Encoder) -> None:
        frame = picture.frame(encoder.on_card)
        frame.pts, frame.time_base = pts, self.source.time_base
        # NVENC reads the picture after this call too. Without this, PyTorch would give its memory to the next
        # picture, and the file would hold torn or repeated ones.
        self._reading[pts] = picture
        self._mux(self._stream.encode(frame))

    def _mux(self, packets: list[av.Packet]) -> None:
        for packet in packets:
            self._reading.pop(packet.pts, None)
        self._writer.mux(packets)

    def write(self, picture: Picture, pts: int) -> None:
        if self.used:
            self._encode(picture, pts, self.used)
            return
        for encoder in self.choices:
            try:
                self._open(encoder)
                self._encode(picture, pts, encoder)
            except (av.FFmpegError, RuntimeError, ValueError) as error:
                self._writer.close()
                self._writer = None
                self.reasons.append(f"{encoder.name}: {error}")
                LOG.warning("cannot encode with %s", self.reasons[-1])
                continue
            self.used = encoder
            return
        raise RuntimeError(f"no encoder works: {'; '.join(self.reasons)}")

    def finish(self) -> None:
        """Write what the encoder still holds."""
        self._mux(self._stream.encode(None))
        self._reading.clear()
