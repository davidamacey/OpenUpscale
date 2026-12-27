"""Measure every version of every clip in a request file and write the numbers to a report file.

python -m grader.grade_clips --request request.json --report report.json --models /models

Request: {"clips": [{"baseline": file, "coded_size": [width, height], "versions": {id: file}}]}
Report: {"versions": {id: {metric: {"value", "baseline", "delta"} | {"error"} | null}}, "seconds", "gpu_mb"}
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import av
import cv2

from grader.clips import Clip, Version, survey
from grader.metrics import Encoding, Flicker, Halo

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from grader.metrics import Metric

LOG = logging.getLogger("openupscale.grader")
# What a measurement can raise: torch and OpenCV errors, unreadable files, a failed ffmpeg.
FAILURES = (RuntimeError, ValueError, OSError, cv2.error, subprocess.SubprocessError)


def make_metrics(models: Path, device: str, *, faces: bool) -> list[Metric]:
    from grader.models import Arniqa, EmbeddingMatch, Faces, Lettering, SourceMatch, Uvq

    return [
        Encoding(),
        Arniqa(models, device),
        Uvq(models, device),
        Halo(),
        SourceMatch(device),
        EmbeddingMatch(models, device),
        Lettering(models),
        Flicker(),
        *([Faces(models)] if faces else []),
    ]


def open_clip(request: dict) -> Clip:
    baseline = Path(request["baseline"])
    with av.open(str(baseline)) as reader:
        seconds = float(reader.duration or 0) / av.time_base
    width, height = request["coded_size"]
    return Clip(Version(baseline, survey(baseline)), (width, height), seconds)


class Grader:
    def __init__(self, metrics: Sequence[Metric]) -> None:
        self.metrics = metrics
        self.seconds: dict[str, float] = defaultdict(float)

    def _attempt(self, metric: Metric, what: str, action: Callable[[], dict]) -> dict:
        """One broken measurement must not lose the others; it is reported as an error, not skipped."""
        began = time.perf_counter()
        try:
            return action()
        except FAILURES as error:
            LOG.exception("%s failed on %s", "/".join(metric.names), what)
            return {name: {"error": type(error).__name__} for name in metric.names}
        finally:
            self.seconds[metric.names[0]] += time.perf_counter() - began

    def grade(self, request: dict) -> dict[str, dict]:
        clip = open_clip(request)
        broken: dict[str, dict] = {}
        for metric in self.metrics:
            broken |= self._attempt(
                metric, "the plain resize", partial(self._prepare, metric, clip)
            )
        found = {}
        for key, file in request["versions"].items():
            version = Version(Path(file), clip.baseline.choice)
            readings = dict(broken)
            for metric in self.metrics:
                if metric.names[0] not in broken:
                    readings |= self._attempt(metric, key, partial(self._measure, metric, version))
            found[key] = readings
        return found

    @staticmethod
    def _prepare(metric: Metric, clip: Clip) -> dict:
        metric.prepare(clip)
        return {}

    @staticmethod
    def _measure(metric: Metric, version: Version) -> dict:
        readings = metric.measure(version)
        return {name: asdict(reading) if reading else None for name, reading in readings.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path("/models"))
    parser.add_argument("--device", default="cuda", help="cpu works, slowly")
    parser.add_argument("--faces", action="store_true", help="also compare faces")
    args = parser.parse_args()
    # Not INFO: UVQ logs the ffmpeg command of every file.
    logging.basicConfig(format="%(levelname)s: %(message)s", level=logging.WARNING)
    grader = Grader(make_metrics(args.models, args.device, faces=args.faces))
    versions: dict[str, dict] = {}
    for clip in json.loads(args.request.read_text())["clips"]:
        versions |= grader.grade(clip)
    report = {
        "versions": versions,
        "seconds": {name: round(spent, 2) for name, spent in grader.seconds.items()},
        "gpu_mb": gpu_peak_mb(),
    }
    partial = args.report.with_suffix(".part")
    partial.write_text(json.dumps(report, allow_nan=False))
    partial.replace(args.report)
    return 0


def gpu_peak_mb() -> int:
    import torch

    return round(torch.cuda.max_memory_allocated() / 2**20) if torch.cuda.is_available() else 0


if __name__ == "__main__":
    sys.exit(main())
