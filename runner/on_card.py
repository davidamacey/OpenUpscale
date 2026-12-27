"""Everything between decoding and encoding on the graphics card, without a copy back.

The three threads each have a CUDA stream of their own, so that the card can prepare one picture, upscale
another and finish a third at the same time. Calls return before the work is done: a picture handed from one
thread to the next carries the event that marks it finished.
"""

from __future__ import annotations

import statistics
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import av
import colour
import cvcuda
import numpy as np
import nvdec
import torch
from checked import Checked
from checks import check_brightness
from decode import decode
from engines import make_engine
from grain import film_grain
from measure import WARM_UP

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from job import EngineOptions, Job, Source
    from measure import Stopwatch

PLANAR_420 = ("yuv420p", "yuvj420p")
FULL_RANGE = 2
PITCH = 256
P010_SHIFT = 6


class StageTimes:
    """How long the card spent on each stage of one stream, without waiting for it."""

    def __init__(self) -> None:
        self._open: deque[tuple[str, Any, Any]] = deque()
        self._spent: defaultdict[str, list[float]] = defaultdict(list)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        began, ended = (torch.cuda.Event(enable_timing=True) for _ in range(2))
        began.record()
        yield
        ended.record()
        self._open.append((name, began, ended))
        while self._open and self._open[0][2].query():
            self._close()

    def _close(self) -> None:
        name, began, ended = self._open.popleft()
        self._spent[name].append(began.elapsed_time(ended))

    def report(self) -> dict[str, float]:
        """Milliseconds per picture, the median, which start-up and other programs disturb least."""
        while self._open:
            self._open[0][2].synchronize()
            self._close()
        return {name: round(statistics.median(ms), 3) for name, ms in self._spent.items()}


@dataclass(frozen=True)
class HandedOver:
    """A picture made on one stream, for use on another."""

    tensor: Any
    ready: Any

    @classmethod
    def make(cls, tensor: Any) -> HandedOver:
        return cls(tensor, torch.cuda.current_stream().record_event())

    def take(self) -> Any:
        stream = torch.cuda.current_stream()
        stream.wait_event(self.ready)
        # Keeps the memory from being reused before this stream is done with it.
        self.tensor.record_stream(stream)
        return self.tensor


@dataclass(frozen=True)
class Upscaled:
    picture: HandedOver
    # How far the mean brightness (0-255) is from the source's.
    shift: Any


@dataclass(frozen=True)
class CardPicture:
    """Brightness, and colour at half the size in pairs, on the card. In memory of its own, never reused: NVENC
    still reads a picture after the call that hands it over, and the frame keeps the memory until then."""

    y: Any
    uv: Any

    def frame(self, on_card: bool) -> av.VideoFrame:
        """NV12, or P010, which keeps 10 bits at the top of 16. Off the card: the same in three planes."""
        deep = self.y.dtype == torch.uint16
        height, width = self.y.shape
        if on_card:
            return av.VideoFrame.from_dlpack(
                (self.y, self.uv), format="p010le" if deep else "nv12",
                width=width, height=height, current_ctx=True,
            )  # fmt: skip
        flat = torch.cat((self.y.flatten(), self.uv.movedim(-1, 0).flatten())).cpu().numpy()
        flat = flat.reshape(-1, width)
        if deep:
            return av.VideoFrame.from_ndarray(flat >> P010_SHIFT, format="yuv420p10le")
        return av.VideoFrame.from_ndarray(flat, format="yuv420p")


def for_encoder(y: Any, colour_planes: Any, bits: int) -> CardPicture:
    """One new block of memory, as NVENC reads it: the colour right below the brightness, and rows on steps
    of PITCH bytes."""
    height, width = y.shape
    if bits == 8:
        kind, row = torch.uint8, -(-width // PITCH) * PITCH
    else:
        kind, row = torch.uint16, -(-width * 2 // PITCH) * PITCH // 2
        y, colour_planes = y * 2**P010_SHIFT, colour_planes * 2**P010_SHIFT
    block = torch.empty((height * 3 // 2, row), dtype=kind, device=y.device)
    luma = block[:height, :width]
    chroma = block[height:].view(height // 2, row // 2, 2)[:, : width // 2]
    luma.copy_(y)
    chroma.copy_(colour_planes)
    return CardPicture(luma, chroma)


def planes(frame: av.VideoFrame) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
    """The picture as one run of bytes, and where in it each plane starts, with its height and width."""
    height, width = frame.height, frame.width
    if frame.format.name in PLANAR_420 and height % 2 == 0 and width % 2 == 0:
        small = height // 2, width // 2
    else:
        # Rare shapes and depths: let swscale bring the colour to full size first.
        frame = frame.reformat(format="yuv444p")
        small = height, width
    start_v = height * width + small[0] * small[1]
    parts = [(0, height, width), (height * width, *small), (start_v, *small)]
    return frame.to_ndarray().reshape(-1), parts


def lanczos(rgb: Any, height: int, width: int, stream: Any) -> Any:
    """stream: CV-CUDA's name for the current one."""
    if rgb.shape[2:] == (height, width):
        return rgb
    source = rgb.permute(0, 2, 3, 1).contiguous()
    target = torch.empty((1, height, width, 3), device=rgb.device)
    cvcuda.hq_resize_into(
        dst=cvcuda.as_tensor(target, "NHWC"),
        src=cvcuda.as_tensor(source, "NHWC"),
        antialias=True,
        interpolation=cvcuda.Interp.LANCZOS,
        stream=stream,
    )
    return target.permute(0, 3, 1, 2)


class OnCard:
    on_card = True
    warm_up = WARM_UP

    def __init__(self, job: Job, options: EngineOptions) -> None:
        self.job = job
        self.options = options
        self.decode = "cpu"
        # Why the CPU decoded.
        self.decode_fell_back: str | None = None
        self.device = torch.device("cuda:0")
        # Nothing here is worth more than one thread of the CPU, and idle helpers would still use many.
        torch.set_num_threads(1)
        self.engine: Any = None
        # Reading, upscaling and writing.
        self._streams = [torch.cuda.Stream(self.device) for _ in range(3)]
        self._times = [StageTimes() for _ in range(3)]
        self._cv_stream = cvcuda.as_stream(self._streams[2])
        self._random = torch.Generator(self.device)

    @property
    def model(self) -> str:
        return self.engine.route if self.engine else "none"

    def pictures(self, watch: Stopwatch) -> Generator[tuple[Any, int, Source]]:
        # FFmpeg joins the CUDA context of this thread, which PyTorch sets on its first call.
        torch.cuda.synchronize()
        self.decode_fell_back = nvdec.why_not(self.job)
        self.decode = "cpu" if self.decode_fell_back else "nvdec"
        watch.lap("trial")
        if self.decode_fell_back:
            return decode(self.job, watch, self.job.filters)
        return nvdec.decode_on_card(self.job, watch)

    def prepare(
        self, frame: av.VideoFrame | nvdec.CardFrame, lap: Callable[[str], None]
    ) -> HandedOver:
        times = self._times[0]
        with torch.cuda.stream(self._streams[0]):
            if isinstance(frame, nvdec.CardFrame):
                y, u, v = frame.y, frame.uv[..., 0], frame.uv[..., 1]
                for plane in (frame.y, frame.uv):
                    # Made on another stream, which would use the memory again before this one has read it.
                    plane.record_stream(self._streams[0])
            else:
                data, parts = planes(frame)
                pinned = torch.from_numpy(data).pin_memory()
                with times.stage("upload"):
                    flat = pinned.to(self.device, non_blocking=True)
                y, u, v = (flat[at : at + h * w].view(h, w) for at, h, w in parts)
            with times.stage("colour_in"):
                full = frame.color_range == FULL_RANGE
                rgb = colour.to_rgb(torch, y.float(), u.float(), v.float(), self.job.matrix, full)
                rgb = torch.rot90(rgb, self.job.turn // 90, (1, 2))
            made = HandedOver.make(rgb[None])
        lap("colour_in")
        return made

    def upscale(
        self, pictures: Iterator[HandedOver], lap: Callable[[str], None]
    ) -> Iterator[Upscaled]:
        for picture in pictures:
            yield self._upscale_one(picture, lap)

    def _upscale_one(self, picture: HandedOver, lap: Callable[[str], None]) -> Upscaled:
        times = self._times[1]
        with torch.no_grad(), torch.cuda.stream(self._streams[1]):
            rgb = picture.take()
            if self.engine is None:
                height, width = rgb.shape[2:]
                self.engine = make_engine(self.job.engine, self.options, width, height)
                lap("load")
            with times.stage("model"):
                out = self.engine(rgb)
            with times.stage("check"):
                out = out.float().clamp(0, 1)
                shift = (out.mean() - rgb.mean()).abs() * 255
            made = Upscaled(HandedOver.make(out), shift)
        lap("model")
        return made

    def finish(self, upscaled: Upscaled, number: int, lap: Callable[[str], None]) -> CardPicture:
        times, stream = self._times[2], self._streams[2]
        height, width = self.job.height, self.job.width
        with torch.no_grad(), torch.cuda.stream(stream):
            rgb = upscaled.picture.take()
            with times.stage("resize"):
                rgb = lanczos(rgb, height, width, self._cv_stream)
            with times.stage("colour_out"):
                grain = self._grain(height, width, number) if self.job.grain else 0.0
                made = for_encoder(
                    *colour.to_nv12(torch, rgb[0], self.job.bits, grain), self.job.bits
                )
        lap("finish")
        # The encoder reads the memory outside this stream, so the picture must be done.
        stream.synchronize()
        lap("wait_gpu")
        check_brightness(upscaled.shift.item(), number)
        return made

    def _grain(self, height: int, width: int, number: int) -> Any:
        # The number of the picture as the seed: the same run gives the same file.
        self._random.manual_seed(number)
        noise = torch.randn((height, width), generator=self._random, device=self.device)
        return film_grain(torch, noise)

    def report(self) -> dict:
        """What the card did, per picture, and the memory PyTorch took."""
        stages: dict[str, float] = {}
        for times in self._times:
            stages.update(times.report())
        engine = self.engine
        return {
            "decode_fell_back": self.decode_fell_back,
            "card_ms": stages,
            "check": engine.comparison.report() if isinstance(engine, Checked) else None,
            "model_fell_back": engine.reasons if isinstance(engine, Checked) else [],
            "torch_memory_mb": round(torch.cuda.max_memory_reserved() / 2**20),
        }


def card_uuid() -> str:
    return f"GPU-{torch.cuda.get_device_properties(0).uuid}"
