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
import time
from collections import deque
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import av
import numpy as np

if TYPE_CHECKING:
    from collections.abc import Iterator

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
ENGINES = ("copy", *SPANDREL_WEIGHTS, *VSR_QUALITY)


class Engine(Protocol):
    """Turns one RGB frame (height, width, 3; 8-bit) into a larger one."""

    def __call__(self, rgb: np.ndarray) -> np.ndarray: ...


class Copy:
    """No model. Exercises decode and encode on a machine without a GPU."""

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        return rgb


class Spandrel:
    """Any image model that Spandrel can load (SPAN, Real-ESRGAN)."""

    def __init__(self, weights: Path, device: str) -> None:
        import torch
        from spandrel import ImageModelDescriptor, ModelLoader

        model = ModelLoader().load_from_file(weights)
        if not isinstance(model, ImageModelDescriptor):
            raise TypeError(f"{weights.name} is not an image model")
        self.torch = torch
        self.device = device
        self.model = model.to(device).eval()

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        torch = self.torch
        with torch.inference_mode():
            batch = torch.from_numpy(rgb).to(self.device).permute(2, 0, 1)[None].float() / 255
            out = self.model(batch).clamp(0, 1)[0].permute(1, 2, 0)
            return (out * 255).round().byte().cpu().numpy()


class NvidiaVsr:
    """NVIDIA Video Super Resolution (nvidia-vfx), at twice the source size."""

    def __init__(self, quality: str, width: int, height: int) -> None:
        import torch
        from nvvfx import VideoSuperRes

        self.torch = torch
        self.effect = VideoSuperRes(quality=VideoSuperRes.QualityLevel[quality])
        self.effect.output_width = width * 2
        self.effect.output_height = height * 2
        # Each load() leaks host memory, so there is one per process, and one process per file.
        self.effect.load()

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        torch = self.torch
        # permute() only changes the view; the effect refuses a tensor that is not contiguous in memory.
        frame = torch.from_numpy(rgb).cuda().permute(2, 0, 1).contiguous().float() / 255
        # The effect reuses its output buffer on the next call, hence the clone.
        out = torch.from_dlpack(self.effect.run(frame).image).clone()
        return (out.clamp(0, 1).permute(1, 2, 0) * 255).round().byte().cpu().numpy()


def make_engine(name: str, models: Path, device: str, width: int, height: int) -> Engine:
    if name == "copy":
        return Copy()
    if name in SPANDREL_WEIGHTS:
        return Spandrel(models / SPANDREL_WEIGHTS[name], device)
    return NvidiaVsr(VSR_QUALITY[name], width, height)


def check_picture(source: np.ndarray, result: np.ndarray, number: int) -> None:
    """NVIDIA VSR has returned all-black frames without an error on some cards."""
    shift = abs(float(source.mean()) - float(result.mean()))
    if shift > MAX_BRIGHTNESS_SHIFT:
        raise RuntimeError(
            f"frame {number}: brightness moved by {shift:.0f} of 255, engine output is wrong"
        )


def timed(frames: Iterator[av.VideoFrame], spent: dict[str, float]) -> Iterator[av.VideoFrame]:
    while True:
        began = time.perf_counter()
        frame = next(frames, None)
        spent["decode"] += time.perf_counter() - began
        if frame is None:
            return
        yield frame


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


def upscale(source: Path, target: Path, name: str, models: Path, matrix: str, device: str) -> dict:
    """Write the upscaled picture of source to target and return frame count and time per stage."""
    colorspace = MATRICES[matrix]
    spent = {"decode": 0.0, "model": 0.0, "encode": 0.0}
    count = 0
    engine: Engine | None = None
    with av.open(str(source)) as reader, av.open(str(target), "w") as writer:
        video = reader.streams.video[0]
        rate = video.average_rate or Fraction(30000, 1001)
        stream = writer.add_stream(
            "libx264", rate=rate, options={"crf": "10", "preset": "veryfast"}
        )
        stream.codec_context.pix_fmt = "yuv420p"
        stream.codec_context.time_base = video.time_base
        # 1 is BT.709, 6 is BT.601 (SMPTE 170M), as numbered by the video standards.
        stream.codec_context.colorspace = 1 if matrix == "bt709" else 6
        for frame, pts in in_order(timed(reader.decode(video), spent)):
            rgb = frame.reformat(format="rgb24", src_colorspace=colorspace).to_ndarray()
            if engine is None:
                engine = make_engine(name, models, device, frame.width, frame.height)
            began = time.perf_counter()
            result = engine(rgb)
            spent["model"] += time.perf_counter() - began
            check_picture(rgb, result, count)
            if count == 0:
                stream.codec_context.height, stream.codec_context.width = result.shape[:2]
            began = time.perf_counter()
            output = av.VideoFrame.from_ndarray(result, format="rgb24").reformat(
                format="yuv420p", dst_colorspace=colorspace
            )
            output.pts, output.time_base = pts, frame.time_base
            writer.mux(stream.encode(output))
            spent["encode"] += time.perf_counter() - began
            count += 1
        if not count:
            raise RuntimeError(f"no video frames in {source}")
        writer.mux(stream.encode(None))
    return {
        "engine": name,
        "frames": count,
        **{f"{k}_seconds": round(v, 2) for k, v in spent.items()},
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
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.INFO)
    try:
        report = upscale(
            args.input, args.output, args.engine, args.models, args.matrix, args.device
        )
    except (OSError, RuntimeError, TypeError, av.FFmpegError):
        LOG.exception("upscaling %s with %s failed", args.input, args.engine)
        args.output.unlink(missing_ok=True)
        return 1
    sys.stdout.write(json.dumps(report) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
