"""GPU detection, VRAM management, and device selection."""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass

logger = logging.getLogger("upscaler.gpu")


@dataclass
class GPUInfo:
    device_id: int
    name: str
    vram_total_mb: int
    vram_free_mb: int
    driver_version: str
    cuda_capability: tuple[int, int]

    @property
    def vram_total_gb(self) -> float:
        return self.vram_total_mb / 1024

    @property
    def vram_free_gb(self) -> float:
        return self.vram_free_mb / 1024

    def __str__(self) -> str:
        return (
            f"GPU {self.device_id}: {self.name} | "
            f"{self.vram_total_gb:.1f} GB total, {self.vram_free_gb:.1f} GB free | "
            f"CUDA {self.cuda_capability[0]}.{self.cuda_capability[1]}"
        )


def get_gpu_info(device_id: int = 0) -> GPUInfo | None:
    """Query GPU info using nvidia-smi and torch."""
    try:
        import torch

        if not torch.cuda.is_available():
            logger.warning("CUDA not available")
            return None

        device_count = torch.cuda.device_count()
        if device_id >= device_count:
            logger.error("GPU %d not found (only %d GPUs detected)", device_id, device_count)
            return None

        device = torch.device(f"cuda:{device_id}")
        props = torch.cuda.get_device_properties(device)

        # Query free VRAM via nvidia-smi for accuracy
        vram_free_mb = _query_free_vram_mb(device_id)

        return GPUInfo(
            device_id=device_id,
            name=props.name,
            vram_total_mb=props.total_memory // (1024 * 1024),
            vram_free_mb=vram_free_mb,
            driver_version=_get_driver_version(),
            cuda_capability=(props.major, props.minor),
        )
    except ImportError:
        logger.error("PyTorch not installed — cannot query GPU")
        return None
    except Exception as e:
        logger.error("Error querying GPU: %s", e)
        return None


def _query_free_vram_mb(device_id: int) -> int:
    """Use nvidia-smi to get free VRAM in MB."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                f"--id={device_id}",
                "--query-gpu=memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return int(result.stdout.strip())
    except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
        pass

    # Fallback: use torch
    try:
        import torch

        free, _ = torch.cuda.mem_get_info(device_id)
        return free // (1024 * 1024)
    except Exception:
        return 0


def _get_driver_version() -> str:
    """Get NVIDIA driver version via nvidia-smi."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return result.stdout.strip().split("\n")[0].strip()
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return "unknown"


def select_tile_size(vram_free_mb: int, half_precision: bool = True) -> int:
    """Auto-select Real-ESRGAN tile size based on available VRAM.

    Conservative estimates for Real-ESRGAN x4plus in FP16:
        tile 256  → ~2.5 GB
        tile 512  → ~6 GB
        tile 1024 → ~18 GB
        tile 0    → full image (40+ GB, for single high-res frame)
    """
    factor = 1.0 if not half_precision else 0.55  # FP16 uses ~55% of FP32 VRAM

    thresholds = [
        (int(20000 * factor), 1024),
        (int(8000 * factor), 512),
        (int(3000 * factor), 256),
    ]
    for required_mb, tile in thresholds:
        if vram_free_mb >= required_mb:
            return tile

    logger.warning(
        "Very low VRAM (%d MB free) — using minimum tile_size=128. "
        "This will be slow.",
        vram_free_mb,
    )
    return 128


def setup_cuda_env(device_id: int = 0) -> None:
    """Set CUDA environment variables for consistent device selection."""
    os.environ["CUDA_VISIBLE_DEVICES"] = str(device_id)
    os.environ["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"


def log_gpu_status(device_id: int = 0) -> GPUInfo | None:
    """Log GPU info and return GPUInfo. Logs a warning if GPU unavailable."""
    info = get_gpu_info(device_id)
    if info is None:
        logger.warning("No GPU available — processing will fall back to CPU (very slow)")
    else:
        logger.info("%s", info)
        if info.vram_free_mb < 4000:
            logger.warning(
                "Low free VRAM (%d MB) — consider closing other GPU applications",
                info.vram_free_mb,
            )
    return info
