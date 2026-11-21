"""Abstract base class for all pipeline stages."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class PipelineStage(ABC):
    """Base class for a single stage in the upscaling pipeline.

    Each stage receives a directory of input frames and writes processed
    frames to an output directory. Stages are composable and swappable.
    """

    def __init__(self, config: dict[str, Any], name: str | None = None) -> None:
        self.config = config
        self.name = name or self.__class__.__name__
        self.logger = logging.getLogger(f"upscaler.pipeline.{self.name.lower()}")
        self._enabled = True

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value

    @abstractmethod
    def process(self, input_dir: Path, output_dir: Path) -> int:
        """Process all frames from input_dir and write to output_dir.

        Args:
            input_dir: Directory containing input frames (frame_XXXXXXXX.png).
            output_dir: Directory to write processed frames to.

        Returns:
            Number of frames processed.
        """

    def run(self, input_dir: Path, output_dir: Path) -> tuple[int, float]:
        """Run the stage with timing. Skips if not enabled.

        Returns:
            (frame_count, elapsed_seconds) tuple.
        """
        if not self.enabled:
            self.logger.debug("Stage %s disabled — skipping", self.name)
            return 0, 0.0

        self.logger.info("Starting stage: %s", self.name)
        output_dir.mkdir(parents=True, exist_ok=True)

        start = time.monotonic()
        count = self.process(input_dir, output_dir)
        elapsed = time.monotonic() - start

        fps = count / elapsed if elapsed > 0 else 0
        self.logger.info(
            "Stage %s complete: %d frames in %.1fs (%.2f fps)",
            self.name, count, elapsed, fps,
        )
        return count, elapsed

    def setup(self) -> None:
        """Optional setup hook called once before processing (e.g. model loading)."""

    def teardown(self) -> None:
        """Optional cleanup hook called after processing (e.g. free GPU memory)."""

    def __repr__(self) -> str:
        status = "enabled" if self.enabled else "disabled"
        return f"{self.__class__.__name__}({status})"


class Pipeline:
    """Orchestrates a sequence of PipelineStages for a single video."""

    def __init__(self, stages: list[PipelineStage], temp_root: Path) -> None:
        self.stages = stages
        self.temp_root = temp_root
        self.logger = logging.getLogger("upscaler.pipeline")

    def run(self, input_frames_dir: Path) -> tuple[Path, dict]:
        """Run all enabled stages in sequence.

        Args:
            input_frames_dir: Directory containing source frames from extraction.

        Returns:
            (final_output_dir, stats_dict) where final_output_dir contains
            the processed frames ready for encoding.
        """
        current_dir = input_frames_dir
        stats: dict[str, Any] = {}

        for i, stage in enumerate(self.stages):
            if not stage.enabled:
                self.logger.debug("Skipping disabled stage: %s", stage.name)
                continue

            # Each stage writes to its own subdirectory
            stage_dir = self.temp_root / f"stage_{i:02d}_{stage.name.lower()}"
            stage.setup()

            try:
                count, elapsed = stage.run(current_dir, stage_dir)
                stats[stage.name] = {"frames": count, "elapsed_s": elapsed}
                current_dir = stage_dir
            finally:
                stage.teardown()

        return current_dir, stats
