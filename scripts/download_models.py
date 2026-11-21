#!/usr/bin/env python3
"""Download model weights for the video upscaler.

Downloads weights into the weights/ directory (or /weights in Docker).
Models are verified against known checksums after download.

Usage:
    python scripts/download_models.py --phase 1          # Download Phase 1 models
    python scripts/download_models.py --all              # Download all known models
    python scripts/download_models.py --model realesrgan_x4plus  # Single model
    python scripts/download_models.py --status           # Check what's available
    python scripts/download_models.py --force            # Re-download even if present
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import click


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("--phase", type=int, default=None, help="Download models for a specific phase (1, 3).")
@click.option("--all", "download_all", is_flag=True, help="Download all known models.")
@click.option("--model", default=None, help="Download a specific model by name.")
@click.option(
    "--weights-dir",
    type=click.Path(path_type=Path),
    default=None,
    help="Weights directory. Defaults to /weights (Docker) or ./weights.",
)
@click.option("--status", "show_status", is_flag=True, help="Show download status and exit.")
@click.option("--force", is_flag=True, default=False, help="Re-download even if file exists.")
@click.option("--no-verify", is_flag=True, default=False, help="Skip checksum verification.")
def main(
    phase: int | None,
    download_all: bool,
    model: str | None,
    weights_dir: Path | None,
    show_status: bool,
    force: bool,
    no_verify: bool,
) -> None:
    """Download Real-ESRGAN and related model weights."""
    import logging
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    from src.models.model_manager import ModelManager
    from src.models.registry import MODEL_SPECS, PHASE_MODELS

    # Determine weights directory
    if weights_dir is None:
        weights_dir = Path("/weights") if Path("/weights").exists() else Path("weights")

    mm = ModelManager(weights_dir)
    click.echo(f"Weights directory: {weights_dir.resolve()}")

    if show_status:
        mm.print_status()
        return

    verify = not no_verify

    if model:
        if model not in MODEL_SPECS:
            click.secho(
                f"Unknown model: {model}\nAvailable: {', '.join(MODEL_SPECS.keys())}",
                fg="red",
            )
            sys.exit(1)
        click.echo(f"Downloading: {model}")
        mm.download(model, force=force, verify=verify)

    elif phase is not None:
        models = PHASE_MODELS.get(phase)
        if not models:
            click.secho(f"No models defined for phase {phase}", fg="red")
            sys.exit(1)
        click.echo(f"Downloading Phase {phase} models: {models}")
        mm.download_phase(phase, force=force)

    elif download_all:
        click.echo(f"Downloading all {len(MODEL_SPECS)} models...")
        for name in MODEL_SPECS:
            try:
                mm.download(name, force=force, verify=verify)
            except Exception as e:
                click.secho(f"Failed to download {name}: {e}", fg="red")

    else:
        # Default: download Phase 1 minimum required
        click.echo("No specific selection — downloading Phase 1 required models.")
        mm.ensure_phase1()

    # Print final status
    click.echo()
    mm.print_status()


if __name__ == "__main__":
    main()
