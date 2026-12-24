"""Preprocessing stage: deblock and denoise using ffmpeg filters.

For DVD rips (XviD MPEG-4), hqdn3d is effective at removing:
- Mosquito noise (DCT artifacts around edges)
- MPEG blocking artifacts
- Film grain / chroma noise

The pp=al filter additionally handles deblocking more aggressively.
These are applied per-frame before super-resolution.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from tqdm import tqdm

from .base import PipelineStage

logger = logging.getLogger("upscaler.pipeline.preprocessor")


class Preprocessor(PipelineStage):
    """ffmpeg-based deblock/denoise preprocessing stage.

    Converts raw extracted frames (PNG) through ffmpeg filters before SR.
    For most DVD rips this stage meaningfully improves SR output quality.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config, name="Preprocessor")
        prep_cfg = config.get("preprocessing", {})
        self.deblock = prep_cfg.get("deblock", True)
        self.denoise = prep_cfg.get("denoise", True)
        # hqdn3d: luma_spatial:chroma_spatial:luma_temporal:chroma_temporal
        # Strength 1-5 is subtle, 6-10 is aggressive. Default 3 for DVD rips.
        self.denoise_strength = prep_cfg.get("denoise_strength", 3)

    def _build_filter_chain(self) -> str:
        """Build ffmpeg -vf filter chain string."""
        filters = []

        if self.deblock:
            # pp=al: post-processing auto-level deblocking
            # deblock: ffmpeg native deblocking filter
            filters.append("deblock=filter=strong:block=8")

        if self.denoise:
            s = self.denoise_strength
            # hqdn3d params: luma_s:chroma_s:luma_t:chroma_t
            # Chroma gets slightly stronger treatment (XviD chroma is often worse)
            luma_s = s
            chroma_s = min(s + 1, 10)
            luma_t = s * 2
            chroma_t = min(s * 2 + 1, 20)
            filters.append(f"hqdn3d={luma_s}:{chroma_s}:{luma_t}:{chroma_t}")

        return ",".join(filters) if filters else ""

    def process(self, input_dir: Path, output_dir: Path) -> int:
        """Apply deblock/denoise filters to all PNG frames."""
        output_dir.mkdir(parents=True, exist_ok=True)
        frames = sorted(input_dir.glob("frame_*.png"))

        if not frames:
            raise ValueError(f"No frames found in {input_dir}")

        filter_chain = self._build_filter_chain()

        if not filter_chain:
            # Nothing to do — copy frames via symlinks for efficiency
            self.logger.info("No filters enabled — symlinking frames")
            for f in frames:
                (output_dir / f.name).symlink_to(f.resolve())
            return len(frames)

        self.logger.info(
            "Applying filters to %d frames: %s", len(frames), filter_chain
        )

        processed = 0
        with tqdm(total=len(frames), desc="Preprocess", unit="frame", leave=False) as pbar:
            for frame in frames:
                out_path = output_dir / frame.name
                self._process_frame(frame, out_path, filter_chain)
                processed += 1
                pbar.update(1)

        return processed

    def _process_frame(self, src: Path, dst: Path, filter_chain: str) -> None:
        """Apply filter chain to a single frame via ffmpeg."""
        cmd = [
            "ffmpeg", "-y",
            "-loglevel", "error",
            "-i", str(src),
            "-vf", filter_chain,
            "-pix_fmt", "rgb24",
            str(dst),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise RuntimeError(
                f"ffmpeg preprocessing failed for {src.name}: {result.stderr}"
            )
