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
import signal
import sys
import time
from collections import deque
from contextlib import closing, nullcontext
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import av
import numpy as np
from av.video.reformatter import VideoReformatter
from measure import Progress, Stopwatch
from overlap import run_overlapped
from sample import Sampler, card_reader

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

BEGAN = time.perf_counter()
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
# Batches that may wait before the model, and again before the encoder.
QUEUE_BATCHES = 3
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
    # Pictures per call of the model. Larger is not always faster: measure first.
    batch: int = 1


@dataclass(frozen=True)
class Upscaled:
    """A batch of pictures (number, height, width, 3; 8-bit). Call ready before reading either array."""

    pictures: np.ndarray
    # Per picture, how far the mean brightness (0-255) is from the source's.
    shifts: np.ndarray
    # Waits until the GPU has finished copying into the arrays.
    ready: Callable[[], None] = lambda: None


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
        self.on_gpu = device != "cpu"
        self.profile = profile and self.on_gpu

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
            source = torch.from_numpy(rgb)
            if self.on_gpu:
                source = source.pin_memory()
            source = source.to(self.device, non_blocking=True)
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
            result = self.download(out, shifts)
            done("download")
            return result

    def download(self, out, shifts) -> Upscaled:
        """Start the copy back and return at once, so that the next batch can start."""
        torch = self.torch
        if not self.on_gpu:
            return Upscaled(out.numpy(), shifts.numpy())
        host = []
        for tensor in (out, shifts):
            # PyTorch keeps freed pinned memory for reuse, and not before a copy into it has finished.
            pinned = torch.empty(tensor.shape, dtype=tensor.dtype, pin_memory=True)
            host.append(pinned.copy_(tensor, non_blocking=True).numpy())
        copied = torch.cuda.Event(blocking=True)
        copied.record()
        return Upscaled(*host, ready=copied.synchronize)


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
        # The order of values in memory that cuDNN's half precision convolutions are fastest with.
        self.layout = torch.channels_last
        # Fused at full precision above. Half precision is for the GPU only: CPUs are slower with it.
        dtype = torch.half if model.supports_half and device != "cpu" else torch.float
        super().__init__(torch, device, dtype, profile)
        self.model = model.to(device, dtype).model.to(memory_format=self.layout)

    def run(self, batch):
        return self.model(batch.to(memory_format=self.layout))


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


def card_sampler(job: Job) -> Sampler | None:
    """NVIDIA's counters for the card the engine runs on; none without a card."""
    if job.engine == "copy" or job.device == "cpu":
        return None
    import torch

    return Sampler(card_reader(f"GPU-{torch.cuda.get_device_properties(0).uuid}"))


def model_route(job: Job) -> str:
    """How the model runs, as the benchmark names it."""
    if job.engine == "copy":
        return "none"
    if job.engine in VSR_QUALITY:
        return "nvidia-vfx"
    return "torch-fp32" if job.device == "cpu" else "torch-fp16"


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


@dataclass(frozen=True)
class Batch:
    """Source pictures (number, height, width, 3; 8-bit RGB), and what the encoder needs to know."""

    pictures: np.ndarray
    times: list[int]
    rate: Fraction
    time_base: Fraction
    # Frames in the whole file, as its header has it or as its length suggests; for progress only.
    total: int | None


@dataclass(frozen=True)
class Finished:
    upscaled: Upscaled
    batch: Batch


def read_batches(job: Job, watch: Stopwatch) -> Generator[Batch]:
    # One converter for the whole run: frame.reformat() sets up a new one, with threads, per frame.
    to_rgb = VideoReformatter()
    with av.open(str(job.source)) as reader:
        video = reader.streams.video[0]
        # Decode several frames at once as well as several slices. The frames themselves do not change.
        video.codec_context.thread_type = "AUTO"
        rate = video.average_rate or Fraction(30000, 1001)
        total = video.frames or None
        if total is None and reader.duration:
            total = round(reader.duration / av.time_base * rate)
        pictures: list[np.ndarray] = []
        times: list[int] = []

        def batch() -> Batch:
            whole = Batch(np.stack(pictures), times.copy(), rate, video.time_base, total)
            pictures.clear()
            times.clear()
            watch.lap("colour_in")
            return whole

        for frame, pts in in_order(reader.decode(video)):
            watch.lap("decode")
            rgb = to_rgb.reformat(frame, format="rgb24", src_colorspace=MATRICES[job.matrix])
            picture = rgb.to_ndarray()
            watch.lap("colour_in")
            # Pictures of one batch have one size; a file may change size part way.
            if pictures and (len(pictures) == job.batch or pictures[0].shape != picture.shape):
                yield batch()
                watch.lap("wait")
            watch.start(1)
            pictures.append(picture)
            times.append(pts)
        watch.lap("decode")
        if pictures:
            yield batch()


def write_batches(job: Job, watch: Stopwatch, finished: Iterator[Finished]) -> None:
    to_yuv = VideoReformatter()
    colorspace = MATRICES[job.matrix]
    codec, options = LOSSLESS if job.lossless else ENCODER
    progress = Progress(None, sys.stderr)
    with closing(progress), av.open(str(job.target), "w") as writer:
        stream = None
        for item in finished:
            watch.lap("wait")
            watch.start(len(item.batch.times))
            item.upscaled.ready()
            watch.lap("wait_gpu")
            check_brightness(item.upscaled.shifts, watch.frames - len(item.batch.times))
            if stream is None:
                progress.total = item.batch.total
                stream = writer.add_stream(codec, rate=item.batch.rate, options=options)
                context = stream.codec_context
                context.pix_fmt = "yuv420p"
                context.time_base = item.batch.time_base
                # 1 is BT.709, 6 is BT.601 (SMPTE 170M), as numbered by the video standards.
                context.colorspace = 1 if job.matrix == "bt709" else 6
                context.height, context.width = item.upscaled.pictures.shape[1:3]
            for picture, pts in zip(item.upscaled.pictures, item.batch.times, strict=True):
                rgb = av.VideoFrame.from_numpy_buffer(picture, format="rgb24")
                output = to_yuv.reformat(rgb, format="yuv420p", dst_colorspace=colorspace)
                output.pts, output.time_base = pts, item.batch.time_base
                watch.lap("colour_out")
                writer.mux(stream.encode(output))
                watch.lap("encode")
            progress.update(watch.frames)
        if stream is None:
            raise RuntimeError(f"no video frames in {job.source}")
        writer.mux(stream.encode(None))
        watch.lap("encode")


def upscale(job: Job) -> dict:
    """Write the upscaled picture of source to target and return the frame count and where time went."""
    reading, modelling, writing = Stopwatch(), Stopwatch(), Stopwatch()
    engine: Engine | None = None
    startup_s = 0.0

    def model(batch: Batch) -> Finished:
        nonlocal engine, startup_s
        modelling.lap("wait")
        if engine is None:
            engine = make_engine(job, *batch.pictures.shape[2:0:-1])
            modelling.lap("load")
            startup_s = time.perf_counter() - BEGAN
        modelling.start(len(batch.times))
        return Finished(engine(batch.pictures, modelling.lap), batch)

    sampler = card_sampler(job)
    with sampler or nullcontext():
        run_overlapped(
            read_batches(job, reading),
            model,
            lambda finished: write_batches(job, writing, finished),
            QUEUE_BATCHES,
        )
    return {
        "engine": job.engine,
        "frames": writing.frames,
        "timed_frames": writing.timed_frames,
        "fps": round(writing.timed_frames / writing.wall, 2),
        "wall_seconds": round(writing.wall, 3),
        # From the start of Python until the model could take its first picture.
        "startup_s": round(startup_s, 2),
        "route": {
            "decode": "cpu",
            "model": model_route(job),
            "encode": "ffv1" if job.lossless else "x264-intermediate",
        },
        # Seconds per stage of each thread. The thread that waits least is the one to make faster.
        "read": reading.report(),
        "model": modelling.report(),
        "write": writing.report(),
        "peak_vram_mb": peak_vram_mb(job.engine),
        "card": sampler.report() if sampler else {},
    }


def stop(number: int, _frame: object) -> None:
    """End through the normal clean-up, once: a second signal must not interrupt it."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise SystemExit(128 + number)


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
        "--batch", type=int, choices=range(1, 17), default=1, help="pictures per call of the model"
    )
    parser.add_argument(
        "--profile", action="store_true", help="time each GPU stage on its own (slower)"
    )
    parser.add_argument(
        "--lossless", action="store_true", help="write FFV1, to compare pictures exactly"
    )
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    report = None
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
                batch=args.batch,
            )
        )
    except (OSError, RuntimeError, TypeError, av.FFmpegError):
        LOG.exception("upscaling %s with %s failed", args.input, args.engine)
        return 1
    finally:
        if report is None:
            args.output.unlink(missing_ok=True)
    sys.stdout.write(json.dumps(report) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
