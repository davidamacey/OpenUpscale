"""Model download, caching, and integrity verification."""

from __future__ import annotations

import hashlib
import logging
import urllib.request
from pathlib import Path

from .registry import MODEL_SPECS, PHASE_MODELS, PHASE1_REQUIRED, ModelSpec

logger = logging.getLogger("upscaler.models")


class DownloadProgress:
    """Simple urllib download progress reporter."""

    def __init__(self, filename: str, size_mb: float) -> None:
        self.filename = filename
        self.size_mb = size_mb
        self._downloaded = 0

    def __call__(self, block_num: int, block_size: int, total_size: int) -> None:
        self._downloaded += block_size
        pct = min(100, self._downloaded * 100 // total_size) if total_size > 0 else 0
        mb = self._downloaded / 1e6
        print(f"\r  {self.filename}: {mb:.1f}/{self.size_mb:.1f} MB ({pct}%)", end="", flush=True)
        if pct >= 100:
            print()


class ModelManager:
    """Manages model weight files: download, verify, and locate."""

    def __init__(self, weights_dir: Path) -> None:
        self.weights_dir = Path(weights_dir)
        self.weights_dir.mkdir(parents=True, exist_ok=True)

    def is_available(self, model_name: str) -> bool:
        """Check if model weights exist on disk."""
        spec = MODEL_SPECS.get(model_name)
        if spec is None:
            return False
        return (self.weights_dir / spec.filename).exists()

    def weights_path(self, model_name: str) -> Path:
        """Return the path to the model weights file."""
        spec = MODEL_SPECS.get(model_name)
        if spec is None:
            raise ValueError(f"Unknown model: {model_name}")
        path = self.weights_dir / spec.filename
        if not path.exists():
            raise FileNotFoundError(
                f"Model weights not found: {path}\n"
                f"Run: python scripts/download_models.py --phase 1"
            )
        return path

    def download(
        self,
        model_name: str,
        *,
        force: bool = False,
        verify: bool = True,
    ) -> Path:
        """Download a model if not already present.

        Args:
            model_name: Key from MODEL_SPECS.
            force: Re-download even if file exists.
            verify: Check SHA256 after download.

        Returns:
            Path to the downloaded weights file.
        """
        spec = MODEL_SPECS.get(model_name)
        if spec is None:
            raise ValueError(f"Unknown model '{model_name}'. Available: {list(MODEL_SPECS.keys())}")

        dest = self.weights_dir / spec.filename

        if dest.exists() and not force:
            logger.info("Already downloaded: %s (%.0f MB)", spec.filename, dest.stat().st_size / 1e6)
            if verify and spec.sha256:
                self._verify_checksum(dest, spec)
            return dest

        logger.info("Downloading %s (%.0f MB)...", spec.filename, spec.size_mb)
        logger.debug("URL: %s", spec.url)

        progress = DownloadProgress(spec.filename, spec.size_mb)
        try:
            urllib.request.urlretrieve(spec.url, dest, reporthook=progress)
        except Exception as e:
            if dest.exists():
                dest.unlink()  # Clean up partial download
            raise RuntimeError(f"Download failed for {spec.filename}: {e}") from e

        logger.info("Downloaded: %s", dest)

        if verify and spec.sha256:
            self._verify_checksum(dest, spec)

        return dest

    def download_phase(self, phase: int, *, force: bool = False) -> list[Path]:
        """Download all models required for a given phase.

        Returns:
            List of downloaded weights paths.
        """
        model_names = PHASE_MODELS.get(phase, [])
        if not model_names:
            logger.warning("No models defined for phase %d", phase)
            return []

        paths = []
        for name in model_names:
            try:
                path = self.download(name, force=force)
                paths.append(path)
            except Exception as e:
                logger.error("Failed to download %s: %s", name, e)
                raise

        return paths

    def ensure_phase1(self) -> None:
        """Ensure minimum Phase 1 models are present, downloading if needed."""
        missing = [m for m in PHASE1_REQUIRED if not self.is_available(m)]
        if not missing:
            return

        logger.info("Downloading required Phase 1 models: %s", missing)
        for name in missing:
            self.download(name)

    def status(self) -> dict[str, bool]:
        """Return availability status for all known models."""
        return {name: self.is_available(name) for name in MODEL_SPECS}

    def print_status(self) -> None:
        """Print a human-readable status table for all models."""
        from rich.console import Console
        from rich.table import Table

        console = Console()
        table = Table(title="Model Status", show_header=True)
        table.add_column("Model", style="cyan")
        table.add_column("File")
        table.add_column("Phase", justify="center")
        table.add_column("Size (MB)", justify="right")
        table.add_column("Available", justify="center")

        for name, spec in MODEL_SPECS.items():
            available = self.is_available(name)
            status_str = "[green]YES[/green]" if available else "[red]NO[/red]"
            table.add_row(
                name,
                spec.filename,
                str(spec.phase),
                f"{spec.size_mb:.0f}",
                status_str,
            )

        console.print(table)

    @staticmethod
    def _verify_checksum(path: Path, spec: ModelSpec) -> None:
        """Verify SHA256 checksum of downloaded file (partial match)."""
        if not spec.sha256:
            return

        logger.debug("Verifying checksum: %s", path.name)
        sha256 = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha256.update(chunk)

        digest = sha256.hexdigest()
        expected = spec.sha256.lower()

        # Allow partial match (first N chars) for flexibility
        match_len = min(len(expected), len(digest))
        if digest[:match_len] != expected[:match_len]:
            path.unlink()
            raise ValueError(
                f"Checksum mismatch for {path.name}!\n"
                f"  Expected: {expected}\n"
                f"  Got:      {digest}\n"
                f"File deleted. Please re-download."
            )
        logger.debug("Checksum OK: %s", path.name)
