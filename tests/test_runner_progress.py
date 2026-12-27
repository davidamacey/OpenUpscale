"""The runner's progress line: right numbers, and few of them in a log."""

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import measure
from measure import Progress, Stopwatch


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def run(out: io.StringIO, total: int | None, frames: int, fps: float) -> list[str]:
    now = 0.0
    progress = Progress(total, out, clock=lambda: now)
    for done in range(1, frames + 1):
        now = (done - 1) / fps
        progress.update(done)
    progress.close()
    return [line.rstrip() for line in out.getvalue().split("\r")[1:]]


@pytest.mark.parametrize(("out", "most"), [(io.StringIO(), 10), (Terminal(), 100)])
def test_an_update_is_drawn_seldom_and_on_one_line(out: io.StringIO, most: int) -> None:
    lines = run(out, total=5000, frames=2500, fps=25)
    assert most - 2 <= len(lines) <= most
    assert out.getvalue().count("\n") == 1


def test_speed_and_time_left() -> None:
    lines = run(io.StringIO(), total=90_000, frames=2500, fps=25)
    # 10 s in, 251 frames are done and the other 89,749 take one hour less ten seconds.
    assert lines[0] == "frame 251 of 90000 (0%), 25.0 fps, 0:59:50 left"


def test_without_a_known_length_there_is_no_guess() -> None:
    assert run(io.StringIO(), total=None, frames=300, fps=25) == ["frame 251, 25.0 fps"]


def test_a_header_that_counts_too_few_frames_does_not_go_below_zero() -> None:
    line = run(io.StringIO(), total=100, frames=300, fps=25)[0]
    assert line == "frame 251 of 100 (100%), 25.0 fps, 0:00:00 left"


def test_a_short_run_writes_nothing() -> None:
    out = io.StringIO()
    assert run(out, total=100, frames=100, fps=25) == []
    assert out.getvalue() == ""


@pytest.mark.parametrize(
    ("warm_up", "block"), [(None, 1), (49, 49)], ids=["one by one", "in windows"]
)
def test_the_speed_counts_the_wait_for_every_picture_it_counts(
    monkeypatch: pytest.MonkeyPatch, warm_up: int | None, block: int
) -> None:
    now = 0.0
    monkeypatch.setattr(measure.time, "perf_counter", lambda: now)
    watch = Stopwatch()
    watch.warm_up = warm_up or watch.warm_up
    for number in range(3 * 49):
        # A block takes as long as its pictures one by one, and the first also loads the model.
        now += (block if number % block == 0 else 0) + (100 if number == 0 else 0)
        watch.lap("wait")
        watch.start(1)
        watch.lap("encode")
    assert watch.timed_frames / watch.wall == 1
    assert watch.report()["wait"] == watch.timed_frames
