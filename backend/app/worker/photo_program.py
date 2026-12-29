"""The program that enlarges photos (runner/upscale_photos.py), kept running so that the model stays on the card."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from pathlib import Path
from queue import Empty, Queue

from app.config import REPO_ROOT, Settings

LOG = logging.getLogger("openupscale.photos")
END_WITHIN_S = 10


def _version() -> str:
    """For the history that is written into each photo."""
    try:
        return (REPO_ROOT / "VERSION").read_text().strip()
    except FileNotFoundError:
        return "unknown"


class Program:
    def __init__(self, settings: Settings, work: Path) -> None:
        self._child = subprocess.Popen(
            [
                sys.executable, str(REPO_ROOT / "runner/upscale_photos.py"), "--work", str(work),
                "--models", str(settings.model_store_dir), "--version", _version(),
                "--catalogue", str(REPO_ROOT / "models/engines.tsv"),
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True,
        )  # fmt: skip
        self._said: Queue[dict | None] = Queue()
        threading.Thread(target=self._listen, name="photo answers", daemon=True).start()

    def _listen(self) -> None:
        assert self._child.stdout
        for line in self._child.stdout:
            try:
                self._said.put(json.loads(line))
            except ValueError:
                LOG.warning("not an answer: %r", line[:200])
        self._said.put(None)

    def give(self, ask: dict) -> None:
        assert self._child.stdin
        try:
            self._child.stdin.write(json.dumps(ask).encode() + b"\n")
            self._child.stdin.flush()
        except BrokenPipeError:
            pass  # It has ended, which its next answer says.

    def answer(self, wait_s: float) -> dict | None:
        """The next one; None when the program has ended. Raises Empty when there is none in time."""
        return self._said.get(timeout=wait_s) if wait_s else self._said.get_nowait()

    def end(self) -> None:
        """It ends its own child and removes what is unfinished."""
        self._child.terminate()
        try:
            self._child.wait(END_WITHIN_S)
        except subprocess.TimeoutExpired:
            self._child.kill()
            self._child.wait()


__all__ = ["Empty", "Program"]
