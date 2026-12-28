"""The finished video file: one encode, on the card where possible, with every time kept."""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import av
from av.codec.hwaccel import HWAccel

if TYPE_CHECKING:
    from pathlib import Path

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
    # The way there, as reports name it.
    name: str
    codec: str
    pixel_format: str
    options: dict[str, str]

    @property
    def on_card(self) -> bool:
        return self.pixel_format == "cuda"

    @property
    def makes(self) -> str:
        """The kind of video that comes out."""
        return next((kind for kind, codec in NVENC.items() if codec == self.codec), self.codec)


NVENC = {"hevc": "hevc_nvenc", "h264": "h264_nvenc", "av1": "av1_nvenc"}
# The name in reports, the encoder that needs no card, and its options besides the quality.
ON_CPU: dict[str, tuple[str, str, dict[str, str]]] = {
    "hevc": ("x265", "libx265", {"preset": "medium", "x265-params": "log-level=error"}),
    "h264": ("x264", "libx264", {"preset": "medium"}),
    "av1": ("svtav1", "libsvtav1", {"preset": "6"}),
}
CODECS = (*NVENC, "av1-cpu")
# The words as each encoder's own number, which do not compare. Measured: docs/encoding.md.
QUALITY: dict[str, dict[str, int]] = {
    "hevc_nvenc": {"smaller": 31, "balanced": 27, "best": 23},
    "h264_nvenc": {"smaller": 30, "balanced": 26, "best": 22},
    # Not measured, for want of a card: HEVC's numbers on AV1's longer scale (63 steps, not 51).
    "av1_nvenc": {"smaller": 38, "balanced": 33, "best": 28},
    "libx265": {"smaller": 24, "balanced": 20, "best": 17},
    "libx264": {"smaller": 23, "balanced": 19, "best": 16},
    "libsvtav1": {"smaller": 34, "balanced": 25, "best": 19},
}
# From here on one encoder of the card is slower than the fast models, so cards with several share each picture
# out. It costs a little quality; with one encoder it does nothing.
SPLIT_FROM_LINES = 2112


def number(codec: str, quality: str) -> str:
    """The encoder's own number for smaller, balanced or best; a number stays what it is."""
    return str(QUALITY[codec].get(quality, quality))


def nvenc_options(codec: str, job: Job) -> list[dict[str, str]]:
    """What to ask NVENC for, best first. Lookahead, a second pass, adaptive quantization, more B-frames and the UHQ
    tuning gave no smaller file at the same quality on upscaled video: docs/encoding.md."""
    options = {"preset": "p6", "rc": "vbr", "cq": number(codec, job.quality), "b": "0"}
    if codec != "h264_nvenc" and job.height >= SPLIT_FROM_LINES:
        return [{**options, "split_encode_mode": "1"}, options]
    return [options]


def encoders(job: Job, on_card: bool) -> list[Encoder]:
    """What to try, best first. Only trying tells what a card can do."""
    planar, semiplanar = ("yuv420p", "nv12") if job.bits == 8 else ("yuv420p10le", "p010le")
    if job.lossless:
        return [Encoder("ffv1", "ffv1", planar, {})]
    choices = []
    if job.nvenc and job.codec in NVENC:
        # Only recent cards encode AV1. HEVC on the card is next best: far faster than AV1 on the CPU.
        for kind in ("av1", "hevc") if job.codec == "av1" else (job.codec,):
            codec = NVENC[kind]
            ways = [("nvenc-cpu", semiplanar)]
            if on_card:
                ways.insert(0, ("nvenc-gpu", "cuda"))
            choices += [
                Encoder(way, codec, pixels, options)
                for way, pixels in ways
                for options in nvenc_options(codec, job)
            ]
    name, codec, options = ON_CPU[job.codec.removesuffix("-cpu")]
    return [
        *choices,
        Encoder(name, codec, planar, {**options, "crf": number(codec, job.quality)}),
    ]


class Program:
    """The ffmpeg program with an encoder that this process does not have: x264 and x265 are under the GPL, and the image
    from Docker Hub keeps them apart from NVIDIA's libraries (docs/licences.md)."""

    def __init__(self, encoder: Encoder, target: Path) -> None:
        colours = ["-colorspace", "bt709", "-color_range", "tv"]
        options = [part for name, value in encoder.options.items() for part in (f"-{name}", value)]
        self._child = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", *colours, "-f", "nut", "-copyts", "-i", "pipe:0",
             "-map", "0:v:0", "-vf", "setsar=1", "-c:v", encoder.codec, "-pix_fmt", encoder.pixel_format, *options, *colours,
             "-fps_mode", "passthrough", "-enc_time_base", "demux", str(target)],
            stdin=subprocess.PIPE,
        )  # fmt: skip
        self.input = self._child.stdin

    def close(self) -> None:
        """Without its end of file the program would wait for ever."""
        if not self.input.closed:
            try:
                self.input.close()
            except BrokenPipeError:
                LOG.warning("ffmpeg ended early")
        self._child.wait()

    def finish(self) -> None:
        self.close()
        if self._child.returncode:
            raise RuntimeError(f"ffmpeg could not encode the video: exit {self._child.returncode}")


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
        self._program: Program | None = None
        # Pictures whose packet is not out yet, by time.
        self._reading: dict[int, Picture] = {}

    def close(self) -> None:
        writer, self._writer = self._writer, None
        try:
            if writer:
                writer.close()
        except (av.FFmpegError, OSError) as error:
            # Its other end is gone, and that has been said.
            if not self._program:
                raise
            LOG.warning("ffmpeg ended early: %s", error)
        finally:
            if self._program:
                self._program.close()

    def _open(self, encoder: Encoder) -> None:
        codec, options = encoder.codec, encoder.options
        self._program = None
        if codec in av.codecs_available:
            self._writer = av.open(str(self.job.target), "w")
        else:
            self._program = Program(encoder, self.job.target)
            self._writer = av.open(self._program.input, "w", format="nut")
            codec, options = "rawvideo", {}
        hwaccel = HWAccel("cuda", device="0", options=SHARED_CONTEXT) if encoder.on_card else None
        self._stream = self._writer.add_stream(
            codec, rate=self.source.rate, options=options, hwaccel=hwaccel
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
            except (av.FFmpegError, OSError, RuntimeError, ValueError) as error:
                self.close()
                self.reasons.append(f"{encoder.name}: {error}")
                LOG.warning("cannot encode with %s", self.reasons[-1])
                continue
            self.used = encoder
            if encoder.codec in NVENC.values() and encoder.makes != self.job.codec:
                LOG.warning("this card cannot encode %s: writing %s", self.job.codec, encoder.makes)
            return
        raise RuntimeError(f"no encoder works: {'; '.join(self.reasons)}")

    def finish(self) -> None:
        """Write what the encoder still holds."""
        self._mux(self._stream.encode(None))
        self._reading.clear()
        if self._program:
            self._writer.close()
            self._writer = None
            self._program.finish()
