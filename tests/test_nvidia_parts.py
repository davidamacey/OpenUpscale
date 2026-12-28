"""NVIDIA's parts for the image from Docker Hub: when they are downloaded and used. No network, no GPU."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
import nvidia_parts


@pytest.fixture
def installs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Stands in for pip, and lists what was installed. As in the published image, nothing is built in."""
    done: list[Path] = []

    def install(target: Path, _work: Path) -> None:
        (target / "nvvfx").mkdir(parents=True)
        done.append(target)

    monkeypatch.setenv("ENGINE_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv(nvidia_parts.SETTING, "yes")
    monkeypatch.setattr(nvidia_parts, "find_spec", lambda _name: None)
    monkeypatch.setattr(nvidia_parts, "_install", install)
    monkeypatch.setattr(nvidia_parts, "NEEDS_GB", 0)
    return done


@pytest.mark.parametrize("answer", ["", "no", "true", "YES", "1"])
def test_only_a_plain_yes_downloads(
    installs: list[Path], monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    monkeypatch.setenv(nvidia_parts.SETTING, answer)
    nvidia_parts.prepare()
    assert not installs
    assert nvidia_parts.environment() == {}
    assert "NVIDIA_LICENSE_ACCEPTED=yes" in nvidia_parts.missing()["vsr"]


def test_they_are_downloaded_once_and_found(installs: list[Path]) -> None:
    nvidia_parts.prepare()
    nvidia_parts.prepare()
    assert len(installs) == 1
    found = nvidia_parts.environment()
    assert found["PYTHONPATH"] == str(nvidia_parts.folder())
    assert (nvidia_parts.folder() / "nvvfx").is_dir()
    assert "npp" in found["LD_LIBRARY_PATH"]


def test_they_are_not_used_after_the_yes_is_taken_back(
    installs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    nvidia_parts.prepare()
    assert installs
    monkeypatch.setenv(nvidia_parts.SETTING, "no")
    assert nvidia_parts.environment() == {}


def test_a_failed_download_leaves_nothing_and_the_start_goes_on(
    installs: list[Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(target: Path, _work: Path) -> None:
        target.mkdir()
        raise OSError("no network")

    good = nvidia_parts._install
    monkeypatch.setattr(nvidia_parts, "_install", fail)
    nvidia_parts.prepare()
    assert "no network" in caplog.text
    assert nvidia_parts.environment() == {}
    assert "could not be downloaded" in nvidia_parts.missing()["vsr-ultra"]
    monkeypatch.setattr(nvidia_parts, "_install", good)
    nvidia_parts.prepare()
    assert len(installs) == 1


def test_an_update_replaces_the_earlier_parts(
    installs: list[Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    nvidia_parts.prepare()
    before = nvidia_parts.folder()
    newer = tmp_path / "newer.txt"
    newer.write_text("other releases")
    monkeypatch.setattr(nvidia_parts, "REQUIREMENTS", newer)
    nvidia_parts.prepare()
    assert len(installs) == 2
    assert nvidia_parts.folder().is_dir()
    assert not before.exists()


def test_an_image_built_here_needs_nothing(
    installs: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nvidia_parts, "find_spec", lambda _name: object())
    monkeypatch.setattr(nvidia_parts, "SEEDVR", Path(sys.executable))
    nvidia_parts.prepare()
    assert not installs
    assert nvidia_parts.environment() == {}
    assert nvidia_parts.missing() == {}


def test_every_download_is_held_to_one_file() -> None:
    lines = [
        line for name in ("nvidia-requirements.txt", "public-requirements.txt")
        for line in nvidia_parts.REQUIREMENTS.with_name(name).read_text().splitlines()
        if line and not line.startswith("#")
    ]  # fmt: skip
    assert len(lines) > 40
    assert all("==" in line and "--hash=sha256:" in line for line in lines)


def test_the_published_image_and_the_local_one_have_the_same_releases() -> None:
    def pins(name: str) -> dict[str, str]:
        text = nvidia_parts.REQUIREMENTS.with_name(name).read_text()
        found = (line.split()[0].split("==") for line in text.splitlines() if "==" in line)
        return dict(pin for pin in found if len(pin) == 2)

    local = pins("requirements.txt")
    apart = pins("public-requirements.txt") | pins("nvidia-requirements.txt")
    # PyAV is built from source in public.Dockerfile.
    assert (
        "av-19.0.2.tar.gz" in (nvidia_parts.REQUIREMENTS.with_name("public.Dockerfile")).read_text()
    )
    assert local.pop("av") == "19.0.2"
    assert local.items() <= apart.items()
