#!/usr/bin/env python3
"""GPU throughput benchmark for the optimized upscaling pipeline.

Tests batch sizes 1, 2, 4, 8, 16, 32, 64, 128 and reports:
  - Frames per second at each batch size
  - Peak VRAM usage at each batch size
  - Recommended optimal batch size
  - Extrapolated processing time for a full episode and full show

Usage:
    # Basic benchmark with default test file
    python scripts/benchmark.py

    # Explicit file and batch sizes to test
    python scripts/benchmark.py \\
        --input "/media/tv/Sample Programme/Sample Programme Season 7/S7E18 - Episode Title.avi" \\
        --batch-sizes 8,16,32,64 \\
        --frames 300

    # Also run the optimized pipeline end-to-end (decode+infer+encode) with best batch size
    python scripts/benchmark.py --full-pipeline --output-dir /tmp/bench_out
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import click

sys.path.insert(0, str(Path(__file__).parent.parent))

DEFAULT_INPUT = (
    "/media/tv/Sample Programme/"
    "Sample Programme Season 7/S7E18 - Episode Title.avi"
)
DEFAULT_WEIGHTS = Path("/weights") if Path("/weights").exists() else Path("weights")

# Full show estimate: 203 episodes, 22.2 min each @ 29.97 fps
SHOW_EPISODES = 203
EPISODE_FRAMES = int(22.2 * 60 * 29.97)


def _table_row(label: str, value: str, highlight: bool = False) -> str:
    line = f"  {label:<30} {value}"
    if highlight:
        return f"\033[1;32m{line}\033[0m"
    return line


def print_results_table(results, optimal, baseline_fps: float | None = None) -> None:
    """Pretty-print benchmark results with optional comparison to baseline."""
    click.echo()
    click.echo("=" * 72)
    click.echo("  BATCH SIZE BENCHMARK RESULTS")
    click.echo("=" * 72)
    click.echo(
        f"  {'batch':>6}  {'fps':>8}  {'VRAM peak':>12}  {'speedup':>8}  "
        f"{'ep time':>10}  status"
    )
    click.echo("  " + "-" * 68)

    for r in sorted(results, key=lambda x: x.batch_size):
        is_best = (optimal is not None and r.batch_size == optimal.batch_size)
        speedup = f"{r.fps / baseline_fps:.1f}x" if baseline_fps and baseline_fps > 0 else "—"
        ep_min = EPISODE_FRAMES / r.fps / 60 if r.fps > 0 else 9999

        row = (
            f"  {r.batch_size:>6}  {r.fps:>8.2f}  {r.vram_peak_mb:>10.0f} MB  "
            f"{speedup:>8}  {ep_min:>8.1f} min"
        )
        if is_best:
            click.echo(f"\033[1;32m{row}  ← OPTIMAL\033[0m")
        else:
            click.echo(row)

    click.echo("  " + "-" * 68)

    if optimal:
        ep_min = EPISODE_FRAMES / optimal.fps / 60
        show_hours = ep_min * SHOW_EPISODES / 60
        click.echo()
        click.echo(f"  Optimal batch size:     {optimal.batch_size}")
        click.echo(f"  Throughput:             {optimal.fps:.2f} fps")
        click.echo(f"  Peak VRAM:              {optimal.vram_peak_mb:.0f} MB")
        click.echo(f"  Model VRAM:             {optimal.vram_model_mb:.0f} MB")
        click.echo(f"  Activation overhead:    {optimal.vram_peak_mb - optimal.vram_model_mb:.0f} MB")
        click.echo(f"  Episode time (est.):    {ep_min:.1f} min  ({EPISODE_FRAMES} frames)")
        click.echo(f"  Full show (est.):       {show_hours:.1f} hours  ({SHOW_EPISODES} episodes)")
        if baseline_fps and baseline_fps > 0:
            speedup = optimal.fps / baseline_fps
            click.echo(f"  Speedup vs baseline:    {speedup:.1f}x  (baseline {baseline_fps:.2f} fps)")

    click.echo("=" * 72)


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--input", "-i",
    default=DEFAULT_INPUT,
    show_default=True,
    type=click.Path(path_type=Path),
    help="Video file to benchmark against.",
)
@click.option(
    "--weights-dir", "-w",
    default=None,
    type=click.Path(path_type=Path),
    help="Model weights directory. Defaults to ./weights or /weights.",
)
@click.option(
    "--model", "-m",
    default="realesrgan_x4plus",
    show_default=True,
    help="SR model name.",
)
@click.option(
    "--device", "-d",
    default=0,
    type=int,
    show_default=True,
    help="CUDA device index.",
)
@click.option(
    "--batch-sizes", "-b",
    default="1,2,4,8,16,32,64,128",
    show_default=True,
    help="Comma-separated list of batch sizes to test.",
)
@click.option(
    "--frames", "-f",
    default=200,
    show_default=True,
    type=int,
    help="Number of frames to process per batch-size test.",
)
@click.option(
    "--fp32",
    is_flag=True,
    default=False,
    help="Use FP32 instead of FP16.",
)
@click.option(
    "--full-pipeline",
    is_flag=True,
    default=False,
    help=(
        "After the batch benchmark, also run the full streaming pipeline "
        "(decode + infer + encode) at the optimal batch size for comparison."
    ),
)
@click.option(
    "--output-dir",
    default=None,
    type=click.Path(path_type=Path),
    help="Output directory for --full-pipeline test. Defaults to /tmp/bench_out.",
)
@click.option(
    "--baseline-fps",
    default=1.36,
    show_default=True,
    type=float,
    help="Baseline fps for speedup comparison (default = measured basic pipeline).",
)
@click.option(
    "--verbose", "-v",
    is_flag=True,
    default=False,
    help="Enable DEBUG logging.",
)
def main(
    input: Path,
    weights_dir: Path | None,
    model: str,
    device: int,
    batch_sizes: str,
    frames: int,
    fp32: bool,
    full_pipeline: bool,
    output_dir: Path | None,
    baseline_fps: float,
    verbose: bool,
) -> None:
    """Benchmark Real-ESRGAN batch inference throughput on the RTX A6000."""
    from src.utils.logging_utils import setup_logging
    from src.utils.gpu import setup_cuda_env, log_gpu_status
    from src.utils.video import probe_video
    from src.pipeline.optimized_upscaler import (
        benchmark_batch_sizes, find_optimal_batch_size, OptimizedUpscaler,
    )

    setup_logging(level="DEBUG" if verbose else "INFO", name="upscaler")
    setup_cuda_env(device)

    weights_path = weights_dir or (
        Path("/weights") if Path("/weights").exists() else Path("weights")
    )

    # ── Validate inputs ──────────────────────────────────────────────────
    if not input.exists():
        click.secho(f"Input file not found: {input}", fg="red")
        sys.exit(1)

    weights_file = weights_path / "RealESRGAN_x4plus.pth"
    if not weights_file.exists():
        click.secho(
            f"Model weights not found: {weights_file}\n"
            f"Run: python scripts/download_models.py --phase 1",
            fg="red",
        )
        sys.exit(1)

    # ── Parse batch sizes ────────────────────────────────────────────────
    try:
        bs_list = [int(x.strip()) for x in batch_sizes.split(",") if x.strip()]
    except ValueError:
        click.secho(f"Invalid --batch-sizes: {batch_sizes}", fg="red")
        sys.exit(1)

    half_precision = not fp32

    # ── GPU info ─────────────────────────────────────────────────────────
    click.echo()
    click.echo("=" * 72)
    click.echo("  VIDEO UPSCALER — GPU THROUGHPUT BENCHMARK")
    click.echo("=" * 72)
    gpu_info = log_gpu_status(device)
    video_info = probe_video(input)
    click.echo()
    click.echo(f"  Input:      {video_info}")
    click.echo(f"  Model:      {model}")
    click.echo(f"  Precision:  {'FP16' if half_precision else 'FP32'}")
    click.echo(f"  Frames:     {frames} per batch-size test")
    click.echo(f"  Batch sizes:{bs_list}")
    click.echo()

    # ── Run batch inference benchmark ────────────────────────────────────
    click.echo("Running batch size sweep (inference only, no encode)…")
    t_bench_start = time.monotonic()

    results = benchmark_batch_sizes(
        weights_dir=weights_path,
        input_path=input,
        device_id=device,
        model_name=model,
        batch_sizes=bs_list,
        frames_per_run=frames,
        half_precision=half_precision,
    )

    t_bench = time.monotonic() - t_bench_start
    click.echo(f"Benchmark completed in {t_bench:.1f}s")

    optimal = find_optimal_batch_size(results)
    print_results_table(results, optimal, baseline_fps)

    if not results:
        click.secho("No successful results — check VRAM and weights.", fg="red")
        sys.exit(1)

    # ── Optional: full pipeline end-to-end test ──────────────────────────
    if full_pipeline:
        if optimal is None:
            click.secho("No optimal batch size found — skipping full pipeline test.", fg="yellow")
        else:
            out_dir = output_dir or Path("/tmp/bench_out")
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / f"{input.stem}.bench.mkv"

            click.echo()
            click.echo("=" * 72)
            click.echo(f"  FULL PIPELINE TEST (batch_size={optimal.batch_size})")
            click.echo("=" * 72)
            click.echo(f"  Output: {out_path}")
            click.echo()

            config = {
                "super_resolution": {
                    "model": model,
                    "scale": 4,
                    "half_precision": half_precision,
                    "batch_size": optimal.batch_size,
                },
                "gpu": {"device_id": device},
                "encoding": {"crf": 23, "preset": "fast", "audio_track": 0},
                "preprocessing": {"deblock": True, "denoise": True, "denoise_strength": 3},
                "output_resolution": {"target": "1080p"},
                "weights_dir": str(weights_path),
            }

            upscaler = OptimizedUpscaler(config)
            upscaler.setup()

            try:
                t0 = time.monotonic()
                result = upscaler.process_video(input, out_path, video_info)
                elapsed = time.monotonic() - t0

                click.echo()
                click.secho("Full pipeline result:", bold=True)
                click.echo(f"  Frames:       {result['frame_count']}")
                click.echo(f"  Elapsed:      {elapsed/60:.1f} min")
                click.echo(f"  Throughput:   {result['fps']:.2f} fps")
                click.echo(f"  Peak VRAM:    {result['vram_peak_mb']:.0f} MB")
                click.echo(f"  Encoder:      {result['encoder']}")
                click.echo(f"  Output size:  {result['output_size_mb']:.1f} MB")

                ep_min = EPISODE_FRAMES / result['fps'] / 60
                show_hours = ep_min * SHOW_EPISODES / 60
                click.echo(f"  Ep time est.: {ep_min:.1f} min")
                click.echo(f"  Show est.:    {show_hours:.1f} hours")

                if baseline_fps > 0:
                    speedup = result['fps'] / baseline_fps
                    click.secho(
                        f"  Speedup:      {speedup:.1f}x over {baseline_fps:.2f} fps baseline",
                        fg="green", bold=True,
                    )
            finally:
                upscaler.teardown()

    click.echo()
    if optimal:
        click.secho(
            f"Recommended: --pipeline optimized with batch_size={optimal.batch_size}",
            fg="green", bold=True,
        )


if __name__ == "__main__":
    main()
