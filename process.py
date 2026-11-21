#!/usr/bin/env python3
"""Single-episode upscaling CLI.

Usage:
    python process.py --input VIDEO --output-dir DIR [OPTIONS]

Examples:
    # Process one episode with balanced quality
    python process.py \\
        --input "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \\
        --output-dir /output/sample_programme \\
        --preset balanced

    # Fast test run (skip denoise, CRF 23)
    python process.py \\
        --input /media/tv/... \\
        --output-dir /tmp/test_output \\
        --preset fast

    # Custom config override
    python process.py \\
        --input video.avi \\
        --output-dir out/ \\
        --config configs/shows/sample_programme.yaml \\
        --preset quality

    # Dry run — probe only, no processing
    python process.py --input video.avi --output-dir out/ --dry-run
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import click

# Ensure src/ is importable when run from project root
sys.path.insert(0, str(Path(__file__).parent))


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--input", "-i",
    required=True,
    type=click.Path(exists=True, path_type=Path),
    help="Input video file path.",
)
@click.option(
    "--output-dir", "-o",
    required=True,
    type=click.Path(path_type=Path),
    help="Directory for the output upscaled video.",
)
@click.option(
    "--preset", "-p",
    type=click.Choice(["fast", "balanced", "quality"]),
    default="balanced",
    show_default=True,
    help="Quality preset.",
)
@click.option(
    "--config", "-c",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to a show-specific YAML config file.",
)
@click.option(
    "--target", "-t",
    type=click.Choice(["1080p", "4k", "720p", "native"]),
    default=None,
    help="Output resolution target. Overrides config.",
)
@click.option(
    "--model", "-m",
    default=None,
    help="SR model override (e.g. realesrgan_x4plus_anime).",
)
@click.option(
    "--device", "-d",
    default=0,
    type=int,
    show_default=True,
    help="CUDA device index.",
)
@click.option(
    "--weights-dir",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to model weights directory. Defaults to ./weights or /weights in Docker.",
)
@click.option(
    "--pipeline",
    type=click.Choice(["basic", "optimized"]),
    default="optimized",
    show_default=True,
    help=(
        "Pipeline mode.  "
        "'optimized' streams frames through memory (no PNGs, batch GPU inference, nvenc). "
        "'basic' extracts PNGs to disk first (original behaviour)."
    ),
)
@click.option(
    "--batch-size",
    default=None,
    type=int,
    help=(
        "Batch size for optimized pipeline (frames per GPU forward pass). "
        "Defaults to 'auto' (estimated from available VRAM)."
    ),
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Probe video and print plan, but do not process.",
)
@click.option(
    "--verbose", "-v",
    is_flag=True,
    default=False,
    help="Enable DEBUG logging.",
)
@click.option(
    "--quiet", "-q",
    is_flag=True,
    default=False,
    help="Only log warnings and errors.",
)
def main(
    input: Path,
    output_dir: Path,
    preset: str,
    config: Path | None,
    target: str | None,
    model: str | None,
    device: int,
    weights_dir: Path | None,
    pipeline: str,
    batch_size: int | None,
    dry_run: bool,
    verbose: bool,
    quiet: bool,
) -> None:
    """Upscale a single video episode using Real-ESRGAN."""
    from src.utils.logging_utils import setup_logging
    from src.utils.gpu import log_gpu_status, setup_cuda_env
    from src.utils.video import probe_video
    from src.config import load_config

    log_level = "DEBUG" if verbose else ("WARNING" if quiet else "INFO")
    setup_logging(level=log_level, name="upscaler")

    # Set up CUDA environment
    setup_cuda_env(device)

    # Load and merge config
    overrides: dict = {"gpu": {"device_id": device}}
    if target:
        overrides["output_resolution"] = {"target": target}
    if model:
        overrides["super_resolution"] = {"model": model}
    if weights_dir:
        overrides["weights_dir"] = str(weights_dir)
    if batch_size is not None:
        overrides.setdefault("super_resolution", {})["batch_size"] = batch_size

    # Find default weights dir
    default_weights = Path("/weights") if Path("/weights").exists() else Path("weights")
    if not weights_dir:
        overrides["weights_dir"] = str(default_weights)

    cfg = load_config(
        preset=preset,
        show_config=config,
        overrides=overrides,
    )

    # Log GPU status
    gpu_info = log_gpu_status(device)

    # Probe input
    from src.utils.video import probe_video
    video_info = probe_video(input)
    click.echo(f"\nInput:  {video_info}")

    # Determine output path
    output_dir.mkdir(parents=True, exist_ok=True)
    out_fmt = cfg.get("output", {}).get("format", "mkv")
    out_target = cfg.get("output_resolution", {}).get("target", "1080p")
    output_path = output_dir / f"{input.stem}.{out_target}.HEVC.{out_fmt}"

    click.echo(f"Output:   {output_path}")
    click.echo(f"Preset:   {preset} | Model: {cfg['super_resolution']['model']}")
    click.echo(f"Pipeline: {pipeline}")
    click.echo(f"GPU:      {gpu_info or 'CPU (very slow)'}")

    if dry_run:
        click.secho("\n[DRY RUN] Configuration validated. No processing performed.", fg="yellow")
        import yaml, sys
        yaml.dump(cfg, sys.stdout, default_flow_style=False)
        return

    if output_path.exists() and not cfg.get("output", {}).get("overwrite", False):
        click.secho(f"Output already exists: {output_path}", fg="yellow")
        click.secho("Use --config output.overwrite=true to overwrite.", fg="yellow")
        sys.exit(0)

    # Check model weights
    from src.models.model_manager import ModelManager
    weights_dir_path = Path(cfg.get("weights_dir", "weights"))
    mm = ModelManager(weights_dir_path)
    sr_model = cfg["super_resolution"]["model"]

    if not mm.is_available(sr_model):
        click.secho(
            f"\nModel weights not found: {sr_model}\n"
            f"Download with: python scripts/download_models.py --phase 1",
            fg="red",
        )
        sys.exit(1)

    # Run pipeline
    click.echo()
    t_start = time.monotonic()

    import tempfile
    from src.batch.episode_runner import run_episode_pipeline

    temp_dir = Path(cfg.get("batch", {}).get("temp_dir", "/tmp/video-upscaler"))
    ep_temp = temp_dir / f"single_{input.stem[:40]}"

    try:
        result = run_episode_pipeline(
            input_path=input,
            output_path=output_path,
            config=cfg,
            temp_dir=ep_temp,
            pipeline_mode=pipeline,
        )

        elapsed = time.monotonic() - t_start
        click.secho(
            f"\nDone in {elapsed/60:.1f} min | "
            f"{result['frame_count']} frames @ {result['fps']:.1f} fps | "
            f"Output: {result['output_size_mb']:.1f} MB",
            fg="green",
            bold=True,
        )

    except KeyboardInterrupt:
        click.secho("\nInterrupted by user.", fg="yellow")
        sys.exit(130)

    except Exception as e:
        click.secho(f"\nError: {e}", fg="red", err=True)
        if verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)

    finally:
        # Clean up temp directory unless keep_frames requested
        if not cfg.get("batch", {}).get("keep_frames", False) and ep_temp.exists():
            import shutil
            shutil.rmtree(ep_temp, ignore_errors=True)


if __name__ == "__main__":
    main()
