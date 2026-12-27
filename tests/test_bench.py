"""The benchmark's sums: which runs count, and what is printed for an engine."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bench


def row(seconds: float, disturbed: str | None = None, *, ok: bool = True) -> dict:
    report = {
        "fps": 100.0,
        "startup_s": 4.0,
        "route": {"decode": "cpu", "model": "torch-fp16"},
        "model": {"wait": seconds / 2},
        "card": {"gpu": {"mean": 80}, "memory_mb": 900, "cpu_cores": 1.5},
    }
    return {"ok": ok, "seconds": seconds, "disturbed": disturbed, "report": report}


def test_disturbed_and_failed_runs_do_not_count() -> None:
    rows = [row(10), row(30, "load 90"), row(12), row(99, ok=False), row(14)]
    text = "\n".join(bench.lines("span", rows, frames=1200))
    assert "100.0 fps " in text
    assert "12.0 s (10.0 to 14.0)" in text
    assert "80/-/-%  900 MiB  1.5 cores  cpu > torch-fp16" in text
    assert "model: wait 6.0 s" in text


def test_a_busy_machine_gives_a_marked_number() -> None:
    assert "40.0 fps*" in bench.lines("span", [row(30, "load 90")], frames=1200)[0]


def test_an_engine_that_never_ran_is_shown_as_failed() -> None:
    assert bench.lines("span", [row(1, ok=False)], frames=1200)[0].split() == ["span", "FAILED"]


def test_the_report_is_found_between_other_output() -> None:
    assert bench.runner_report('motion: x\n{"engine": "span", "fps": 3}\ndone')["fps"] == 3
    assert bench.runner_report("done") == {}
