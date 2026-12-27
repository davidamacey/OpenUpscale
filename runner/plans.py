"""The store of built TensorRT engines: names, locks and what is known about each. Needs no GPU.

An engine works only with the TensorRT version and card model it was built with, so both are in its name. Beside
each engine lies a JSON file that says how it was built and how its pictures compared with the model's own.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

LOG = logging.getLogger("openupscale.runner")


class Refused(RuntimeError):
    """The engine exists but may not be used; the message says why."""


def file_hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass(frozen=True)
class Plan:
    """One engine: this weight file, for this card, built in this way."""

    store: Path
    weights: str
    build: str

    @property
    def file(self) -> Path:
        name = re.sub(r"[^A-Za-z0-9.]+", "-", self.build)
        return self.store / self.weights[:12] / f"{name}.plan"

    @property
    def about(self) -> Path:
        return self.file.with_suffix(".json")

    def _write(self, target: Path, data: bytes) -> None:
        """Whole or not at all, also when two processes write or one is killed."""
        partial = target.with_name(f"{target.name}.{os.getpid()}.part")
        try:
            partial.write_bytes(data)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)

    def read_about(self) -> dict[str, Any]:
        try:
            return json.loads(self.about.read_text())
        except (OSError, ValueError):
            return {}

    @contextmanager
    def _lock(self) -> Iterator[None]:
        """Two workers with the same kind of card must not build the same engine twice."""
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.with_suffix(".lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def load(self, build: Callable[[], bytes]) -> bytes:
        """The engine, built now if there is none that is whole."""
        with self._lock():
            about = self.read_about()
            if about.get("check", {}).get("passed") is False:
                raise Refused(f"its pictures were too far from the model's ({about['check']})")
            if self.file.is_file():
                data = self.file.read_bytes()
                if hashlib.sha256(data).hexdigest() == about.get("sha256"):
                    return data
                LOG.warning("the engine %s is damaged: building it again", self.file.name)
            LOG.info("preparing the model for this card (once, a few minutes at most)")
            began = time.monotonic()
            data = build()
            self._write(self.file, data)
            facts = {
                "weights": self.weights,
                "build": self.build,
                "sha256": hashlib.sha256(data).hexdigest(),
                "build_seconds": round(time.monotonic() - began),
                "check": {},
            }
            self._write(self.about, json.dumps(facts, indent=1).encode())
            return data

    def record(self, check: dict[str, Any]) -> None:
        """Note how the pictures compared. An engine that failed is deleted, and not built again."""
        with self._lock():
            self._write(
                self.about, json.dumps({**self.read_about(), "check": check}, indent=1).encode()
            )
            if not check["passed"]:
                self.file.unlink(missing_ok=True)
