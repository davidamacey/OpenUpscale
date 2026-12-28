"""The models, each as one call from a picture on the card to a larger one.

Pictures are tensors (1, 3, height, width), RGB, 0 to 1. An engine queues its work on the current CUDA stream
and may return before it is done.
"""

from __future__ import annotations

from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, Protocol

import torch
from checked import Checked
from job import CannotRun
from weights import (
    ALL,
    FULL_STAGES,
    OWN,
    SPANDREL_WEIGHTS,
    first_stages,
    load_described,
    load_model,
    lower_precision,
    own_file,
    replace_first_stages,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from job import EngineOptions

VSR_QUALITY = {"vsr": "HIGH", "vsr-ultra": "ULTRA"}


class Engine(Protocol):
    # How it runs, for the report.
    route: str

    def __call__(self, rgb: Any) -> Any: ...


class Plain:
    """No model: the picture goes to the final resize as it is. The control every model is judged against."""

    route = "cvcuda-lanczos"

    def __call__(self, rgb: Any) -> Any:
        return rgb


class Torch:
    """A Spandrel model in PyTorch, with the precision its layers already have."""

    # The order of values in memory that cuDNN's convolutions are fastest with.
    layout = torch.channels_last

    def __init__(self, module: Any, precision: str) -> None:
        self.route = f"torch-{precision}"
        self.module = module.to("cuda", memory_format=self.layout)

    def __call__(self, rgb: Any) -> Any:
        return self.module(rgb.to(memory_format=self.layout))


class Stage(torch.nn.Module):
    """An engine in the place of a model's layer."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine

    def forward(self, picture: Any) -> Any:
        return self.engine(picture).to(memory_format=Torch.layout)


class Shared(Torch):
    """The first stages in TensorRT and in full precision, the rest in PyTorch in half."""

    def __init__(self, module: Any, full: int, first: Any) -> None:
        """module: the whole model, already lowered. first: the engine for its first `full` stages."""
        replace_first_stages(module, full, Stage(first))
        super().__init__(module, f"fp16-after-{first.route}")
        self.plan = first.plan

    def __call__(self, rgb: Any) -> Any:
        return self.module(rgb)


class NvidiaVsr:
    """NVIDIA Video Super Resolution (nvidia-vfx), at twice the source size."""

    route = "nvidia-vfx"

    def __init__(self, quality: str, width: int, height: int) -> None:
        if not find_spec("nvvfx"):
            raise CannotRun(
                "this needs NVIDIA's nvidia-vfx, which is not installed: see docs/licences.md"
            )
        from nvvfx import VideoSuperRes

        self.size = (height, width)
        self.effect = VideoSuperRes(quality=VideoSuperRes.QualityLevel[quality])
        self.effect.output_width = width * 2
        self.effect.output_height = height * 2
        self.stream = torch.cuda.current_stream().cuda_stream
        # Each load() leaks host memory, so there is one per process, and one frame size per process.
        self.effect.load(stream_ptr=self.stream)

    def __call__(self, rgb: Any) -> Any:
        if rgb.shape[2:] != self.size:
            raise RuntimeError(
                "NVIDIA VSR takes one picture size per process, and the size changed"
            )
        made = self.effect.run(rgb[0].contiguous(), non_blocking=True, stream_ptr=self.stream)
        # The effect reuses its output buffer on the next call, hence the clone.
        return torch.from_dlpack(made.image).clone()[None]


class Own:
    """A model that the owner added: in full precision, since nobody has measured what less does to it."""

    route = "torch-fp32"

    def __init__(self, weights: Path) -> None:
        torch.backends.cudnn.allow_tf32 = False
        model = load_described(weights)
        if (model.input_channels, model.output_channels) != (3, 3):
            raise TypeError("it does not turn a colour picture into a colour picture")
        self.model = model.to("cuda")
        self.scale: int = model.scale
        self.architecture: str = model.architecture.name

    def __call__(self, rgb: Any) -> Any:
        return self.model(rgb.contiguous())


def spandrel_engine(name: str, options: EngineOptions, width: int, height: int) -> Engine:
    """The model in the fastest runtime whose pictures match those of the model in full precision."""
    # Full precision has to mean that: by default cuDNN shortens its inputs to 10 bits on these cards.
    torch.backends.cudnn.allow_tf32 = False
    weights = options.models / SPANDREL_WEIGHTS[name]
    full = FULL_STAGES[name]

    def lowered(runtime: str) -> Any:
        return lower_precision(load_model(weights), full[runtime]).to("cuda")

    def precision(runtime: str) -> str:
        if full[runtime] is ALL:
            return "fp32"
        return f"fp16-first{full[runtime]}in32" if full[runtime] else "fp16"

    def tensorrt(kind: str, module: Callable[[], tuple[Any, int, int]]) -> Engine:
        if not find_spec("tensorrt_bindings"):
            raise RuntimeError("it is not installed (docs/licences.md)")
        from tensorrt_engine import LARGEST, SMALLEST, TensorRt

        if not TensorRt.takes(height, width):
            raise RuntimeError(
                f"{width}x{height} is outside {SMALLEST} to {LARGEST} (height, width)"
            )
        return TensorRt(weights, options.engines, kind, module)

    def shared() -> Engine:
        count = full["shared"]
        first = tensorrt(
            f"fp32-first{count}", lambda: first_stages(load_model(weights).to("cuda"), count)
        )
        return Shared(lowered("shared"), count, first)

    choices: list[tuple[str, Callable[[], Engine]]] = []
    if options.tensorrt and "tensorrt" in full:
        choices.append(
            (
                "tensorrt",
                lambda: tensorrt(precision("tensorrt"), lambda: (lowered("tensorrt"), 3, 1)),
            )
        )
    if options.tensorrt and "shared" in full:
        choices.append(("shared", shared))
    if "torch" in full:
        choices.append(("torch", lambda: Torch(lowered("torch"), precision("torch"))))
    return Checked(choices, lambda: Torch(load_model(weights), "fp32"), options.check)


def make_engine(name: str, options: EngineOptions, width: int, height: int) -> Engine:
    if name == "lanczos":
        return Plain()
    if name in VSR_QUALITY:
        return NvidiaVsr(VSR_QUALITY[name], width, height)
    if OWN.fullmatch(name):
        return Own(own_file(options.models, name))
    return spandrel_engine(name, options, width, height)
