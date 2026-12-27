"""The clean-up filters around the model: deblock, denoise and dehalo before it, grain after. Needs ffmpeg only."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

import pytest

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT))
from grader.frames import BLOCKINESS

SAME_SIZE = ("--height", "480", "--force", "--model", "lanczos", "--quality", "4")
# A picture with edges, flat parts and fine lines, that also moves.
PICTURE = "testsrc2=size=640x480:rate=25:duration=0.8,gblur=sigma=1"


def ffmpeg(*args: object) -> str:
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-y", *map(str, args)],
        check=True, capture_output=True, text=True,
    )  # fmt: skip
    return done.stdout + done.stderr


def make(path: Path, vf: str = "null", *coding: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        PICTURE,
        "-vf",
        f"{vf},format=yuv420p",
        *(coding or ("-c:v", "ffv1")),
        path,
    )
    return path


def upscale(source: Path, out: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    motion = () if "--motion" in args else ("--motion", "progressive")
    return subprocess.run(
        [str(ROOT / "openupscale.sh"), "upscale", str(source), "-o", str(out), *SAME_SIZE, *motion, *args],
        capture_output=True, text=True, check=False, timeout=120,
        env={**os.environ, "OPENUPSCALE_ENCODER": "x265", **env},
    )  # fmt: skip


def made(source: Path, out: Path, *args: str) -> Path:
    result = upscale(source, out, *args)
    assert result.returncode == 0, result.stderr
    return out / f"{source.stem}.480p.mkv"


def likeness(file: Path, clean: Path) -> float:
    """PSNR of the brightness, in dB."""
    said = ffmpeg("-i", file, "-i", clean, "-lavfi", "[0][1]psnr", "-f", "null", "-")
    return float(re.search(r"PSNR y:([\d.]+)", said)[1])


def values(file: Path, filters: str, key: str) -> list[float]:
    said = ffmpeg(
        "-i", file, "-vf", f"{filters},metadata=print:key={key}:file=-", "-f", "null", "-"
    )
    return [float(value) for value in re.findall(rf"{re.escape(key)}=([\d.]+)", said)]


def times(file: Path) -> list[str]:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time", "-of", "csv=p=0",
         str(file)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.split()


@pytest.mark.parametrize(
    ("clean", "damage"),
    [
        ("denoise", "noise=alls=12:allf=t"),
        ("dehalo", "unsharp=5:5:1.6"),
    ],
)
def test_each_filter_brings_the_damaged_picture_closer_to_the_clean_one(
    tmp_path: Path, clean: str, damage: str
) -> None:
    whole = make(tmp_path / "whole.mkv")
    damaged = make(tmp_path / "in" / "a.mkv", damage)
    before = likeness(made(damaged, tmp_path / "plain"), whole)
    after = likeness(made(damaged, tmp_path / "cleaned", "--clean", clean), whole)
    assert after > before + 0.1


def test_deblock_softens_the_grid_of_the_encoder(tmp_path: Path) -> None:
    source = make(tmp_path / "in" / "a.mkv", "gblur=sigma=4", "-c:v", "mpeg4", "-q:v", "20")
    plain, cleaned = (
        median(values(made(source, tmp_path / name, *args), BLOCKINESS, "lavfi.block"))
        for name, args in (("plain", ()), ("cleaned", ("--clean", "deblock")))
    )
    assert cleaned < 0.75 * plain


def test_grain_is_added_after_the_model_and_keeps_every_picture_and_time(tmp_path: Path) -> None:
    source = tmp_path / "in" / "a.mkv"
    source.parent.mkdir()
    # Times that no fixed rate would give.
    ffmpeg("-f", "lavfi", "-i", "color=gray:size=640x480:rate=25:duration=1", "-f", "lavfi", "-i", "sine=duration=1",
           "-vf", "select='not(eq(mod(n,5),3))'", "-fps_mode", "passthrough", "-c:v", "ffv1", source)  # fmt: skip
    plain = made(source, tmp_path / "plain")
    grainy = made(source, tmp_path / "grainy", "--clean", "grain")
    assert times(grainy) == times(plain) == times(source)
    changes = values(grainy, "signalstats", "lavfi.signalstats.YDIF")
    # New in every picture, and light.
    assert all(1 < change < 6 for change in changes[1:])
    assert max(values(plain, "signalstats", "lavfi.signalstats.YDIF")) < 0.5
    left = [path.name for path in (tmp_path / "grainy").iterdir()]
    assert left == ["a.480p.mkv"]


def test_grain_is_encoded_as_asked(tmp_path: Path) -> None:
    source = make(tmp_path / "in" / "a.mkv")
    file = made(source, tmp_path / "out", "--clean", "grain", "--bits", "10")
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,pix_fmt,color_space,color_range", "-of",
         "default=nw=1", str(file)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert set(done.stdout.split()) == {
        "codec_name=hevc", "pix_fmt=yuv420p10le", "color_space=bt709", "color_range=tv"
    }  # fmt: skip


def test_everything_at_once_after_the_motion_repair(tmp_path: Path) -> None:
    source = make(tmp_path / "in" / "a.mkv")
    file = made(source, tmp_path / "out", "--motion", "bob", "--parity", "tff",
                "--clean", "grain,dehalo,denoise,deblock")  # fmt: skip
    assert len(times(file)) == 2 * len(times(source))


def test_a_model_that_fails_ends_the_encoder_too(tmp_path: Path) -> None:
    source = make(tmp_path / "in" / "a.mkv")
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "python3").write_text("#!/bin/sh\necho no model >&2\nexit 1\n")
    (tools / "python3").chmod(0o755)
    began = time.monotonic()
    result = upscale(
        source, tmp_path / "out", "--clean", "grain", PATH=f"{tools}:{os.environ['PATH']}"
    )
    assert result.returncode != 0
    assert time.monotonic() - began < 30
    assert list((tmp_path / "out").iterdir()) == []
    running = subprocess.run(
        ["ps", "-eo", "args"], capture_output=True, text=True, check=True
    ).stdout
    assert str(tmp_path / "out") not in running


def test_what_was_cleaned_is_told_with_the_file(tmp_path: Path) -> None:
    source = make(tmp_path / "in" / "a.mkv")
    out = tmp_path / "out"
    made(source, out)
    assert "other settings" not in upscale(source, out).stdout
    # The order in which they are named says nothing: they always run in the same one.
    assert "other settings" in upscale(source, out, "--clean", "denoise,deblock").stdout
    (out / "a.480p.mkv").unlink()
    made(source, out, "--clean", "denoise,deblock")
    assert "other settings" not in upscale(source, out, "--clean", "deblock,denoise").stdout


@pytest.mark.parametrize("wrong", ["blur", "deblock,blur", "deblock;id", ""])
def test_an_unknown_filter_is_refused(tmp_path: Path, wrong: str) -> None:
    result = upscale(tmp_path / "none.mkv", tmp_path / "out", "--clean", wrong)
    assert result.returncode != 0
    assert "--clean must be" in result.stderr
