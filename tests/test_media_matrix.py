"""The checks of scripts/media_matrix.py must find what is wrong with a file. No model runs."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from media_matrix import Case, faults, similarity

GOOD = "scale=1440:1080:out_color_matrix=bt709,setsar=1"


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)], check=True)


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("source") / "a.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=640x480:rate=25:duration=1", "-f", "lavfi", "-i", "sine=duration=1",
           "-pix_fmt", "yuv420p", "-c:v", "mpeg4", "-metadata:s:a", "language=eng", file)  # fmt: skip
    return file


def result(source: Path, folder: Path, chain: str = GOOD, *options: str) -> Path:
    made = folder / "a.mkv"
    ffmpeg("-i", source, "-vf", chain, "-pix_fmt", "yuv420p", "-c:v", "libx265", "-preset", "ultrafast",
           "-x265-params", "log-level=error", "-colorspace", "bt709", "-color_range", "tv", "-c:a", "copy",
           *options, made)  # fmt: skip
    return made


def test_a_good_file_has_no_faults(source: Path, tmp_path: Path) -> None:
    wrong, about = faults(Case("a", source), result(source, tmp_path), "progressive")
    assert wrong == []
    assert (about["pictures"], about["width"]) == (25, 1440)


@pytest.mark.parametrize(
    ("chain", "options", "said"),
    [
        (f"select='not(eq(n,9))',{GOOD}", ("-fps_mode", "passthrough"), "pictures: 24, not 25"),
        (GOOD.replace("1440", "1920"), (), "size: (1920, 1080), not (1440, 1080)"),
        (GOOD, ("-colorspace", "smpte170m"), "colours: ('smpte170m', 'tv')"),
        (GOOD, ("-an",), "tracks: [], not [('audio', 'eng')]"),
        (GOOD, ("-metadata:s:a", "language=spa"), "tracks: [('audio', 'spa')]"),
        (GOOD, ("-pix_fmt", "yuv420p10le"), "pixels: yuv420p10le, not yuv420p"),
    ],
)
def test_a_broken_file_is_found(
    source: Path, tmp_path: Path, chain: str, options: tuple[str, ...], said: str
) -> None:
    wrong, _ = faults(Case("a", source), result(source, tmp_path, chain, *options), "progressive")
    assert any(fault.startswith(said) for fault in wrong), wrong


def test_one_black_picture_shows_in_the_worst_similarity(source: Path, tmp_path: Path) -> None:
    plain = result(source, tmp_path)
    folder = tmp_path / "black"
    folder.mkdir()
    black = result(source, folder, f"{GOOD},drawbox=c=black:t=fill:enable='eq(n,9)'")
    mean, worst = similarity(black, plain)
    assert mean > 0.9
    assert worst < 0.5
