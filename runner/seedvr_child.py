"""SeedVR2 through ComfyUI's own code, in the Python environment that needs (runner/seedvr.Dockerfile).

A program of its own, started by seedvr.py: ComfyUI's fast paths need CUDA 13, and the rest of the runner CUDA 12.
Reads windows of pictures from standard input and writes them back restored: a number of pictures as 4 bytes, then
the pictures as 16-bit RGB. Ends when its input does.

The steps are those of ComfyUI's workflow (https://docs.comfy.org/tutorials/utility/seedvr2): pad, encode, one step
of the sampler, decode, and take the colours of the source.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

if TYPE_CHECKING:
    from collections.abc import Callable

COMFYUI = "/opt/comfyui"
SEED = 0
DEEP = 65535


def read_exactly(source: BinaryIO, size: int) -> bytearray:
    """Less only at the end of the input."""
    data = bytearray(size)
    view, done = memoryview(data), 0
    while done < size and (count := source.readinto(view[done:])):
        done += count
    return data[:done]


def serve(source: BinaryIO, target: BinaryIO, size: int, restore: Callable[[Any], Any]) -> None:
    """size: bytes of one picture."""
    while header := read_exactly(source, 4):
        count = int.from_bytes(header, "little")
        data = read_exactly(source, count * size)
        if len(data) < count * size:
            # The runner has gone.
            return
        made = restore(data)
        if len(made) != len(data):
            raise RuntimeError(f"{count} pictures became {len(made) / size:g}")
        target.write(made)
        target.flush()


def load(model: Path, vae: Path, reserve_gib: float) -> Callable[[Any], Any]:
    """Everything from the model files to a function from pictures (time, height, width, RGB; 0 to 1) to such."""
    sys.path.insert(0, COMFYUI)
    from comfy.cli_args import args

    # Read when the next modules are imported.
    args.reserve_vram = reserve_gib
    # As ComfyUI's main.py starts: the weights then come to the card as they are needed, and it needs half as much.
    import comfy_aimdo.control

    comfy_aimdo.control.init(simple_vram_headroom=int(reserve_gib * 2**30), nvml_pressure=True)
    import comfy.memory_management
    import comfy.model_management
    import comfy.model_patcher
    import comfy.sample
    import comfy.sd
    import comfy.utils
    import torch
    from comfy_extras.nodes_seedvr import (
        SeedVR2Conditioning,
        SeedVR2PostProcessing,
        SeedVR2Preprocess,
    )

    headroom = int(args.vram_headroom * 2**30)
    devices = comfy.model_management.get_all_torch_devices()
    if comfy_aimdo.control.init_devices((device.index, headroom) for device in devices):
        comfy.model_patcher.CoreModelPatcher = comfy.model_patcher.ModelPatcherDynamic
        comfy.memory_management.aimdo_enabled = True
    network = comfy.sd.load_diffusion_model(str(model))
    state, metadata = comfy.utils.load_torch_file(str(vae), return_metadata=True)
    coder = comfy.sd.VAE(sd=state, metadata=metadata)
    coder.throw_exception_if_invalid()

    def restore(pictures: Any) -> Any:
        with torch.inference_mode():
            latent = coder.encode(SeedVR2Preprocess.execute(pictures)[0])
            positive, negative = SeedVR2Conditioning.execute(network, {"samples": latent}).args
            made = comfy.sample.sample(
                network, comfy.sample.prepare_noise(latent, SEED), 1, 1.0, "euler", "simple",
                positive, negative, latent, seed=SEED, disable_pbar=True,
            )  # fmt: skip
            decoded = coder.decode(made).to(pictures.device)
            # Also cuts off the padding, in space and in time.
            made = SeedVR2PostProcessing.execute(decoded, pictures[None], "lab")[0]
            return made.reshape(pictures.shape)

    return restore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--vae", type=Path, required=True)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument(
        "--reserve-gib", type=float, required=True, help="memory of the card left alone"
    )
    args = parser.parse_args()
    # Whatever the libraries print must not get between the pictures.
    target = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    restore = load(args.model, args.vae, args.reserve_gib)
    import torch

    def pictures(data: bytearray) -> memoryview:
        flat = torch.frombuffer(data, dtype=torch.uint16).cuda()
        made = restore(flat.view(-1, args.height, args.width, 3).float() / DEEP)
        deep = (made.float().clamp(0, 1) * DEEP).round().to(torch.int32).to(torch.uint16)
        return memoryview(deep.cpu().contiguous().numpy()).cast("B")

    serve(sys.stdin.buffer, target, args.height * args.width * 6, pictures)


if __name__ == "__main__":
    main()
