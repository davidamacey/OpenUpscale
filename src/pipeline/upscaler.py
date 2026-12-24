"""Super-resolution stage: Real-ESRGAN (Phase 1).

Processes frames in GPU batches using the realesrgan Python package.
Supports tile-based processing for VRAM management.

RTX A6000 (48 GB) optimal settings:
    tile_size=1024, half_precision=True → ~18 GB VRAM, ~25-35 fps throughput
"""

from __future__ import annotations

import gc
import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from tqdm import tqdm

from .base import PipelineStage
from ..utils.gpu import select_tile_size

logger = logging.getLogger("upscaler.pipeline.upscaler")

# Real-ESRGAN model definitions: name → (arch_args, url, scale)
MODEL_REGISTRY = {
    "realesrgan_x4plus": {
        "scale": 4,
        "arch": "rrdbnet",
        "num_feat": 64,
        "num_block": 23,
        "num_grow_ch": 32,
        "weights_file": "RealESRGAN_x4plus.pth",
    },
    "realesrgan_x4plus_anime": {
        "scale": 4,
        "arch": "rrdbnet",
        "num_feat": 64,
        "num_block": 6,
        "num_grow_ch": 32,
        "weights_file": "RealESRGAN_x4plus_anime_6B.pth",
    },
    "realesrgan_x2plus": {
        "scale": 2,
        "arch": "rrdbnet",
        "num_feat": 64,
        "num_block": 23,
        "num_grow_ch": 32,
        "weights_file": "RealESRGAN_x2plus.pth",
    },
    "realesrnet_x4plus": {
        "scale": 4,
        "arch": "rrdbnet",
        "num_feat": 64,
        "num_block": 23,
        "num_grow_ch": 32,
        "weights_file": "RealESRNet_x4plus.pth",
    },
}


class RealESRGANUpscaler(PipelineStage):
    """Real-ESRGAN super-resolution stage.

    Loads the model once during setup(), then processes all frames in process().
    Handles tile-based processing transparently for VRAM management.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config, name="RealESRGAN")
        sr_cfg = config.get("super_resolution", {})
        gpu_cfg = config.get("gpu", {})

        self.model_name = sr_cfg.get("model", "realesrgan_x4plus")
        self.scale = sr_cfg.get("scale", 4)
        self.tile_size = sr_cfg.get("tile_size", "auto")
        self.tile_pad = sr_cfg.get("tile_pad", 10)
        self.half_precision = sr_cfg.get("half_precision", True)
        self.device_id = gpu_cfg.get("device_id", 0)

        self._upsampler = None
        self._weights_dir = Path(config.get("weights_dir", "weights"))

    def setup(self) -> None:
        """Load Real-ESRGAN model onto GPU."""
        self.logger.info("Loading model: %s", self.model_name)

        model_def = MODEL_REGISTRY.get(self.model_name)
        if model_def is None:
            raise ValueError(
                f"Unknown model '{self.model_name}'. "
                f"Available: {list(MODEL_REGISTRY.keys())}"
            )

        weights_path = self._weights_dir / model_def["weights_file"]
        if not weights_path.exists():
            raise FileNotFoundError(
                f"Model weights not found: {weights_path}\n"
                f"Run: python scripts/download_models.py --phase 1"
            )

        # Resolve tile size
        tile_size = self.tile_size
        if tile_size == "auto":
            try:
                from ..utils.gpu import _query_free_vram_mb
                vram_free = _query_free_vram_mb(self.device_id)
                tile_size = select_tile_size(vram_free, self.half_precision)
                self.logger.info("Auto tile_size: %d (VRAM free: %d MB)", tile_size, vram_free)
            except Exception:
                tile_size = 512
                self.logger.warning("Could not query VRAM, defaulting tile_size=512")

        self.logger.info(
            "Model: %s | scale: %dx | tile: %d | FP16: %s",
            self.model_name, self.scale, tile_size, self.half_precision,
        )

        self._upsampler = self._build_upsampler(
            model_def, weights_path, tile_size
        )

    def _build_upsampler(self, model_def: dict, weights_path: Path, tile_size: int):
        """Construct the RealESRGANer instance."""
        import torch
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer

        model = RRDBNet(
            num_in_ch=3,
            num_out_ch=3,
            num_feat=model_def["num_feat"],
            num_block=model_def["num_block"],
            num_grow_ch=model_def["num_grow_ch"],
            scale=model_def["scale"],
        )

        device = torch.device(f"cuda:{self.device_id}")

        upsampler = RealESRGANer(
            scale=model_def["scale"],
            model_path=str(weights_path),
            model=model,
            tile=tile_size,
            tile_pad=self.tile_pad,
            pre_pad=0,
            half=self.half_precision,
            device=device,
        )

        self.logger.info(
            "Model loaded on %s (%.1f GB VRAM)",
            device,
            torch.cuda.memory_allocated(device) / 1e9,
        )
        return upsampler

    def process(self, input_dir: Path, output_dir: Path) -> int:
        """Upscale all PNG frames in input_dir."""
        if self._upsampler is None:
            raise RuntimeError("setup() must be called before process()")

        frames = sorted(input_dir.glob("frame_*.png"))
        if not frames:
            raise ValueError(f"No frames found in {input_dir}")

        output_dir.mkdir(parents=True, exist_ok=True)
        processed = 0

        with tqdm(total=len(frames), desc="Upscaling", unit="frame") as pbar:
            for frame_path in frames:
                out_path = output_dir / frame_path.name
                self._upscale_frame(frame_path, out_path)
                processed += 1
                pbar.update(1)

        return processed

    def _upscale_frame(self, src: Path, dst: Path) -> None:
        """Upscale a single frame using Real-ESRGAN."""
        # Read as BGR (OpenCV default)
        img = cv2.imread(str(src), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Could not read frame: {src}")

        # RealESRGANer.enhance expects BGR uint8
        output, _ = self._upsampler.enhance(img, outscale=self.scale)

        # Write PNG
        cv2.imwrite(str(dst), output)

    def teardown(self) -> None:
        """Free GPU memory after processing."""
        if self._upsampler is not None:
            del self._upsampler
            self._upsampler = None

        try:
            import torch
            torch.cuda.empty_cache()
            gc.collect()
            self.logger.debug("GPU memory freed")
        except ImportError:
            pass
