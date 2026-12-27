"""A stand-in for docker, so that tests need neither the runner image nor a graphics card."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).parents[1] / "runner" / "upscale_frames.py"

# Answers "image inspect" and runs the real runner here with the plain resize, whatever model was asked for.
SCRIPT = f"""#!/usr/bin/env bash
[[ $1 == image ]] && exit 0
while [[ $1 != --engine ]]; do
    [[ $1 == -v && $2 == *:/work ]] && work=${{2%:/work}}
    shift
done
shift 2
exec {sys.executable} {RUNNER} --engine lanczos "${{@/#\\/work/$work}}"
"""


def install(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the stand-in first on PATH for the rest of the test."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker").write_text(SCRIPT)
    (folder / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("OPENUPSCALE_RUNNER", "docker")
