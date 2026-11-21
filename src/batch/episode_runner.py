"""Single-episode pipeline orchestration.

This module is the core of the system: it takes one video file and runs
it through all enabled pipeline stages, returning a result dict.

Called by BatchProcessor for each episode, and also directly by process.py
for single-episode processing.

Two pipeline modes:
  basic     — disk-based: extract PNGs → preprocess → SR → encode
  optimized — streaming: ffmpeg pipe → batch GPU SR → ffmpeg encode (no PNGs)
"""

from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import Any

from ..pipeline.base import Pipeline
from ..pipeline.preprocessor import Preprocessor
from ..pipeline.upscaler import RealESRGANUpscaler
from ..pipeline.encoder import VideoEncoder
from ..utils.video import probe_video, extract_frames
from ..utils.logging_utils import setup_logging

logger = logging.getLogger("upscaler.episode_runner")


def run_episode_pipeline(
    *,
    input_path: Path,
    output_path: Path,
    config: dict[str, Any],
    temp_dir: Path,
    log_file: Path | None = None,
    pipeline_mode: str = "basic",
) -> dict[str, Any]:
    """Run the full upscaling pipeline for a single episode.

    Args:
        input_path: Source video (read-only, never modified).
        output_path: Destination for the upscaled video.
        config: Merged configuration dict.
        temp_dir: Working directory for intermediate frames (basic mode only).
        log_file: Optional per-episode log file.
        pipeline_mode: "basic" (disk-based PNGs) or "optimized" (streaming, no PNGs).

    Returns:
        Result dict with keys: frame_count, input_resolution, output_resolution,
        elapsed_s, output_size_mb, fps.
    """
    if log_file:
        setup_logging(
            level=config.get("log_level", "INFO"),
            log_file=log_file,
            name="upscaler",
        )

    # ── Probe source video ────────────────────────────────────────────────────
    logger.info("Probing: %s", input_path)
    video_info = probe_video(input_path)
    logger.info("%s", video_info)

    if video_info.frame_count == 0:
        raise ValueError(f"Could not determine frame count for {input_path}")

    if pipeline_mode == "optimized":
        return _run_optimized(input_path, output_path, config, video_info)
    else:
        return _run_basic(input_path, output_path, config, temp_dir, video_info)


def _run_optimized(
    input_path: Path,
    output_path: Path,
    config: dict[str, Any],
    video_info: Any,
) -> dict[str, Any]:
    """Streaming pipeline: ffmpeg decode → batch GPU SR → ffmpeg encode.

    No intermediate PNG files.  Preprocessing (deblock/hqdn3d) is baked
    into the ffmpeg decode pass.
    """
    from ..pipeline.optimized_upscaler import OptimizedUpscaler
    from ..utils.video import get_output_dimensions

    t_start = time.monotonic()

    upscaler = OptimizedUpscaler(config)
    upscaler.setup()

    try:
        result = upscaler.process_video(input_path, output_path, video_info)
    finally:
        upscaler.teardown()

    elapsed = time.monotonic() - t_start

    sr_cfg = config.get("super_resolution", {})
    res_cfg = config.get("output_resolution", {})
    out_w, out_h = get_output_dimensions(
        video_info.width, video_info.height,
        sr_cfg.get("scale", 4),
        res_cfg.get("target", "1080p"),
    )

    result.update({
        "input_resolution": video_info.resolution_str,
        "output_resolution": f"{out_w}x{out_h}",
        "elapsed_s": elapsed,
        "stage_stats": {"OptimizedSR": {"frames": result["frame_count"], "elapsed_s": elapsed}},
    })

    logger.info(
        "Episode complete (optimized): %s → %.1f MB | %.2f fps | %.1f min",
        output_path.name, result["output_size_mb"], result["fps"], elapsed / 60,
    )
    return result


def _run_basic(
    input_path: Path,
    output_path: Path,
    config: dict[str, Any],
    temp_dir: Path,
    video_info: Any,
) -> dict[str, Any]:
    """Disk-based pipeline: extract PNGs → preprocess → SR → encode."""
    from ..utils.video import get_output_dimensions

    t_start = time.monotonic()

    # ── 2. Extract frames to temp_dir ─────────────────────────────────────────
    frames_dir = temp_dir / "00_extracted"
    frames_dir.mkdir(parents=True, exist_ok=True)

    logger.info(
        "Extracting %d frames from %s (%.1f min, %s @ %.2f fps)",
        video_info.frame_count,
        input_path.name,
        video_info.duration_s / 60,
        video_info.resolution_str,
        video_info.fps,
    )

    extracted = extract_frames(input_path, frames_dir, format="png")
    logger.info("Extracted %d frames", extracted)
    actual_frame_count = extracted

    # ── 3. Build and run pipeline stages ──────────────────────────────────────
    pipeline_cfg = config.get("pipeline", {})
    stages = []

    if pipeline_cfg.get("preprocessing", True):
        stages.append(Preprocessor(config))

    if pipeline_cfg.get("super_resolution", True):
        sr_model = config.get("super_resolution", {}).get("model", "realesrgan_x4plus")
        logger.info("SR model: %s", sr_model)
        stages.append(RealESRGANUpscaler(config))

    pipeline = Pipeline(stages, temp_root=temp_dir)
    final_frames_dir, stage_stats = pipeline.run(frames_dir)

    # ── 4. Encode final video ──────────────────────────────────────────────────
    sr_cfg = config.get("super_resolution", {})
    res_cfg = config.get("output_resolution", {})
    out_w, out_h = get_output_dimensions(
        video_info.width, video_info.height,
        sr_cfg.get("scale", 4),
        res_cfg.get("target", "1080p"),
    )

    encoder = VideoEncoder(
        config=config,
        source_video=input_path,
        output_path=output_path,
        source_fps=video_info.fps,
        source_width=video_info.width,
        source_height=video_info.height,
    )
    encoder.setup()
    encoder.process(final_frames_dir, output_path.parent)
    encoder.teardown()

    if not encoder.verify_output():
        raise RuntimeError(f"Output verification failed: {output_path}")

    # ── 5. Collect results ────────────────────────────────────────────────────
    elapsed = time.monotonic() - t_start
    out_size = output_path.stat().st_size / 1e6 if output_path.exists() else 0

    result = {
        "frame_count": actual_frame_count,
        "input_resolution": video_info.resolution_str,
        "output_resolution": f"{out_w}x{out_h}",
        "elapsed_s": elapsed,
        "output_size_mb": out_size,
        "stage_stats": stage_stats,
        "fps": actual_frame_count / elapsed if elapsed > 0 else 0,
    }

    logger.info(
        "Episode complete (basic): %s → %.1f MB | %.2f fps | %.1f min",
        output_path.name, out_size, result["fps"], elapsed / 60,
    )
    return result
