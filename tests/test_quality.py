"""scripts/quality.py says what it lacks before hours of work, and finds the model store by itself. No model runs."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quality


def program(folder: Path, name: str, script: str) -> None:
    (folder / name).write_text(f"#!/bin/sh\n{script}\n")
    (folder / name).chmod(0o755)


@pytest.mark.parametrize("script", ["quality.py", "codec_quality.py"])
def test_an_ffmpeg_without_vmaf_is_refused_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    program(tmp_path, "ffmpeg", 'echo " .. vmafmotion V->V x"')
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    done = subprocess.run([sys.executable, ROOT / "scripts" / script, "none.mkv"], capture_output=True,
                          text=True, check=False)  # fmt: skip
    assert done.returncode == 1
    assert "libvmaf" in done.stderr
    assert "Traceback" not in done.stderr


def test_an_ffmpeg_with_vmaf_is_taken(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program(tmp_path, "ffmpeg", 'echo " .. libvmaf VV->V x"')
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    assert quality.needs_vmaf() is None


def test_the_graders_image_and_weights_are_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    program(tmp_path, "docker", "exit 1")
    with pytest.raises(SystemExit, match="--web"):
        quality.needs_grader("worker", tmp_path)
    program(tmp_path, "docker", "exit 0")
    with pytest.raises(SystemExit, match="fetch_models.sh grading"):
        quality.needs_grader("worker", tmp_path)


def test_the_model_store_is_that_of_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MODEL_STORE_DIR", str(tmp_path / "my store"))
    assert quality.model_store() == str(tmp_path / "my store")
