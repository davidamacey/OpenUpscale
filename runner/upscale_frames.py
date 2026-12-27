#!/usr/bin/env python3
"""Run one upscaling model over a video, frame by frame, keeping every timestamp.

Picture only: openupscale.sh repairs motion before this and adds audio, subtitles, the final size and the
final encode afterwards, the same way for every engine.
"""

from __future__ import annotations

import argparse
import heapq
import json
import logging
import sys
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import av
import numpy as np
from av.video.reformatter import VideoReformatter
from measure import WARM_UP, Stopwatch

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

LOG = logging.getLogger("openupscale.runner")
MATRICES = {"bt601": "itu601", "bt709": "itu709"}
# Mean brightness difference (0-255) between a frame and its upscaled copy that means a broken engine.
MAX_BRIGHTNESS_SHIFT = 25.0
# H.264 allows no more than this many frames between storing order and showing order.
MAX_REORDER = 16
SPANDREL_WEIGHTS = {
    "span": "2xLiveActionV1_SPAN_490000.pth",
    "x2plus": "RealESRGAN_x2plus.pth",
    "anime": "realesr-animevideov3.pth",
    "general": "realesr-general-x4v3.pth",
}
VSR_QUALITY = {"vsr": "HIGH", "vsr-ultra": "ULTRA"}
ENCODER = ("libx264", {"crf": "10", "preset": "veryfast"})
LOSSLESS = ("ffv1", {})
ENGINES = ("copy", *SPANDREL_WEIGHTS, *VSR_QUALITY)


@dataclass(frozen=True)
class Job:
    source: Path
    target: Path
    engine: str
    models: Path
    matrix: str = "bt601"
    device: str = "cuda"
    # Wait for the GPU after every stage, so that each stage's time is its own. Slower.
    profile: bool = False
    # Write FFV1 with the pictures the encoder would get, to compare two runs exactly.
    lossless: bool = False


@dataclass(frozen=True)
class Upscaled:
    """A batch of pictures (number, height, width, 3; 8-bit)."""

    pictures: np.ndarray
    # Per picture, how far the mean brightness (0-255) is from the source's.
    shifts: np.ndarray


class Engine(Protocol):
    """Turns a batch of RGB pictures (number, height, width, 3; 8-bit) into larger ones, booking its time
    with lap."""

    def __call__(self, rgb: np.ndarray, lap: Callable[[str], None]) -> Upscaled: ...


class Copy:
    """No model. Exercises decode and encode on a machine without a GPU."""

    def __call__(self, rgb: np.ndarray, lap: Callable[[str], None]) -> Upscaled:
        lap("model")
        return Upscaled(rgb, np.zeros(len(rgb)))


class TorchEngine:
    """The way to the GPU and back, which every model shares."""

    def __init__(self, torch, device: str, dtype, profile: bool) -> None:
        self.torch = torch
        self.device = device
        self.dtype = dtype
        self.profile = profile and device != "cpu"

    def run(self, batch):
        """From (number, 3, height, width) in 0 to 1 to the same, larger."""
        raise NotImplementedError

    def __call__(self, rgb: np.ndarray, lap: Callable[[str], None]) -> Upscaled:
        torch = self.torch

        def done(stage: str) -> None:
            # GPU calls return before the work is done, so a stage's own time needs a wait.
            if self.profile:
                torch.cuda.synchronize()
            lap(stage)

        with torch.no_grad():
            source = torch.from_numpy(rgb).to(self.device)
            # permute() only changes the view; NVIDIA VSR refuses a tensor that is not contiguous in memory.
            batch = source.permute(0, 3, 1, 2).contiguous().to(self.dtype) / 255
            done("upload")
            # Back to full precision before scaling: half has steps of 1/8 near 255, which would round twice.
            out = self.run(batch).float().clamp(0, 1) * 255
            done("model")
            whole = (1, 2, 3)
            # Before rounding, so that a "not a number" from the model reaches the check.
            shifts = (out.mean(whole) - source.mean(whole, dtype=torch.float)).abs()
            out = out.permute(0, 2, 3, 1).round().byte().contiguous()
            done("check")
            result = Upscaled(out.cpu().numpy(), shifts.cpu().numpy())
            done("download")
            return result


def fuse_span(module) -> int:
    """SPAN's Conv3XC blocks work out their final weights again for every frame: do it once, and keep only
    the plain convolution they end in. Returns how many were replaced; other models have none."""
    fused = 0
    for name, child in list(module.named_children()):
        if type(child).__name__ != "Conv3XC":
            fused += fuse_span(child)
        elif not child.has_relu:
            child.update_params()
            setattr(module, name, child.eval_conv)
            fused += 1
    return fused


class Spandrel(TorchEngine):
    """Any image model that Spandrel can load (SPAN, Real-ESRGAN)."""

    def __init__(self, weights: Path, device: str, profile: bool) -> None:
        import torch
        from spandrel import ImageModelDescriptor, ModelLoader

        model = ModelLoader().load_from_file(weights)
        if not isinstance(model, ImageModelDescriptor):
            raise TypeError(f"{weights.name} is not an image model")
        fuse_span(model.model.eval())
        # Fused at full precision above. Half precision is for the GPU only: CPUs are slower with it.
        dtype = torch.half if model.supports_half and device != "cpu" else torch.float
        super().__init__(torch, device, dtype, profile)
        self.run = model.to(device, dtype)


class NvidiaVsr(TorchEngine):
    """NVIDIA Video Super Resolution (nvidia-vfx), at twice the source size."""

    def __init__(self, quality: str, width: int, height: int, profile: bool) -> None:
        import torch
        from nvvfx import VideoSuperRes

        super().__init__(torch, "cuda", torch.float, profile)
        self.effect = VideoSuperRes(quality=VideoSuperRes.QualityLevel[quality])
        self.effect.output_width = width * 2
        self.effect.output_height = height * 2
        # Each load() leaks host memory, so there is one per process, and one process per file.
        self.effect.load()

    def run(self, batch):
        torch = self.torch
        # One picture at a time. The effect reuses its output buffer on the next call, hence the clone.
        return torch.stack([torch.from_dlpack(self.effect.run(p).image).clone() for p in batch])


def make_engine(job: Job, width: int, height: int) -> Engine:
    if job.engine == "copy":
        return Copy()
    if job.engine in SPANDREL_WEIGHTS:
        return Spandrel(job.models / SPANDREL_WEIGHTS[job.engine], job.device, job.profile)
    return NvidiaVsr(VSR_QUALITY[job.engine], width, height, job.profile)


def peak_vram_mb(name: str) -> int | None:
    """What PyTorch reserved at most. NVIDIA VSR also holds memory of its own, which this cannot see."""
    if name == "copy":
        return None
    import torch

    return round(torch.cuda.max_memory_reserved() / 2**20)


def check_brightness(shifts: np.ndarray, first: int) -> None:
    """NVIDIA VSR has returned all-black frames without an error on some cards."""
    for number, shift in enumerate(shifts, first):
        # Written so that "not a number" fails too.
        if not shift <= MAX_BRIGHTNESS_SHIFT:
            raise RuntimeError(
                f"frame {number}: brightness moved by {shift:.0f} of 255, engine output is wrong"
            )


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


def upscale(job: Job) -> dict:
    """Write the upscaled picture of source to target and return frame count and time per stage."""
    colorspace = MATRICES[job.matrix]
    watch = Stopwatch()
    count = 0
    engine: Engine | None = None
    # One converter each way for the whole run: frame.reformat() sets up a new one, with threads, per frame.
    to_rgb, to_yuv = VideoReformatter(), VideoReformatter()
    with av.open(str(job.source)) as reader, av.open(str(job.target), "w") as writer:
        video = reader.streams.video[0]
        # Decode several frames at once as well as several slices. The frames themselves do not change.
        video.codec_context.thread_type = "AUTO"
        rate = video.average_rate or Fraction(30000, 1001)
        codec, options = LOSSLESS if job.lossless else ENCODER
        stream = writer.add_stream(codec, rate=rate, options=options)
        stream.codec_context.pix_fmt = "yuv420p"
        stream.codec_context.time_base = video.time_base
        # 1 is BT.709, 6 is BT.601 (SMPTE 170M), as numbered by the video standards.
        stream.codec_context.colorspace = 1 if job.matrix == "bt709" else 6
        for frame, pts in in_order(reader.decode(video)):
            watch.lap("decode")
            rgb = to_rgb.reformat(frame, format="rgb24", src_colorspace=colorspace).to_ndarray()
            watch.lap("colour_in")
            if engine is None:
                engine = make_engine(job, frame.width, frame.height)
                watch.lap("load")
            upscaled = engine(rgb[None], watch.lap)
            check_brightness(upscaled.shifts, count)
            result = upscaled.pictures[0]
            if count == 0:
                stream.codec_context.height, stream.codec_context.width = result.shape[:2]
            picture = av.VideoFrame.from_numpy_buffer(result, format="rgb24")
            output = to_yuv.reformat(picture, format="yuv420p", dst_colorspace=colorspace)
            output.pts, output.time_base = pts, frame.time_base
            watch.lap("colour_out")
            writer.mux(stream.encode(output))
            watch.lap("encode")
            count += 1
            if count == WARM_UP:
                watch.restart()
        if not count:
            raise RuntimeError(f"no video frames in {job.source}")
        writer.mux(stream.encode(None))
        watch.lap("encode")
    timed_frames = count - WARM_UP if count > WARM_UP else count
    return {
        "engine": job.engine,
        "frames": count,
        "timed_frames": timed_frames,
        "fps": round(timed_frames / watch.wall, 2),
        "wall_seconds": round(watch.wall, 3),
        **{f"{stage}_seconds": round(spent, 3) for stage, spent in watch.seconds.items()},
        "peak_vram_mb": peak_vram_mb(job.engine),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=ENGINES, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path("/models"))
    parser.add_argument(
        "--matrix", choices=MATRICES, default="bt601", help="colour matrix of the source"
    )
    parser.add_argument("--device", default="cuda", help="cpu works for Spandrel engines, slowly")
    parser.add_argument(
        "--profile", action="store_true", help="time each GPU stage on its own (slower)"
    )
    parser.add_argument(
        "--lossless", action="store_true", help="write FFV1, to compare pictures exactly"
    )
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    try:
        report = upscale(
            Job(
                source=args.input,
                target=args.output,
                engine=args.engine,
                models=args.models,
                matrix=args.matrix,
                device=args.device,
                profile=args.profile,
                lossless=args.lossless,
            )
        )
    except (OSError, RuntimeError, TypeError, av.FFmpegError):
        LOG.exception("upscaling %s with %s failed", args.input, args.engine)
        args.output.unlink(missing_ok=True)
        return 1
    sys.stdout.write(json.dumps(report) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
