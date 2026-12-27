"""The card counters: a recorded sequence is summed up right, and reading ends with the run."""

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from sample import Reading, Sampler, summary

# Read from an RTX A6000 on which another program held 2,890 MiB.
RECORDED = [
    Reading(gpu=0, encoder=0, decoder=0, memory_mb=2890),
    Reading(gpu=62, encoder=95, decoder=12, memory_mb=4200),
    Reading(gpu=98, encoder=99, decoder=14, memory_mb=5010),
    Reading(gpu=40, encoder=90, decoder=10, memory_mb=4998),
]


def test_a_recorded_run_is_summed_up() -> None:
    assert summary(RECORDED) == {
        "readings": 4,
        "gpu": {"mean": 50, "peak": 98, "busy_share": 0.25},
        "encoder": {"mean": 71, "peak": 99, "busy_share": 0.5},
        "decoder": {"mean": 9, "peak": 14, "busy_share": 0.0},
        # Without what the other program held.
        "memory_mb": 2120,
    }


def test_reading_ends_with_the_run() -> None:
    left = iter(RECORDED * 1000)
    seen = threading.Event()

    def read() -> Reading:
        reading = next(left)
        if reading.gpu == 98:
            seen.set()
        return reading

    with pytest.raises(ValueError, match="broke"), Sampler(read, every_s=0.001) as sampler:
        assert seen.wait(10)
        raise ValueError("broke")
    count = len(sampler.readings)
    assert not [t for t in threading.enumerate() if t.name == "sampler"]
    assert sampler.report()["readings"] == count >= 3
