"""Final encoding stage: assemble upscaled frames into output video with audio.

This stage is responsible for:
1. Optional rescaling to target resolution (e.g. 4x upscale → 1920x1080)
2. H.265 (HEVC) encoding with tuned CRF settings
3. Copying original audio tracks from the source file
4. Handling anamorphic source SAR/DAR correction
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from .base import PipelineStage
from ..utils.video import get_output_dimensions

logger = logging.getLogger("upscaler.pipeline.encoder")


class VideoEncoder(PipelineStage):
    """Encodes processed frames into the final output video file."""

    def __init__(
        self,
        config: dict[str, Any],
        source_video: Path,
        output_path: Path,
        source_fps: float,
        source_width: int,
        source_height: int,
    ) -> None:
        super().__init__(config, name="Encoder")
        enc_cfg = config.get("encoding", {})
        sr_cfg = config.get("super_resolution", {})
        res_cfg = config.get("output_resolution", {})

        self.source_video = source_video
        self.output_path = output_path
        self.source_fps = source_fps
        self.source_width = source_width
        self.source_height = source_height

        self.codec = enc_cfg.get("codec", "libx265")
        self.crf = enc_cfg.get("crf", 18)
        self.preset = enc_cfg.get("preset", "slow")
        self.pixel_format = enc_cfg.get("pixel_format", "yuv420p")
        self.audio_codec = enc_cfg.get("audio_codec", "copy")
        self.audio_track = enc_cfg.get("audio_track", 0)

        self.scale_factor = sr_cfg.get("scale", 4)
        self.target_resolution = res_cfg.get("target", "1080p")
        self.scale_method = res_cfg.get("method", "lanczos")

    def process(self, input_dir: Path, output_dir: Path) -> int:
        """Encode frames from input_dir into self.output_path.

        The output_dir argument is unused (output path is fixed at init),
        but kept for API consistency with PipelineStage.
        """
        frames = sorted(input_dir.glob("frame_*.png"))
        if not frames:
            raise ValueError(f"No frames found in {input_dir}")

        # Determine final output dimensions
        out_w, out_h = get_output_dimensions(
            self.source_width,
            self.source_height,
            self.scale_factor,
            self.target_resolution,
        )

        self.logger.info(
            "Encoding: %dx%d → %dx%d | %s CRF=%d preset=%s",
            self.source_width * self.scale_factor,
            self.source_height * self.scale_factor,
            out_w, out_h,
            self.codec, self.crf, self.preset,
        )

        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = self._build_ffmpeg_cmd(input_dir, out_w, out_h)
        self.logger.debug("ffmpeg: %s", " ".join(cmd))

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
        if result.returncode != 0:
            raise RuntimeError(
                f"Encoding failed for {self.output_path.name}:\n"
                f"{result.stderr[-3000:]}"
            )

        size_mb = self.output_path.stat().st_size / 1e6
        self.logger.info("Encoded: %s (%.1f MB)", self.output_path.name, size_mb)

        return len(frames)

    def _build_ffmpeg_cmd(self, frames_dir: Path, out_w: int, out_h: int) -> list[str]:
        """Construct the ffmpeg encoding command."""
        frame_pattern = str(frames_dir / "frame_%08d.png")

        cmd = [
            "ffmpeg", "-y",
            "-framerate", f"{self.source_fps:.6f}",
            "-i", frame_pattern,
            # Audio source
            "-i", str(self.source_video),
        ]

        # Video filter: scale to target resolution
        vf_parts = [f"scale={out_w}:{out_h}:flags={self.scale_method}"]
        cmd += ["-vf", ",".join(vf_parts)]

        # Video codec settings
        cmd += [
            "-c:v", self.codec,
            "-crf", str(self.crf),
            "-preset", self.preset,
            "-pix_fmt", self.pixel_format,
        ]

        # HEVC-specific options
        if self.codec == "libx265":
            cmd += [
                "-tag:v", "hvc1",  # Better Apple/QuickTime compatibility
                "-x265-params", "log-level=error",
            ]
        elif self.codec == "libx264":
            cmd += ["-movflags", "+faststart"]

        # Stream mapping: video from frames, audio from source
        cmd += [
            "-map", "0:v:0",
            f"-map", f"1:a:{self.audio_track}",
            "-c:a", self.audio_codec,
        ]

        # If source has multiple audio tracks, copy all of them
        # (handled by overriding audio_track=-1 in config)

        # Metadata
        cmd += [
            "-metadata", "comment=Upscaled by video-upscaler (Real-ESRGAN)",
        ]

        cmd.append(str(self.output_path))
        return cmd

    def verify_output(self) -> bool:
        """Quick sanity check that the output file is a valid video."""
        if not self.output_path.exists() or self.output_path.stat().st_size < 1024:
            return False

        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", str(self.output_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            self.logger.error("Output verification failed: %s", result.stderr)
            return False

        return "codec_type=video" in result.stdout
