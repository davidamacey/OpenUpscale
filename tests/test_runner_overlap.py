"""The runner's three threads: order, bounds, and that no failure or signal leaves one waiting."""

import faulthandler
import itertools
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "runner"
sys.path.insert(0, str(RUNNER))
from overlap import run_overlapped

LIMIT_S = 30


@pytest.fixture(autouse=True)
def time_limit() -> Iterator[None]:
    """A deadlock would hang the whole suite, so print where every thread waits and end it instead."""
    faulthandler.dump_traceback_later(LIMIT_S, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


def slow(seconds: float, item: int) -> int:
    time.sleep(seconds)
    return item


@pytest.mark.parametrize("slowest", ["read", "work", "write"])
def test_order_is_kept_whichever_stage_is_slowest(slowest: str) -> None:
    pause = {stage: 0.003 if stage == slowest else 0 for stage in ("read", "work", "write")}
    result = run_overlapped(
        (slow(pause["read"], n) for n in range(60)),
        lambda items: (slow(pause["work"], n * 2) for n in items),
        lambda items: [slow(pause["write"], n) for n in items],
        depth=2,
    )
    assert result == [n * 2 for n in range(60)]


def test_reading_waits_for_a_slow_writer() -> None:
    read = 0
    ahead = []

    def numbers():
        nonlocal read
        while read < 40:
            read += 1
            yield read

    def write(items: Iterator[int]) -> None:
        for item in items:
            time.sleep(0.005)
            ahead.append(read - item)

    run_overlapped(numbers(), lambda items: items, write, depth=2)
    # Two in each queue, and one in the hands of the reader and of the worker.
    assert 1 <= max(ahead) <= 6


@pytest.mark.parametrize("failing", ["read", "work", "write"])
@pytest.mark.parametrize("at", [0, 20])
def test_a_failure_in_any_stage_ends_the_run(failing: str, at: int) -> None:
    closed = threading.Event()

    def step(stage: str, n: int) -> int:
        if stage == failing and n == at:
            raise ValueError(f"{stage} broke")
        return n

    def endless():
        try:
            for n in itertools.count():
                yield step("read", n)
        finally:
            closed.set()

    with pytest.raises(ValueError, match=f"{failing} broke"):
        run_overlapped(
            endless(),
            lambda items: (step("work", n) for n in items),
            lambda items: [step("write", n) for n in items],
            depth=2,
        )
    assert closed.is_set()
    assert not [t for t in threading.enumerate() if t.name.startswith("runner")]


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_stop_signal_ends_the_runner_and_removes_its_output(
    tmp_path: Path, number: signal.Signals
) -> None:
    source, target = tmp_path / "long.mkv", tmp_path / "out.mkv"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc=size=640x480:rate=25:duration=100", "-c:v", "mpeg4", source],
                   check=True)  # fmt: skip
    command = [sys.executable, RUNNER / "upscale_frames.py", "--engine", "lanczos",
               "--encoder", "x265", "--width", "640", "--height", "480",
               "--input", source, "--output", target]  # fmt: skip
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as child:
        try:
            while not (target.exists() and target.stat().st_size):
                assert child.poll() is None
                time.sleep(0.02)
            child.send_signal(number)
            assert child.wait(timeout=10) == 128 + number
            assert child.stdout
            assert child.stdout.read() == ""
        finally:
            child.kill()
    assert not target.exists()
