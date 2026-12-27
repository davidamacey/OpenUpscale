"""The route of SeedVR2: windows of pictures go through seedvr_child.py, which runs ComfyUI in its own Python."""

from __future__ import annotations

import atexit
import os
import subprocess
from typing import TYPE_CHECKING, Any

import cvcuda
import numpy as np
import torch
from job import CannotRun
from on_card import HandedOver, OnCard, Upscaled, lanczos
from weights import SEEDVR_VAE, SEEDVR_WEIGHTS
from windows import Window, run, window_for

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from job import EngineOptions, Job

PYTHON = "/opt/seedvr/bin/python"
GIB = 2**30
# Memory of the card that a run gets, however much more is free, and the least each model does with.
BUDGET_GIB = 24
LEAST_GIB = {"seedvr2-3b": 20, "seedvr2-7b": 24}
# Larger pictures than this many lines do not fit into that together with a window worth having.
MAX_LINES = 1080
DEEP = 65535


def model_size(width: int, height: int) -> tuple[int, int]:
    """(width, height) that the model works at; what is above it is a plain resize."""
    share = min(1.0, MAX_LINES / min(width, height))
    return tuple(round(side * share / 2) * 2 for side in (width, height))


class Child:
    """The other program, for pictures of one size."""

    def __init__(self, engine: str, options: EngineOptions, width: int, height: int) -> None:
        if not os.access(PYTHON, os.X_OK):
            raise CannotRun(f"{engine} is not part of this image: run scripts/build_runner.sh")
        files = [options.models / name for name in (SEEDVR_WEIGHTS[engine], SEEDVR_VAE)]
        if missing := [file.name for file in files if not file.is_file()]:
            raise CannotRun(f"missing {', '.join(missing)}: run scripts/fetch_models.sh seedvr2")
        # What this program itself has taken is not free any more.
        free = torch.cuda.mem_get_info()[0] / GIB
        if free < (least := LEAST_GIB[engine]):
            raise CannotRun(
                f"{engine} needs {least} GB of free graphics memory, and {free:.1f} GB are free"
            )
        self.shape = (height, width, 3)
        # The libraries of CUDA 12 must not be found before its own.
        env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}
        # As ComfyUI starts itself (cuda_malloc.py); its estimates of memory were made with it.
        env["PYTORCH_ALLOC_CONF"] = "backend:cudaMallocAsync"
        self._process = subprocess.Popen(
            [PYTHON, os.path.join(os.path.dirname(__file__), "seedvr_child.py"),
             "--model", files[0], "--vae", files[1],
             "--width", str(width), "--height", str(height),
             "--reserve-gib", f"{max(0.0, free - BUDGET_GIB):.1f}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
        )  # fmt: skip
        # It would only notice at the end of a window that nobody waits for it any more.
        atexit.register(self._process.kill)

    def __call__(self, pictures: list[np.ndarray]) -> list[np.ndarray]:
        process = self._process
        try:
            process.stdin.write(len(pictures).to_bytes(4, "little"))
            for picture in pictures:
                process.stdin.write(picture.tobytes())
            process.stdin.flush()
        except BrokenPipeError:
            pass
        size = len(pictures) * int(np.prod(self.shape)) * 2
        data = process.stdout.read(size)
        if len(data) < size:
            code = process.wait()
            raise RuntimeError(f"SeedVR2 stopped (exit code {code}); its own message is above")
        return list(np.frombuffer(data, np.uint16).reshape(-1, *self.shape))


def mix(before: np.ndarray, after: np.ndarray, share: float) -> np.ndarray:
    return np.rint(before * np.float32(1 - share) + after * np.float32(share)).astype(np.uint16)


class InWindows(OnCard):
    def __init__(self, job: Job, options: EngineOptions) -> None:
        super().__init__(job, options)
        self.child: Child | None = None
        self.window: Window | None = None
        self._cv_model = cvcuda.as_stream(self._streams[1])

    @property
    def model(self) -> str:
        return "comfyui-torch-fp16"

    @property
    def warm_up(self) -> int:
        """The first window, which had to wait for the model to load. Pictures come a window at a time, so timings
        have to begin and end with one."""
        return self.window.size - self.window.overlap

    def upscale(
        self, pictures: Iterator[HandedOver], lap: Callable[[str], None]
    ) -> Iterator[Upscaled]:
        width, height = model_size(self.job.width, self.job.height)
        if self.child is None or self.child.shape != (height, width, 3):
            self.child = Child(self.job.engine, self.options, width, height)
        self.window = window_for(self.job.engine, width, height)

        def restore(batch: list[HandedOver]) -> list[np.ndarray]:
            enlarged = [self._to_host(picture, width, height) for picture in batch]
            lap("resize")
            made = self.child(enlarged)
            lap("model")
            return made

        for picture, made in run(pictures, self.window, restore, mix):
            yield self._to_card(picture, made)
            lap("upload")

    def _to_host(self, picture: HandedOver, width: int, height: int) -> np.ndarray:
        """At the size of the result: the model does not enlarge, it restores what a plain resize has made."""
        with torch.no_grad(), torch.cuda.stream(self._streams[1]):
            rgb = lanczos(picture.take(), height, width, self._cv_model)[0].clamp(0, 1)
            deep = (rgb.permute(1, 2, 0) * DEEP).round().to(torch.int32).to(torch.uint16)
            return deep.cpu().numpy()

    def _to_card(self, picture: HandedOver, made: np.ndarray) -> Upscaled:
        with torch.no_grad(), torch.cuda.stream(self._streams[1]):
            # A copy, which can be written to: PyTorch takes no other array.
            out = torch.from_numpy(made.copy()).to(self.device).float() / DEEP
            shift = (out.mean() - picture.take().mean()).abs() * 255
            return Upscaled(HandedOver.make(out.permute(2, 0, 1)[None]), shift)

    def report(self) -> dict[str, Any]:
        """torch_memory_mb is without the child's, which the card's own figures hold."""
        return {
            **super().report(),
            "window": {"pictures": self.window.size, "shared": self.window.overlap},
        }
