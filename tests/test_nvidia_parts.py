"""NVIDIA's parts in the image from Docker Hub: when they are used. No network, no GPU."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "runner"
sys.path.insert(0, str(RUNNER))
import nvidia_parts


@pytest.fixture
def parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """NVIDIA's parts where the published image has them; nothing is found in the venv."""
    folder = tmp_path / "nvidia"
    (folder / "nvvfx").mkdir(parents=True)
    monkeypatch.setattr(nvidia_parts, "PARTS", folder)
    monkeypatch.setattr(nvidia_parts, "find_spec", lambda _name: None)
    monkeypatch.setenv(nvidia_parts.SETTING, "yes")
    return folder


@pytest.mark.parametrize("answer", ["", "no", "true", "YES", "1"])
def test_only_a_plain_yes_turns_them_on(
    parts: Path, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    monkeypatch.setenv(nvidia_parts.SETTING, answer)
    assert nvidia_parts.environment() == {}
    assert "NVIDIA_LICENSE_ACCEPTED=yes" in nvidia_parts.missing()["vsr"]


def test_with_a_yes_a_program_finds_them(parts: Path) -> None:
    found = nvidia_parts.environment()
    assert found["PYTHONPATH"] == str(parts)
    assert str(parts / "nvidia/npp/lib") in found["LD_LIBRARY_PATH"]


@pytest.mark.parametrize(("answer", "seen"), [("yes", True), ("no", False)])
def test_the_command_that_is_run_sees_them_only_after_a_yes(
    parts: Path, monkeypatch: pytest.MonkeyPatch, answer: str, seen: bool
) -> None:
    ran: list[str | None] = []
    monkeypatch.setenv(nvidia_parts.SETTING, answer)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "")
    monkeypatch.setattr(sys, "argv", ["nvidia_parts.py", "run", "true"])
    monkeypatch.setattr(os, "execvp", lambda *_: ran.append(os.environ.get("PYTHONPATH")))
    nvidia_parts.main()
    assert ran == [str(parts) if seen else None]


def test_an_image_built_here_needs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nvidia_parts, "PARTS", tmp_path / "none")
    monkeypatch.setattr(nvidia_parts, "find_spec", lambda _name: object())
    monkeypatch.setattr(nvidia_parts, "SEEDVR", Path(sys.executable))
    assert nvidia_parts.environment() == {}
    assert nvidia_parts.missing() == {}


def test_every_download_is_held_to_one_file() -> None:
    lines = [
        line for name in ("nvidia-requirements.txt", "public-requirements.txt")
        for line in (RUNNER / name).read_text().splitlines()
        if line and not line.startswith("#")
    ]  # fmt: skip
    assert len(lines) > 40
    assert all("==" in line and "--hash=sha256:" in line for line in lines)


def test_the_published_image_and_the_local_one_have_the_same_releases() -> None:
    def pins(name: str) -> dict[str, str]:
        text = (RUNNER / name).read_text()
        found = (line.split()[0].split("==") for line in text.splitlines() if "==" in line)
        return dict(pin for pin in found if len(pin) == 2)

    local = pins("requirements.txt")
    apart = pins("public-requirements.txt") | pins("nvidia-requirements.txt")
    # PyAV is built from source in public.Dockerfile.
    assert "av-19.0.2.tar.gz" in (RUNNER / "public.Dockerfile").read_text()
    assert local.pop("av") == "19.0.2"
    assert local.items() <= apart.items()
