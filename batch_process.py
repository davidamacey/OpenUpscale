#!/usr/bin/env python3
"""Batch episode processing CLI.

Discovers all video files in a show directory, registers them with a
SQLite progress tracker, and processes pending episodes through the
upscaling pipeline. Fully resumable — re-running picks up where it left off.

Usage:
    python batch_process.py --show-dir DIR --output-dir DIR [OPTIONS]

Examples:
    # Process all Sample Programme episodes (balanced quality)
    python batch_process.py \\
        --show-dir "/media/tv/Sample Programme" \\
        --output-dir /output/sample_programme \\
        --config configs/shows/sample_programme.yaml \\
        --preset balanced

    # Resume interrupted batch
    python batch_process.py \\
        --show-dir "/media/tv/Sample Programme" \\
        --output-dir /output/sample_programme \\
        --resume

    # Retry failed episodes
    python batch_process.py \\
        --show-dir "/media/tv/Sample Programme" \\
        --output-dir /output/sample_programme \\
        --retry-failed

    # Check status without processing
    python batch_process.py \\
        --show-dir "/media/tv/Sample Programme" \\
        --output-dir /output/sample_programme \\
        --status
"""

from __future__ import annotations

import sys
from pathlib import Path

import click

sys.path.insert(0, str(Path(__file__).parent))


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--show-dir", "-s",
    required=True,
    type=click.Path(exists=True, path_type=Path),
    help="Source show directory on NAS (read-only).",
)
@click.option(
    "--output-dir", "-o",
    required=True,
    type=click.Path(path_type=Path),
    help="Output directory for upscaled episodes.",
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
    help="Show-specific config YAML (e.g. configs/shows/sample_programme.yaml).",
)
@click.option(
    "--db",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to progress SQLite database. Default: <output-dir>/batch_progress.db",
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
    help="Path to model weights directory.",
)
@click.option(
    "--resume",
    is_flag=True,
    default=False,
    help="Resume from existing progress DB (skip already-done episodes).",
)
@click.option(
    "--retry-failed",
    is_flag=True,
    default=False,
    help="Reset failed episodes to pending and retry them.",
)
@click.option(
    "--status",
    "show_status",
    is_flag=True,
    default=False,
    help="Print batch progress status and exit without processing.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Discover episodes and print plan without processing.",
)
@click.option(
    "--limit",
    default=0,
    type=int,
    help="Stop after processing N episodes (0 = unlimited). Useful for testing.",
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
    show_dir: Path,
    output_dir: Path,
    preset: str,
    config: Path | None,
    db: Path | None,
    device: int,
    weights_dir: Path | None,
    resume: bool,
    retry_failed: bool,
    show_status: bool,
    dry_run: bool,
    limit: int,
    verbose: bool,
    quiet: bool,
) -> None:
    """Batch-process an entire TV show directory through the upscaling pipeline."""
    from src.utils.logging_utils import setup_logging
    from src.utils.gpu import log_gpu_status, setup_cuda_env
    from src.config import load_config
    from src.batch.tracker import ProgressTracker
    from src.batch.processor import BatchProcessor

    log_level = "DEBUG" if verbose else ("WARNING" if quiet else "INFO")
    setup_logging(level=log_level, name="upscaler")

    # Set up CUDA
    setup_cuda_env(device)

    # Config
    default_weights = Path("/weights") if Path("/weights").exists() else Path("weights")
    overrides: dict = {
        "gpu": {"device_id": device},
        "weights_dir": str(weights_dir or default_weights),
        "input": {"source_dir": str(show_dir)},
        "output": {"dest_dir": str(output_dir)},
    }

    cfg = load_config(
        preset=preset,
        show_config=config,
        overrides=overrides,
    )

    # Progress DB
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = db or (output_dir / "batch_progress.db")
    tracker = ProgressTracker(db_path)

    # Show status only
    if show_status:
        tracker.print_summary()
        return

    # Check GPU
    gpu_info = log_gpu_status(device)
    click.echo(f"GPU:       {gpu_info or 'CPU'}")
    click.echo(f"Show dir:  {show_dir}")
    click.echo(f"Output:    {output_dir}")
    click.echo(f"DB:        {db_path}")
    click.echo(f"Preset:    {preset}")
    click.echo()

    # Check models
    from src.models.model_manager import ModelManager
    weights_path = Path(cfg.get("weights_dir", "weights"))
    mm = ModelManager(weights_path)
    sr_model = cfg["super_resolution"]["model"]

    if not dry_run and not mm.is_available(sr_model):
        click.secho(
            f"Model weights not found: {sr_model}\n"
            f"Run: python scripts/download_models.py --phase 1",
            fg="red",
        )
        sys.exit(1)

    # Build processor
    processor = BatchProcessor(
        config=cfg,
        tracker=tracker,
        output_dir=output_dir,
        dry_run=dry_run,
        retry_failed=retry_failed,
    )

    # Discover and register episodes
    episodes = processor.discover_and_register(show_dir)

    if not episodes:
        click.secho("No episodes found.", fg="yellow")
        sys.exit(0)

    # Apply limit for testing
    if limit > 0:
        pending = tracker.get_pending()
        click.echo(f"Limit: processing first {limit} of {len(pending)} pending episodes")

    if dry_run:
        click.secho(f"\n[DRY RUN] Discovered {len(episodes)} episodes.", fg="yellow")
        for ep in episodes[:20]:
            click.echo(f"  {ep.season_episode_str} — {ep.path.name}")
        if len(episodes) > 20:
            click.echo(f"  ... and {len(episodes) - 20} more")
        return

    # Run batch
    try:
        if limit > 0:
            # Monkey-patch pending list to limit
            original_get_pending = tracker.get_pending

            def limited_pending():
                return original_get_pending()[:limit]

            tracker.get_pending = limited_pending

        summary = processor.run()

        click.secho(
            f"\nBatch complete: "
            f"{summary.get('done', 0)} done, "
            f"{summary.get('failed', 0)} failed, "
            f"{summary.get('skipped', 0)} skipped",
            fg="green" if summary.get("failed", 0) == 0 else "yellow",
            bold=True,
        )

    except KeyboardInterrupt:
        click.secho("\nBatch interrupted. Run again to resume.", fg="yellow")
        sys.exit(130)


if __name__ == "__main__":
    main()
