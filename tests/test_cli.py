"""Tests for openupscale.sh that need ffmpeg but no GPU or Docker."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "openupscale.sh"


def make_clip(path: Path, size: str, sar: str = "1/1") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:duration=0.2",
         "-vf", f"setsar={sar}", "-c:v", "mpeg4", str(path)],
        check=True,
    )  # fmt: skip
    return path


def run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *map(str, args)], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize(
    ("size", "sar", "expected"),
    [
        ("640x480", "1/1", "1440x1080, model anime"),
        ("720x480", "8/9", "1440x1080"),
        ("496x368", "1/1", "1456x1080"),
        ("1280x720", "1/1", "1920x1080"),
        # 16:9 and 4:3 but for the rounding of one line in the source.
        ("624x350", "1/1", "(1920x1080"),
        ("624x352", "1/1", "(1920x1080"),
        ("720x404", "1/1", "(1920x1080"),
        ("852x480", "1/1", "(1920x1080"),
        ("500x376", "1/1", "(1440x1080"),
        # Two lines or more are a shape of their own.
        ("720x400", "1/1", "(1944x1080"),
        ("480x272", "1/1", "(1906x1080"),
    ],
)
def test_plan_keeps_picture_shape(tmp_path: Path, size: str, sar: str, expected: str) -> None:
    clip = make_clip(tmp_path / "in" / "a.avi", size, sar)
    result = run("upscale", clip, "-o", tmp_path / "out", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout


def test_folder_plan_mirrors_subfolders_and_writes_nothing(tmp_path: Path) -> None:
    make_clip(tmp_path / "show" / "Season 1" / "e 01.avi", "320x240")
    result = run("upscale", tmp_path / "show", "-o", tmp_path / "out", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"{tmp_path}/out/Season 1/e 01.1080p.mkv" in result.stdout
    assert not (tmp_path / "out").exists()


def test_refuses_to_write_inside_the_source_folder(tmp_path: Path) -> None:
    make_clip(tmp_path / "show" / "a.avi", "320x240")
    result = run("upscale", tmp_path / "show", "-o", tmp_path / "show" / "new")
    assert result.returncode != 0
    assert "must not be inside" in result.stderr
    assert not (tmp_path / "show" / "new").exists()


def test_rejects_unknown_height(tmp_path: Path) -> None:
    result = run("upscale", tmp_path, "--height", "999")
    assert result.returncode != 0
    assert "--height must be" in result.stderr
