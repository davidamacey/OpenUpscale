"""A model as a TensorRT engine: export, build once per card, run on PyTorch's tensors."""

from __future__ import annotations

import io
import warnings
from typing import TYPE_CHECKING, Any

import tensorrt_bindings as trt
import torch
from plans import Plan, file_hash

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

# Picture sizes one engine takes: smallest, usual, largest (height, width).
SMALLEST, USUAL, LARGEST = (240, 320), (480, 640), (576, 1024)
OPSET = 17


class Unsupported(RuntimeError):
    """This picture or model has no engine; the message says why."""


def export(module: Any, example: Any) -> bytes:
    """The model as ONNX, for any picture size."""
    made = io.BytesIO()
    axes = {"x": {2: "h", 3: "w"}, "y": {2: "H", 3: "W"}}
    with warnings.catch_warnings():
        # About the exporter's age.
        warnings.simplefilter("ignore")
        torch.onnx.export(
            module, (example,), made, dynamo=False, opset_version=OPSET, input_names=["x"],
            output_names=["y"], dynamic_axes=axes,
        )  # fmt: skip
    model = made.getvalue()
    # Its channel order differs from pixel_unshuffle's: x2plus would mix colours.
    if b"SpaceToDepth" in model:
        raise Unsupported("the export uses SpaceToDepth, which scrambles colours")
    return model


def build(model: bytes, shapes: list[tuple[int, ...]]) -> bytes:
    """shapes: the smallest, usual and largest input."""
    log = trt.Logger(trt.Logger.ERROR)
    builder = trt.Builder(log)
    network = builder.create_network(0)
    parser = trt.OnnxParser(network, log)
    if not parser.parse(model):
        errors = [str(parser.get_error(i)) for i in range(parser.num_errors)]
        raise Unsupported(f"TensorRT cannot read the model: {errors}")
    config = builder.create_builder_config()
    # Stages kept in full precision need all of it: by default TensorRT shortens them to 10 bits.
    config.clear_flag(trt.BuilderFlag.TF32)
    profile = builder.create_optimization_profile()
    profile.set_shape("x", *shapes)
    config.add_optimization_profile(profile)
    plan = builder.build_serialized_network(network, config)
    if plan is None:
        raise Unsupported("TensorRT could not build an engine")
    return bytes(plan)


class TensorRt:
    def __init__(
        self,
        weights: Path,
        store: Path,
        precision: str,
        module: Callable[[], tuple[Any, int, int]],
    ) -> None:
        """module gives the model on the card, with the precision of each stage already chosen, how many channels
        it takes, and how many pixels each way were folded into one before it."""
        self.route = f"tensorrt-{precision}"
        card = torch.cuda.get_device_name(0)
        how = f"trt{trt.__version__} cuda{torch.version.cuda} {card} {precision} dyn{LARGEST[0]}x{LARGEST[1]}"
        self.plan = Plan(store, file_hash(weights), how)

        def make() -> bytes:
            network, channels, fold = module()
            shapes = [
                (1, channels, height // fold, width // fold)
                for height, width in (SMALLEST, USUAL, LARGEST)
            ]
            return build(export(network, torch.zeros(shapes[1], device="cuda")), shapes)

        engine = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(
            self.plan.load(make)
        )
        if engine is None:
            raise Unsupported("TensorRT refuses the stored engine")
        self.engine = engine
        self.context = engine.create_execution_context()
        if self.context is None:
            raise Unsupported("not enough memory on the card for the engine")
        self.half = engine.get_tensor_dtype("y") == trt.DataType.HALF
        self.stream = torch.cuda.current_stream().cuda_stream
        self.size: tuple[int, ...] = ()

    @staticmethod
    def takes(height: int, width: int) -> bool:
        return SMALLEST[0] <= height <= LARGEST[0] and SMALLEST[1] <= width <= LARGEST[1]

    def __call__(self, rgb: Any) -> Any:
        rgb = rgb.contiguous()
        if rgb.shape != self.size:
            self.context.set_input_shape("x", tuple(rgb.shape))
            self.size = rgb.shape
        out = torch.empty(
            tuple(self.context.get_tensor_shape("y")),
            dtype=torch.half if self.half else torch.float,
            device="cuda",
        )
        self.context.set_tensor_address("x", rgb.data_ptr())
        self.context.set_tensor_address("y", out.data_ptr())
        if not self.context.execute_async_v3(self.stream):
            raise RuntimeError("TensorRT failed on a picture")
        return out
