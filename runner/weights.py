"""The model files, and what is done to a model before any runtime gets it."""

from __future__ import annotations

import re
import sys
from contextlib import contextmanager
from types import ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

SPANDREL_WEIGHTS = {
    "span": "2xLiveActionV1_SPAN_490000.pth",
    "x2plus": "RealESRGAN_x2plus.pth",
    "anime": "realesr-animevideov3.pth",
    "general": "realesr-general-x4v3.pth",
    "x4plus": "RealESRGAN_x4plus.pth",
    "webphoto": "4xNomosWebPhoto_RealPLKSR.safetensors",
    "anime6b": "RealESRGAN_x4plus_anime_6B.pth",
}
# Of the models that are for photos only (photo_models.py).
PHOTO_WEIGHTS = {
    "bhi-dat2": "4xBHI_dat2_real.safetensors",
    "bhi-dat2-clean": "4xBHI_dat2_multiblur.safetensors",
    "public2x": "2xPublic_realplksr_dysample_layernorm_real_nn.safetensors",
    "hfa2k": "4xHFA2k.safetensors",
    "text2hd": "2x_Text2HD_v.1-RealPLKSR.pth",
    "dejpg": "1xDeJPG_realplksr_otf.safetensors",
    "fbcnn": "fbcnn_color.pth",
    "scunet": "scunet_color_real_psnr.pth",
}
# A model that the owner added (add_model.py), in own/ beside the others. The same in scripts/own_models.sh and in
# backend/app/services/own_models.py. Being part of a path, it allows neither dots nor slashes.
OWN = re.compile(r"own-[a-z0-9]+(-[a-z0-9]+)*")


def own_id(name: str) -> str:
    """32 characters at most: the web app's database has no room for more."""
    return ("own-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"))[:32].rstrip("-")


def own_file(models: Path, engine: str) -> Path:
    if not OWN.fullmatch(engine):
        raise ValueError(f"not the id of an own model: {engine}")
    return models / "own" / f"{engine}.safetensors"


def fuse_span(module: Any) -> int:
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


def keep_masks(module: Any, device: str) -> None:
    """DAT works out its attention masks on the CPU, again in each of its blocks for every tile. They depend only on the
    size of the tile and on the windows, so each kind is made once and stays on the card, for the latest size."""
    kept: dict[tuple, Any] = {}
    latest: list[tuple[int, int]] = []

    def replace(attention: Any) -> None:
        make = attention.calculate_mask
        windows = (tuple(attention.split_size), tuple(attention.shift_size))

        def masks(height: int, width: int, dtype: Any = None) -> Any:
            if latest != [(height, width)]:
                kept.clear()
                latest[:] = [(height, width)]
            key = (*windows, dtype)
            if key not in kept:
                kept[key] = tuple(mask.to(device) for mask in make(height, width, dtype))
            return kept[key]

        attention.calculate_mask = masks

    for child in module.modules():
        if type(child).__name__ == "Adaptive_Spatial_Attention":
            replace(child)


@contextmanager
def _without_torchvision() -> Iterator[None]:
    """Spandrel imports every architecture it knows. Two of them, for filling holes and for faces, take three names
    from torchvision, which brings PyTorch's compiler along: 2 of the 6 seconds before the first picture. They get
    empty names instead, and cannot run; none of our models needs them."""
    name = "torchvision.transforms.functional"
    if name in sys.modules:
        yield
        return
    stand_in = ModuleType(name)
    stand_in.__dict__.update(InterpolationMode=None, rotate=None, normalize=None)
    sys.modules[name] = stand_in
    try:
        yield
    finally:
        del sys.modules[name]


def load_described(weights: Path) -> Any:
    """Any image model that Spandrel can load (SPAN, Real-ESRGAN), in full precision on the CPU, with what Spandrel
    knows of it. Called, it also gives a picture the size that the model needs."""
    with _without_torchvision():
        from spandrel import ImageModelDescriptor, ModelLoader

    model = ModelLoader().load_from_file(weights)
    if not isinstance(model, ImageModelDescriptor):
        raise TypeError(f"{weights.name} is not an image model")
    fuse_span(model.model.eval().requires_grad_(False))
    return model


def load_model(weights: Path) -> Any:
    return load_described(weights).model


# Every stage in full precision.
ALL = None
# How many stages at the start of a model stay in full precision when the rest runs in half, per runtime.
# Measured on an RTX A6000 against the model in full precision, on 113 to 787 pictures of a real clip: these
# models enlarge a rounding error made in their first layers until it shows. TensorRT needs more stages than
# PyTorch because it also adds up a convolution's products in half precision, and it has no fast way to add them up
# in full. Without a number the runtime is not used.
# "shared": TensorRT runs the stages in full precision, which it does up to twice as fast as PyTorch, and PyTorch
# the rest. For "general" 24 stages would do and be 7% faster, but come closer to the limit. TensorRT alone fails
# there on generated pictures with hard edges, with 28, 36 and 44 of the 67 stages in full precision; with more it
# is no faster than PyTorch. x2plus alone in TensorRT is off by 5 or more with 0, 4 and 8 of its 25 stages in full
# precision, and also when only its last 7 blocks run there in half.
# anime alone in TensorRT is off by 3 at most on drawn film, and by up to 7 on generated pictures with hard edges, which
# switch that engine off for good. Shared it is off by 1 and 2, and takes 10.6 ms a picture instead of 7.6; PyTorch 11.3.
# x4plus passes nowhere but in full precision.
# webphoto and anime6b were made for photos. They run in full, as the reference of checked.py does: in half anime6b is off
# by up to 10 on generated pictures, and webphoto by 5.
FULL_STAGES: dict[str, dict[str, int | None]] = {
    "span": {"tensorrt": 0, "torch": 0},
    "anime": {"tensorrt": 2, "shared": 2, "torch": 2},
    "general": {"shared": 28, "torch": 24},
    "x2plus": {"shared": 4, "torch": 4},
    "x4plus": {"tensorrt": ALL},
    "webphoto": {},
    "anime6b": {},
}


def _parts(module: Any, full: int) -> tuple[Any, Any, Any]:
    """An RRDBNet: its first convolution and `full` - 1 dense blocks, the other blocks, the enlarging layers."""
    trunk = module.model[1].sub
    return [module.model[0], *trunk[: full - 1]], trunk[full - 1 :], module.model[2:]


def first_stages(module: Any, full: int) -> tuple[Any, int, int]:
    """The first `full` stages on their own, for an engine; how many channels they take; and how many pixels, each
    way, the model has folded into one before them."""
    import torch

    class Compact(torch.nn.Module):
        """SRVGGNetCompact is one flat list. The result is in half precision, as the rest wants it."""

        def __init__(self) -> None:
            super().__init__()
            self.stages = module.body[:full]

        def forward(self, rgb: Any) -> Any:
            for stage in self.stages:
                rgb = stage(rgb)
            return rgb.half()

    class Rrdb(torch.nn.Module):
        """RRDBNet adds the result of its first convolution again after the last block, so both are handed on."""

        def __init__(self) -> None:
            super().__init__()
            self.stages = torch.nn.ModuleList(_parts(module, full)[0])

        def forward(self, pixels: Any) -> Any:
            start = made = self.stages[0](pixels)
            for block in self.stages[1:]:
                made = block(made)
            return torch.cat((start, made), 1)

    if hasattr(module, "body"):
        return Compact(), 3, 1
    return Rrdb(), module.model[0].in_channels, module.shuffle_factor or 1


def replace_first_stages(module: Any, full: int, first: Any) -> None:
    """Put `first`, which does what first_stages() does, in their place. module: already lowered."""
    import torch

    class Trunk(torch.nn.Module):
        def __init__(self, blocks: Any) -> None:
            super().__init__()
            self.blocks = blocks

        def forward(self, both: Any) -> Any:
            start, made = both.chunk(2, 1)
            for block in self.blocks:
                made = block(made)
            return start + made

    if hasattr(module, "body"):
        module.body = torch.nn.ModuleList([first, *module.body[full:]])
    else:
        _, blocks, enlarge = _parts(module, full)
        module.model = torch.nn.Sequential(first, Trunk(blocks), *enlarge)


def _to_half(_module: Any, inputs: tuple) -> tuple:
    return tuple(value.half() for value in inputs)


def lower_precision(module: Any, full: int | None) -> Any:
    """Half precision, except for the first `full` stages. Takes a model in full precision.

    A weight that was ever in half precision has lost its digits, so the first stages must never go there.
    """
    if full is ALL:
        return module
    if not full:
        module.half()
        module.register_forward_pre_hook(_to_half)
        return module
    if hasattr(module, "body"):
        # SRVGGNetCompact: one flat list of convolutions and activations.
        rest = [module.body[full:]]
        starts = [module.body[full]]
    else:
        _, blocks, enlarge = _parts(module, full)
        rest = [blocks, enlarge]
        starts = [blocks[0], enlarge[0]]
    for stages in rest:
        stages.half()
    for stage in starts:
        stage.register_forward_pre_hook(_to_half)
    return module
