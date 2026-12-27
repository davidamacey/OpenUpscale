"""Every test runs the model runner in this Python, without Docker, unless it asks for something else."""

import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def runner_in_this_python(monkeypatch: pytest.MonkeyPatch) -> None:
    folder = Path(sys.executable).parent
    monkeypatch.setenv("OPENUPSCALE_RUNNER", "local")
    # openupscale.sh calls `python3`.
    monkeypatch.setenv("PATH", str(folder), prepend=":")
