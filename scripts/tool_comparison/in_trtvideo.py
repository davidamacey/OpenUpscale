"""Run trtvideo's engines inside its own image (only it can read them) on the pictures that in_runner.py saved,
and compare them with the full precision model's, by the runner's own limits (runner/checks.py).

The image has TensorRT and NumPy but no PyTorch, so the card's memory is handled with the CUDA driver itself.
"""

from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path

sys.path.insert(0, "/runner")

import numpy as np
import tensorrt as trt
from checks import Comparison


class Card:
    """The few calls of the CUDA driver that are needed to hand TensorRT a block of memory."""

    def __init__(self) -> None:
        self.cuda = ctypes.CDLL("libcuda.so.1")
        device, context = ctypes.c_int(), ctypes.c_void_p()
        self.call("cuInit", 0)
        self.call("cuDeviceGet", ctypes.byref(device), 0)
        self.call("cuDevicePrimaryCtxRetain", ctypes.byref(context), device)
        self.call("cuCtxSetCurrent", context)

    def call(self, name: str, *arguments: object) -> None:
        code = getattr(self.cuda, name)(*arguments)
        if code:
            raise RuntimeError(f"{name} failed with {code}")

    def memory(self, size: int) -> ctypes.c_uint64:
        address = ctypes.c_uint64()
        self.call("cuMemAlloc_v2", ctypes.byref(address), ctypes.c_size_t(size))
        return address


class Engine:
    """One input and one output, both in FP32."""

    def __init__(self, card: Card, path: Path) -> None:
        self.card = card
        self.runtime = trt.Runtime(trt.Logger(trt.Logger.ERROR))
        self.engine = self.runtime.deserialize_cuda_engine(path.read_bytes())
        if self.engine is None:
            raise RuntimeError(f"cannot load {path.name}")
        self.context = self.engine.create_execution_context()
        self.address, self.shape = {}, {}
        for index in range(self.engine.num_io_tensors):
            name = self.engine.get_tensor_name(index)
            if self.engine.get_tensor_dtype(name) != trt.DataType.FLOAT:
                raise RuntimeError(f"{path.name}: {name} is not FP32")
            side = self.engine.get_tensor_mode(name) == trt.TensorIOMode.INPUT
            self.shape[side] = tuple(self.engine.get_tensor_shape(name))
            self.address[side] = card.memory(4 * int(np.prod(self.shape[side])))
            self.context.set_tensor_address(name, self.address[side].value)

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        rgb = np.ascontiguousarray(rgb, dtype=np.float32)
        out = np.empty(self.shape[False], dtype=np.float32)
        self.card.call(
            "cuMemcpyHtoD_v2", self.address[True], rgb.ctypes, ctypes.c_size_t(rgb.nbytes)
        )
        if not self.context.execute_async_v3(0):
            raise RuntimeError("TensorRT failed")
        self.card.call("cuCtxSynchronize")
        self.card.call(
            "cuMemcpyDtoH_v2", out.ctypes, self.address[False], ctypes.c_size_t(out.nbytes)
        )
        return out


def against(engine: Engine, inputs: np.ndarray, wanted: np.ndarray) -> dict:
    comparison = Comparison()
    for rgb, want in zip(inputs, wanted, strict=True):
        got, want = (np.clip(picture, 0, 1) * 255 for picture in (engine(rgb[None])[0], want))
        comparison.add(
            float(np.mean((got - want) ** 2)), float(np.max(np.abs(got.round() - want.round())))
        )
    return comparison.report()


def main() -> int:
    folder, *paths = (Path(argument) for argument in sys.argv[1:])
    inputs, wanted = np.load(folder / "inputs.npy"), np.load(folder / "reference.npy")
    card = Card()
    found = {}
    for path in paths:
        try:
            found[path.stem] = against(Engine(card, path), inputs, wanted)
        except (OSError, RuntimeError) as error:
            found[path.stem] = {"error": str(error)}
    sys.stdout.write(json.dumps(found) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
