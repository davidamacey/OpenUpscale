#!/usr/bin/env python3
"""Run every engine end to end on one video, on one card, and print speed side by side.

    scripts/bench.py VIDEO [--gpu 0] [--engines span,x2plus] [--runs 3] [--height 1080]

Each run goes through openupscale.sh, exactly as a user's does. A run made while the machine was busy (load, or
another program computing on the card) is marked and left out of the medians. The rows are also written as JSON
to results/bench/ (ignored by git: NVIDIA's licence keeps timings of its VSR private).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINES = ("lanczos", "span", "anime", "general", "x2plus", "vsr", "vsr-ultra")
STAGES = ("read", "model", "write")


def nvidia_smi(gpu: int, field: str) -> str:
    command = ["nvidia-smi", f"--id={gpu}", f"--query-gpu={field}", "--format=csv,noheader,nounits"]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


def busy(gpu: int, max_load: float) -> str | None:
    """Why a timing taken now would not count, if so."""
    load = os.getloadavg()[0]
    if load > max_load:
        return f"load {load:.0f}"
    used = int(nvidia_smi(gpu, "utilization.gpu"))
    return f"card already {used}% busy" if used > 5 else None


def wait_until_quiet(gpu: int, max_load: float, seconds: float) -> str | None:
    deadline = time.monotonic() + seconds
    while (why := busy(gpu, max_load)) and time.monotonic() < deadline:
        time.sleep(5)
    return why


def runner_report(output: str) -> dict:
    """The runner's one JSON line; an engine outside the runner has none."""
    for line in output.splitlines():
        if line.startswith('{"engine"'):
            return json.loads(line)
    return {}


def run(script: Path, video: Path, engine: str, args: argparse.Namespace) -> dict:
    row: dict = {"engine": engine, "gpu": args.gpu}
    disturbed = wait_until_quiet(args.gpu, args.max_load, args.wait)
    with tempfile.TemporaryDirectory(prefix="openupscale-bench-", dir=args.scratch) as folder:
        command = [str(script), "upscale", str(video), "-o", folder, "--height", str(args.height),
                   "--gpu", str(args.gpu), "--model", engine, "--motion", args.motion]  # fmt: skip
        began = time.monotonic()
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        row["seconds"] = round(time.monotonic() - began, 2)
        made = next(Path(folder).glob("*.mkv"), None)
        row["ok"] = done.returncode == 0 and made is not None
        row["megabytes"] = round(made.stat().st_size / 1e6, 1) if made else None
    row["load"] = round(os.getloadavg()[0], 1)
    if disturbed is None and row["load"] > args.max_load:
        disturbed = f"load {row['load']:.0f}"
    row["disturbed"] = disturbed
    row["report"] = runner_report(done.stdout)
    if not row["ok"]:
        row["error"] = (done.stdout + done.stderr)[-2000:]
    return row


def frame_count(video: Path) -> int:
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
               "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(video)]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, check=True)
    return int(done.stdout.split(",")[0])


def counted(rows: list[dict]) -> list[dict]:
    """The runs that count: good and undisturbed ones, or all good ones when there are no others."""
    good = [row for row in rows if row["ok"]]
    return [row for row in good if not row["disturbed"]] or good


def median(rows: list[dict], *path: str) -> float | None:
    values = []
    for row in rows:
        value = row
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if value is not None:
            values.append(value)
    return statistics.median(values) if values else None


def show(value: float | None, digits: int = 0) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def lines(engine: str, rows: list[dict], frames: int) -> list[str]:
    """What is printed for one engine: a line of totals, and one of stages for each thread."""
    rows = counted(rows)
    if not rows:
        return [f"{engine:<11} FAILED"]
    seconds = [row["seconds"] for row in rows]
    middle = statistics.median(seconds)
    route = rows[0]["report"].get("route", {})
    mark = "*" if any(row["disturbed"] for row in rows) else ""
    text = [
        (
            f"{engine:<11} {frames / middle:6.1f} fps{mark:<1} {middle:6.1f} s ({min(seconds):.1f} to {max(seconds):.1f})"
            f"  loop {show(median(rows, 'report', 'fps'), 1)} fps, start {show(median(rows, 'report', 'startup_s'), 1)} s"
            f"  gpu/enc/dec {show(median(rows, 'report', 'card', 'gpu', 'mean'))}"
            f"/{show(median(rows, 'report', 'card', 'encoder', 'mean'))}"
            f"/{show(median(rows, 'report', 'card', 'decoder', 'mean'))}%"
            f"  {show(median(rows, 'report', 'card', 'memory_mb'))} MiB"
            f"  {show(median(rows, 'report', 'card', 'cpu_cores'), 1)} cores"
            f"  {' > '.join(str(step) for step in route.values()) or 'no report'}"
        )
    ]
    for thread in STAGES:
        stages = rows[0]["report"].get(thread) or {}
        if stages:
            spent = [
                f"{stage} {show(median(rows, 'report', thread, stage), 1)}" for stage in stages
            ]
            text.append(f"{'':<12}{thread}: {', '.join(spent)} s")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("video", type=Path)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--engines", default=",".join(ENGINES))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--motion", default="progressive")
    parser.add_argument(
        "--max-load", type=float, default=48, help="busier than this does not count"
    )
    parser.add_argument(
        "--wait", type=float, default=300, help="seconds to wait for a quiet machine"
    )
    parser.add_argument("--script", type=Path, default=ROOT / "openupscale.sh",
                        help="another checkout's openupscale.sh, to measure an older version")  # fmt: skip
    parser.add_argument("--scratch", type=Path, help="folder for the outputs while they are made")
    args = parser.parse_args()
    if not shutil.which("nvidia-smi"):
        sys.exit("error: nvidia-smi is missing")

    frames = frame_count(args.video)
    card = nvidia_smi(args.gpu, "name")
    print(f"{args.video.name}: {frames} frames to {args.height} lines on {card} (GPU {args.gpu})")
    results = []
    for engine in args.engines.split(","):
        rows = [run(args.script, args.video, engine, args) for _ in range(args.runs)]
        results += rows
        print("\n".join(lines(engine, rows, frames)), flush=True)
    if any(row["disturbed"] for row in results):
        print("* the machine was busy: a lower bound")
    folder = ROOT / "results" / "bench"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{datetime.now(UTC):%Y%m%d-%H%M%S}-gpu{args.gpu}.json"
    target.write_text(json.dumps({"video": args.video.name, "frames": frames, "card": card,
                                  "height": args.height, "runs": results}, indent=1))  # fmt: skip
    print(f"rows: {target}")
    return 0 if all(row["ok"] for row in results) else 1


if __name__ == "__main__":
    sys.exit(main())
