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
        "card_ms": {"model": seconds},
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
    assert "card, each picture: model 12.0 ms" in text


def test_a_busy_machine_gives_a_marked_number() -> None:
    assert "40.0 fps*" in bench.lines("span", [row(30, "load 90")], frames=1200)[0]


def test_an_engine_that_never_ran_is_shown_as_failed() -> None:
    assert bench.lines("span", [row(1, ok=False)], frames=1200)[0].split() == ["span", "FAILED"]


def test_the_report_is_found_between_other_output() -> None:
    assert bench.runner_report('motion: x\n{"engine": "span", "fps": 3}\ndone')["fps"] == 3
    assert bench.runner_report("done") == {}


def test_the_picture_check_names_the_worst_picture_and_what_was_not_used() -> None:
    check = {"passed": True, "pictures": 787, "min_psnr": 70.5, "max_difference": 1}
    done = {"ok": True, "report": {"check": check, "model_fell_back": ["tensorrt: no memory"]}}
    text = bench.picture_line(done)
    assert text is not None
    assert text.split() == [
        "pictures:",
        "pass,",
        "worst",
        "of",
        "787",
        "is",
        "70.5",
        "dB,",
        "largest",
        "difference",
        "1",
        "of",
        "255;",
        "not",
        "used:",
        "tensorrt:",
        "no",
        "memory",
    ]
    last_resort = {**check, "pictures": 0}
    refused = {"ok": True, "report": {"check": last_resort, "model_fell_back": ["torch: too far"]}}
    assert str(bench.picture_line(refused)).split() == [
        "pictures:",
        "FAIL:",
        "torch:",
        "too",
        "far",
    ]
    chosen = {"ok": True, "report": {"check": last_resort, "model_fell_back": []}}
    assert "the reference itself" in str(bench.picture_line(chosen))
    done["report"]["check"]["passed"] = False
    assert "FAIL" in str(bench.picture_line(done))
    assert "FAILED" in str(bench.picture_line({"ok": False, "report": {}}))
    assert "none" in str(bench.picture_line({"ok": True, "report": {}}))
    assert bench.picture_line(None) is None
