"""The model files, and what is done to a model before any runtime gets it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

SPANDREL_WEIGHTS = {
    "span": "2xLiveActionV1_SPAN_490000.pth",
    "x2plus": "RealESRGAN_x2plus.pth",
    "anime": "realesr-animevideov3.pth",
    "general": "realesr-general-x4v3.pth",
    "x4plus": "RealESRGAN_x4plus.pth",
}
SEEDVR_WEIGHTS = {
    "seedvr2-3b": "seedvr2_3b_fp16.safetensors",
    "seedvr2-7b": "seedvr2_7b_fp16.safetensors",
}
SEEDVR_VAE = "seedvr2_ema_vae_fp16.safetensors"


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


def load_model(weights: Path) -> Any:
    """Any image model that Spandrel can load (SPAN, Real-ESRGAN), in full precision on the CPU."""
    from spandrel import ImageModelDescriptor, ModelLoader

    model = ModelLoader().load_from_file(weights)
    if not isinstance(model, ImageModelDescriptor):
        raise TypeError(f"{weights.name} is not an image model")
    module = model.model.eval().requires_grad_(False)
    fuse_span(module)
    return module


# How many stages at the start of a model stay in full precision when the rest runs in half, per runtime.
# Measured on an RTX A6000 against the model in full precision, on 113 to 787 pictures of a real clip: these
# models enlarge a rounding error made in their first layers until it shows. TensorRT needs more stages than
# PyTorch because it also adds up a convolution's products in half precision, and it has no fast way to add them up
# in full. Without a number the runtime is not used.
# "shared": TensorRT runs the stages in full precision, which it does nearly twice as fast as PyTorch, and PyTorch
# the rest. For "general" 24 stages would do and be 7% faster, but come closer to the limit. TensorRT alone fails
# there on generated pictures with hard edges, with 28, 36 and 44 of the 67 stages in full precision; with more it
# is no faster than PyTorch.
# No split of the two RRDBNet models brought TensorRT within the limits and was faster than PyTorch, and x4plus
# passes nowhere but in full precision.
FULL_STAGES: dict[str, dict[str, int]] = {
    "span": {"tensorrt": 0, "torch": 0},
    "anime": {"tensorrt": 2, "torch": 2},
    "general": {"shared": 28, "torch": 24},
    "x2plus": {"torch": 4},
    "x4plus": {},
}


def flat_stages(module: Any, full: int) -> Any:
    """The first stages of an SRVGGNetCompact, whose stages are one flat list, on their own. Their result is in half
    precision, as the rest wants it."""
    import torch

    class First(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.stages = module.body[:full]

        def forward(self, rgb: Any) -> Any:
            for stage in self.stages:
                rgb = stage(rgb)
            return rgb.half()

    return First()


def _to_half(_module: Any, inputs: tuple) -> tuple:
    return tuple(value.half() for value in inputs)


def lower_precision(module: Any, full: int) -> Any:
    """Half precision, except for the first `full` stages. Takes a model in full precision.

    A weight that was ever in half precision has lost its digits, so the first stages must never go there.
    """
    if not full:
        module.half()
        module.register_forward_pre_hook(_to_half)
        return module
    if hasattr(module, "body"):
        # SRVGGNetCompact: one flat list of convolutions and activations.
        rest = [module.body[full:]]
        starts = [module.body[full]]
    else:
        # RRDBNet: a first convolution, the dense blocks inside a shortcut, then the enlarging layers.
        trunk, enlarge = module.model[1].sub, module.model[2:]
        rest = [trunk[full - 1 :], enlarge]
        starts = [trunk[full - 1], enlarge[0]]
    for stages in rest:
        stages.half()
    for stage in starts:
        stage.register_forward_pre_hook(_to_half)
    return module
