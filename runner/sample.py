"""What the graphics card did during a run: NVIDIA's own counters, read in a thread."""

from __future__ import annotations

import os
import threading
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Callable

EVERY_S = 0.25
# A counter above this percentage counts as busy.
BUSY_PERCENT = 90


@dataclass(frozen=True)
class Reading:
    """Percentages of one card, and its memory in use, by everyone, in MiB."""

    gpu: int
    encoder: int
    decoder: int
    memory_mb: int


def summary(readings: list[Reading]) -> dict:
    """Per unit: mean, peak and share of the readings in which it was busy. Memory: the most on top of
    what was in use at the first reading, which other programs hold."""
    if not readings:
        return {}
    rows = [asdict(reading) for reading in readings]
    result: dict = {"readings": len(rows)}
    for unit in ("gpu", "encoder", "decoder"):
        values = [row[unit] for row in rows]
        result[unit] = {
            "mean": round(sum(values) / len(values)),
            "peak": max(values),
            "busy_share": round(sum(v > BUSY_PERCENT for v in values) / len(values), 2),
        }
    result["memory_mb"] = max(row["memory_mb"] for row in rows) - rows[0]["memory_mb"]
    return result


def card_reader(uuid: str) -> Callable[[], Reading]:
    """Reads the card with this UUID: NVML numbers cards differently from CUDA_VISIBLE_DEVICES."""
    import pynvml

    pynvml.nvmlInit()
    card = pynvml.nvmlDeviceGetHandleByUUID(uuid)

    def read() -> Reading:
        return Reading(
            gpu=pynvml.nvmlDeviceGetUtilizationRates(card).gpu,
            encoder=pynvml.nvmlDeviceGetEncoderUtilization(card)[0],
            decoder=pynvml.nvmlDeviceGetDecoderUtilization(card)[0],
            memory_mb=pynvml.nvmlDeviceGetMemoryInfo(card).used >> 20,
        )

    return read


class Sampler:
    """Reads from entering to leaving the context, and counts the process's own CPU time."""

    def __init__(self, read: Callable[[], Reading], every_s: float = EVERY_S) -> None:
        self.readings: list[Reading] = []
        self._read = read
        self._every_s = every_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sampler", daemon=True)

    def _run(self) -> None:
        while not self._stop.wait(self._every_s):
            self.readings.append(self._read())

    def __enter__(self) -> Self:
        # Before the run allocates anything, so that the memory of other programs is known.
        self.readings.append(self._read())
        self._began = os.times()
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._ended = os.times()

    def report(self) -> dict:
        began, ended = self._began, self._ended
        spent = ended.user - began.user + ended.system - began.system
        cores = round(spent / max(ended.elapsed - began.elapsed, 1e-9), 2)
        return {**summary(self.readings), "cpu_cores": cores}
