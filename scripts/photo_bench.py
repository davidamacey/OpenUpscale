#!/usr/bin/env python3
"""Measure `openupscale.sh photo` on one card: each model, size and format, with the model kept loaded.

    .venv/bin/python scripts/photo_bench.py [--gpu 0] [--engines x4plus,webphoto] [--megapixels 1,4,12,48]
        [--formats jpg,heic] [--photos 20] [--scale 2]

The photos are generated, noisy and all different. They go to the runner image as the web app's worker gives them, a
few ahead. Printed for each run, with the targets of docs/design/image_upscaling_plan.md: how busy the card was, the
whole time against that of the model alone, the first photo, and the memory of the card and of the runner. The rows are
also written as JSON to results/photo-bench/. Another program on the card makes the figures worthless: look first.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

import numpy as np
import pillow_heif
import pyvips

ROOT = Path(__file__).resolve().parents[1]
EVERY_S = 0.25


def generate(folder: Path, megapixels: float, suffix: str, count: int) -> list[Path]:
    """4:3 pictures with soft shapes and noise, so that they are neither easy to compress nor all alike."""
    width = round((megapixels * 1e6 * 4 / 3) ** 0.5 / 16) * 16
    height = width * 3 // 4
    made = []
    for number in range(count):
        noise = pyvips.Image.gaussnoise(width, height, sigma=12, mean=0, seed=number)
        shapes = pyvips.Image.perlin(width, height, cell_size=256, seed=number) * 100 + 120
        picture = (shapes + noise).bandjoin([shapes * 0.8 + noise, shapes * 0.6 + noise])
        picture = picture.cast("uchar").copy(interpretation="srgb")
        path = folder / f"{number:03}.{suffix}"
        if suffix == "heic":
            pixels = np.ascontiguousarray(picture.numpy())
            pillow_heif.from_bytes("RGB", (width, height), pixels.tobytes()).save(path, quality=90)
        else:
            picture.write_to_file(str(path))
        made.append(path)
    return made


def nvidia_smi(gpu: int, *fields: str) -> list[int]:
    command = ["nvidia-smi", f"--id={gpu}", f"--query-gpu={','.join(fields)}",
               "--format=csv,noheader,nounits"]  # fmt: skip
    line = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    return [int(value) for value in line.split(",")]


class Card:
    """Its load and memory, read from entering to leaving."""

    def __init__(self, gpu: int) -> None:
        self._gpu = gpu
        self.readings: list[tuple[float, int, int]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(EVERY_S):
            load, used = nvidia_smi(self._gpu, "utilization.gpu", "memory.used")
            self.readings.append((time.monotonic(), load, used))

    def __enter__(self) -> Self:
        self.before = nvidia_smi(self._gpu, "memory.used")[0]
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()


def summary(began: float, rows: list[tuple[float, dict[str, Any]]], card: Card) -> dict[str, Any]:
    """rows: the answers of the photos that were done, each with its time."""
    if not rows:
        return {}
    first, last = rows[0][0], rows[-1][0]
    model = [row["stages"]["card"] for _, row in rows]
    result: dict[str, Any] = {
        "photos": len(rows),
        "first_s": round(first - began, 1),
        "first_model_s": round(model[0], 1),
        "read_s": round(sum(row["stages"]["read"] for _, row in rows) / len(rows), 2),
        "write_s": round(sum(row["stages"]["write"] for _, row in rows) / len(rows), 2),
        "card_mb": max((used for _, _, used in card.readings), default=card.before) - card.before,
    }
    if len(rows) > 1:
        # From the first photo's end on: loading the model is not part of it.
        loads = [load for at, load, _ in card.readings if first <= at <= last]
        result["model_s"] = round(sum(model[1:]) / (len(rows) - 1), 2)
        result["s_per_photo"] = round((last - first) / (len(rows) - 1), 2)
        result["over_model_percent"] = round((last - first) / sum(model[1:]) * 100 - 100)
        result["busy_percent"] = round(sum(loads) / len(loads)) if loads else None
    return result


def run(engine: str, photos: list[Path], folder: Path, args: argparse.Namespace) -> dict[str, Any]:
    out = folder / "out"
    (out / ".work").mkdir(parents=True)
    rows: list[tuple[float, dict[str, Any]]] = []
    # What the whole container used at most, by the kernel's own count, which includes files it keeps in memory.
    script = (
        'python /repo/runner/upscale_photos.py "$@"; echo "peak $(cat /sys/fs/cgroup/memory.peak)"'
    )
    command = [
        "docker", "run", "--rm", "-i", "--gpus", f"device={args.gpu}", "--network", "none",
        "--user", f"{os.getuid()}:{os.getgid()}", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{ROOT}:/repo:ro", "-v", f"{args.models}:/models:ro", "-v", f"{folder}:/bench",
        "--entrypoint", "bash", args.image, "-c", script, "bash", "--work", "/bench/out/.work",
    ]  # fmt: skip
    failed: list[str] = []
    peak = None
    with Card(args.gpu) as card:
        began = time.monotonic()
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as child:
            assert child.stdin and child.stdout
            for number, photo in enumerate(photos):
                job = {"id": str(number), "source": f"/bench/in/{photo.name}", "engine": engine,
                       "target": f"/bench/out/{photo.stem}.jpg", "scale": args.scale}  # fmt: skip
                child.stdin.write(json.dumps(job) + "\n")
            child.stdin.close()
            for line in child.stdout:
                if line.startswith("peak "):
                    peak = round(int(line.split()[1]) / 1e9, 1)
                    continue
                row = json.loads(line)
                if row["state"] == "done":
                    rows.append((time.monotonic(), row))
                elif row["state"] == "failed":
                    failed.append(row["note"])
    return {**summary(began, rows, card), "runner_gb": peak, "failed": failed}


def settings() -> tuple[str, str]:
    """The runner image and the model store of this checkout."""
    script = f'ROOT={str(ROOT)!r}; source "$ROOT/scripts/checks.sh"; echo "$runner_image"; echo "$model_store"'
    done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)
    image, store = done.stdout.splitlines()
    return image, store


def main() -> int:
    image, store = settings()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument(
        "--engines", default="x4plus,webphoto,bhi-dat2,anime6b,text2hd,general,lanczos"
    )
    parser.add_argument("--megapixels", default="1,4,12,48")
    parser.add_argument("--formats", default="jpg,heic")
    parser.add_argument("--photos", type=int, default=20)
    parser.add_argument("--scale", type=int, choices=(2, 4), default=2)
    parser.add_argument("--image", default=image)
    parser.add_argument("--models", default=store)
    args = parser.parse_args()
    rows, failed = [], 0
    for size in map(float, args.megapixels.split(",")):
        for suffix in args.formats.split(","):
            for engine in args.engines.split(","):
                with tempfile.TemporaryDirectory(prefix="photo-bench-") as name:
                    folder = Path(name)
                    (folder / "in").mkdir()
                    photos = generate(folder / "in", size, suffix, args.photos)
                    row = {"engine": engine, "megapixels": size, "format": suffix,
                           **run(engine, photos, folder, args)}  # fmt: skip
                rows.append(row)
                failed += len(row["failed"])
                sys.stdout.write(json.dumps(row) + "\n")
                sys.stdout.flush()
    results = ROOT / "results" / "photo-bench"
    results.mkdir(parents=True, exist_ok=True)
    path = results / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-gpu{args.gpu}.json"
    path.write_text(json.dumps(rows, indent=1))
    sys.stdout.write(f"written to {path.relative_to(ROOT)}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
