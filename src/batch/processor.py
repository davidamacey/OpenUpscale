"""Batch episode processor: orchestrates the full pipeline for many episodes.

Discovers episodes, registers them with the progress tracker, then processes
them one by one (or in parallel workers, though GPU serialization is typical).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel

from ..utils.episode_parser import discover_episodes, EpisodeInfo
from ..utils.video import probe_video
from ..utils.logging_utils import get_logger
from .tracker import ProgressTracker, STATUS_DONE, STATUS_FAILED

console = Console()
logger = get_logger("batch.processor")


class BatchProcessor:
    """Processes a directory of TV episodes through the upscaling pipeline."""

    def __init__(
        self,
        config: dict[str, Any],
        tracker: ProgressTracker,
        output_dir: Path,
        *,
        dry_run: bool = False,
        retry_failed: bool = False,
    ) -> None:
        self.config = config
        self.tracker = tracker
        self.output_dir = Path(output_dir)
        self.dry_run = dry_run
        self.retry_failed = retry_failed
        self.output_dir.mkdir(parents=True, exist_ok=True)

        batch_cfg = config.get("batch", {})
        self.temp_root = Path(batch_cfg.get("temp_dir", "/tmp/video-upscaler"))
        self.keep_frames = batch_cfg.get("keep_frames", False)
        self.log_dir = Path(batch_cfg.get("log_dir", "logs"))

    def discover_and_register(self, source_dir: Path) -> list[EpisodeInfo]:
        """Walk source_dir, parse episodes, register in tracker."""
        input_cfg = self.config.get("input", {})
        extensions = tuple(input_cfg.get("extensions", [".avi", ".mkv", ".mp4", ".ts"]))
        recursive = input_cfg.get("recursive", True)

        episodes = discover_episodes(source_dir, extensions, recursive)

        if not episodes:
            logger.warning("No episodes found in %s", source_dir)
            return []

        # Determine output paths
        batch_data = []
        for ep in episodes:
            out_name = _make_output_filename(ep, self.config)
            out_path = self.output_dir / out_name
            batch_data.append({
                "input_path": ep.path,
                "output_path": out_path,
                "season": ep.season,
                "episode": ep.episode,
                "show_name": ep.show_name or source_dir.name,
            })

        newly_registered = self.tracker.register_batch(batch_data)
        logger.info(
            "Registered %d episodes (%d new)", len(episodes), newly_registered
        )
        return episodes

    def run(self) -> dict[str, int]:
        """Process all pending episodes. Returns summary counts."""
        if self.retry_failed:
            count = self.tracker.retry_failed()
            logger.info("Reset %d failed episodes to pending", count)

        pending = self.tracker.get_pending()
        if not pending:
            logger.info("No pending episodes — nothing to do")
            self.tracker.print_summary()
            return self.tracker.summary()

        total = len(pending)
        logger.info("Processing %d pending episodes", total)
        console.print(Panel(f"Starting batch: [bold]{total}[/bold] episodes to process"))

        for i, ep_record in enumerate(pending, 1):
            input_path = ep_record.input
            output_path = Path(ep_record.output_path) if ep_record.output_path else None

            console.rule(
                f"[bold cyan]{i}/{total}[/bold cyan] "
                f"{ep_record.season_episode} — {input_path.name}"
            )

            if self.dry_run:
                logger.info("[DRY RUN] Would process: %s", input_path)
                continue

            if output_path is None:
                output_path = self.output_dir / (input_path.stem + "_upscaled.mkv")

            self._process_episode(input_path, output_path, ep_record)

        self.tracker.print_summary()
        return self.tracker.summary()

    def _process_episode(
        self,
        input_path: Path,
        output_path: Path,
        ep_record: Any,
    ) -> None:
        """Process a single episode through the full pipeline."""
        from .episode_runner import run_episode_pipeline

        self.tracker.mark_processing(input_path)
        start = time.monotonic()

        # Create isolated temp directory for this episode
        ep_temp = self.temp_root / f"ep_{ep_record.id}_{input_path.stem[:30]}"
        ep_temp.mkdir(parents=True, exist_ok=True)

        # Per-episode log file
        log_path = self.log_dir / (ep_record.show_name or "unknown") / f"{input_path.stem}.log"

        try:
            result = run_episode_pipeline(
                input_path=input_path,
                output_path=output_path,
                config=self.config,
                temp_dir=ep_temp,
                log_file=log_path,
            )

            elapsed = time.monotonic() - start
            self.tracker.mark_done(
                input_path,
                output_path=output_path,
                duration_s=elapsed,
                frame_count=result.get("frame_count"),
                input_resolution=result.get("input_resolution"),
                output_resolution=result.get("output_resolution"),
            )

            fps = result.get("frame_count", 0) / elapsed if elapsed > 0 else 0
            logger.info(
                "Done: %s → %s in %.1fs (%.1f fps throughput)",
                input_path.name,
                output_path.name,
                elapsed,
                fps,
            )

        except Exception as e:
            elapsed = time.monotonic() - start
            error_str = f"{type(e).__name__}: {e}"
            logger.error("Failed: %s — %s", input_path.name, error_str)
            self.tracker.mark_failed(input_path, error_str)

        finally:
            if not self.keep_frames and ep_temp.exists():
                shutil.rmtree(ep_temp, ignore_errors=True)
                logger.debug("Cleaned temp dir: %s", ep_temp)


def _make_output_filename(ep: EpisodeInfo, config: dict) -> str:
    """Generate output filename from episode info and config."""
    out_cfg = config.get("output", {})
    fmt = out_cfg.get("format", "mkv")
    target = config.get("output_resolution", {}).get("target", "1080p")

    show = ep.show_name or "Show"
    show_clean = show.replace(" ", ".")

    if ep.season and ep.episode:
        return f"{show_clean}.S{ep.season:02d}E{ep.episode:02d}.{target}.HEVC.mkv"
    else:
        # Fallback: just append _upscaled
        stem = ep.path.stem
        return f"{stem}.{target}.HEVC.{fmt}"
