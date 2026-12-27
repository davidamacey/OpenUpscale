"""Run a command in its own process group, with a time limit and a way to stop all of it."""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass

LOG_TAIL = 8000
POLL_S = 0.5
KILL_GRACE_S = 10


class Stopped(Exception):
    """The command was ended because its work is no longer wanted."""


@dataclass(frozen=True)
class Done:
    code: int
    log: str
    stopped: bool = False
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.code == 0 and not self.stopped


def _tail(handle) -> str:
    size = handle.seek(0, os.SEEK_END)
    handle.seek(max(0, size - 4 * LOG_TAIL))
    # ffmpeg redraws its progress line with carriage returns: keep only the last drawing.
    # PostgreSQL text cannot hold a NUL character.
    lines = handle.read().decode(errors="replace").replace("\0", "").split("\n")
    return "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in lines)[-LOG_TAIL:]


def _signal_group(group: int, number: int) -> None:
    try:
        os.killpg(group, number)
    except ProcessLookupError:
        pass


def _kill(child: subprocess.Popen) -> None:
    _signal_group(child.pid, signal.SIGTERM)
    try:
        child.wait(KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        pass
    # Whatever ignored the request, including grandchildren that outlived the leader.
    _signal_group(child.pid, signal.SIGKILL)
    child.wait()


def run(
    command: list[str],
    *,
    timeout_s: float,
    env: dict[str, str] | None = None,
    should_stop: Callable[[], bool] | None = None,
    on_log: Callable[[str], None] | None = None,
) -> Done:
    with tempfile.TemporaryFile() as output:
        child = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            env={**os.environ, **(env or {})},
            start_new_session=True,
        )
        deadline = time.monotonic() + timeout_s
        stopped = timed_out = False
        reported = time.monotonic()
        try:
            while child.poll() is None:
                if should_stop and should_stop():
                    stopped = True
                    break
                if time.monotonic() > deadline:
                    timed_out = True
                    break
                if on_log and time.monotonic() - reported > 2:
                    # The child writes through its own offset, so reading here does not disturb it.
                    with open(f"/proc/self/fd/{output.fileno()}", "rb") as reader:
                        on_log(_tail(reader))
                    reported = time.monotonic()
                time.sleep(POLL_S)
        finally:
            if child.poll() is None:
                _kill(child)
        log = _tail(output)
    if timed_out:
        return Done(124, f"{log}\nstopped: took longer than {timeout_s:g} s", timed_out=True)
    return Done(child.returncode, log, stopped)
