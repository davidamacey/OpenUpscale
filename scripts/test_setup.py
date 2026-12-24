#!/usr/bin/env python3
"""Environment verification script.

Checks that all required components are available:
- Python version
- CUDA and PyTorch
- GPU detection and VRAM
- ffmpeg / ffprobe
- Python package imports
- Model weights availability

Run this after setting up the environment (or after building the Docker image).

Usage:
    python scripts/test_setup.py
    python scripts/test_setup.py --verbose
    python scripts/test_setup.py --check-nas   # Also probe a NAS file
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def check(label: str, ok: bool, detail: str = "") -> bool:
    status = "OK " if ok else "FAIL"
    color = "\033[32m" if ok else "\033[31m"
    reset = "\033[0m"
    detail_str = f" — {detail}" if detail else ""
    print(f"  [{color}{status}{reset}] {label}{detail_str}")
    return ok


def section(title: str) -> None:
    print(f"\n{'='*50}")
    print(f"  {title}")
    print(f"{'='*50}")


def run_all_checks(verbose: bool = False, check_nas: bool = False) -> bool:
    all_ok = True

    # ── Python version ────────────────────────────────────────────────────────
    section("Python")
    major, minor = sys.version_info[:2]
    ok = major == 3 and minor >= 11
    all_ok &= check("Python 3.11+", ok, f"{major}.{minor}.{sys.version_info.micro}")

    # ── CUDA / PyTorch ────────────────────────────────────────────────────────
    section("PyTorch / CUDA")
    try:
        import torch
        all_ok &= check("torch importable", True, torch.__version__)
        cuda_ok = torch.cuda.is_available()
        all_ok &= check("CUDA available", cuda_ok)
        if cuda_ok:
            device_count = torch.cuda.device_count()
            all_ok &= check("GPU count", device_count > 0, str(device_count))
            for i in range(device_count):
                props = torch.cuda.get_device_properties(i)
                vram_gb = props.total_memory / 1e9
                check(
                    f"GPU {i}: {props.name}",
                    True,
                    f"{vram_gb:.1f} GB VRAM, CUDA {props.major}.{props.minor}",
                )

            # FP16 support
            fp16_ok = torch.cuda.get_device_capability(0)[0] >= 7
            all_ok &= check("FP16 (half precision) support", fp16_ok)
    except ImportError:
        print("  [SKIP] torch — Docker-only dep (will be available inside container)")

    # ── nvidia-smi ────────────────────────────────────────────────────────────
    section("NVIDIA Tools")
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15,
        )
        ok = result.returncode == 0
        if ok and result.stdout.strip():
            for line in result.stdout.strip().split("\n"):
                name, vram, drv = [x.strip() for x in line.split(",")]
                check(f"nvidia-smi: {name}", True, f"{vram}, driver {drv}")
        else:
            all_ok &= check("nvidia-smi", False, result.stderr.strip()[:80])
    except FileNotFoundError:
        all_ok &= check("nvidia-smi", False, "not found in PATH")

    # ── ffmpeg / ffprobe ─────────────────────────────────────────────────────
    section("FFmpeg")
    for tool in ("ffmpeg", "ffprobe"):
        try:
            result = subprocess.run(
                [tool, "-version"], capture_output=True, text=True, timeout=10,
            )
            ok = result.returncode == 0
            version_line = result.stdout.split("\n")[0] if ok else ""
            version = version_line.split(" ")[2] if ok else "unknown"
            all_ok &= check(f"{tool}", ok, version)
        except FileNotFoundError:
            all_ok &= check(f"{tool}", False, "not found")

    # Check XviD support in ffmpeg (needed for Sample Programme .avi files)
    try:
        result = subprocess.run(
            ["ffmpeg", "-codecs"], capture_output=True, text=True, timeout=10,
        )
        xvid_ok = "xvid" in result.stdout.lower() or "mpeg4" in result.stdout.lower()
        check("ffmpeg XviD/MPEG-4 decode support", xvid_ok)
    except Exception:
        pass

    # ── Python packages ──────────────────────────────────────────────────────
    section("Python Packages")
    # Packages expected in the Docker container (may be absent on host)
    docker_only = {"realesrgan", "basicsr", "opencv-python"}
    packages = [
        ("realesrgan", "realesrgan"),
        ("basicsr", "basicsr"),
        ("cv2", "opencv-python"),
        ("yaml", "PyYAML"),
        ("click", "click"),
        ("rich", "rich"),
        ("tqdm", "tqdm"),
        ("natsort", "natsort"),
        ("PIL", "Pillow"),
    ]
    for import_name, pkg_name in packages:
        try:
            mod = __import__(import_name)
            version = getattr(mod, "__version__", "?")
            check(pkg_name, True, version)
        except ImportError as e:
            if pkg_name in docker_only:
                print(f"  [SKIP] {pkg_name} — Docker-only dep (expected absent on host)")
            else:
                all_ok &= check(pkg_name, False, str(e)[:60])

    # ── Model weights ────────────────────────────────────────────────────────
    section("Model Weights")
    weights_dir = Path("/weights") if Path("/weights").exists() else Path("weights")
    check(f"weights dir: {weights_dir}", weights_dir.exists())

    try:
        from src.models.model_manager import ModelManager
        mm = ModelManager(weights_dir)
        status = mm.status()
        any_available = any(status.values())
        for name, available in status.items():
            if available:
                check(f"Model: {name}", True)
            else:
                print(f"  [MISS] {name} — not downloaded yet")
        if not any_available:
            print("  → Run inside Docker: python scripts/download_models.py --phase 1")
    except Exception as e:
        check("Model registry", False, str(e))

    # ── NAS probe (optional) ─────────────────────────────────────────────────
    if check_nas:
        section("NAS Connectivity")
        nas_path = Path("/media/tv")
        nas_ok = nas_path.exists()
        all_ok &= check("NAS mount /media/tv", nas_ok)

        test_file = Path(
            "/media/tv/Sample Programme/"
            "Sample Programme Season 7/S7E18 - Episode Title.avi"
        )
        if nas_ok and test_file.exists():
            check("Test file accessible", True, f"{test_file.stat().st_size/1e6:.1f} MB")
            try:
                from src.utils.video import probe_video
                info = probe_video(test_file)
                check("ffprobe test file", True, str(info))
            except Exception as e:
                check("ffprobe test file", False, str(e))
        elif nas_ok:
            check("Test file accessible", False, str(test_file))

    # ── Summary ───────────────────────────────────────────────────────────────
    section("Summary")
    if all_ok:
        print("  \033[32m\033[1mAll critical host checks passed!\033[0m")
        print()
        print("  Note: Docker-only deps (torch, realesrgan, cv2) are expected to be")
        print("  absent on the host. They will be available inside the container.")
        print()
        print("  Next: docker compose run --rm verify    # Full in-container check")
        print("        docker compose run --rm download-models  # Get model weights")
    else:
        print("  \033[31m\033[1mSome critical checks failed — see above.\033[0m")

    return all_ok


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Verify video-upscaler environment")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--check-nas", action="store_true", help="Also probe NAS mount")
    args = parser.parse_args()

    ok = run_all_checks(verbose=args.verbose, check_nas=args.check_nas)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
