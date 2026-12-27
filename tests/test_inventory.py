"""The library inventory on generated files. Needs ffmpeg."""

import csv
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inventory.py"


def clip(path: Path, size: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:duration=0.2",
         "-c:v", "mpeg4", str(path)],
        check=True,
    )  # fmt: skip


def run(*args: object) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT), *map(str, args)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_classifies_files_and_reports_unreadable_ones(tmp_path: Path) -> None:
    library = tmp_path / "tv"
    clip(library / "Low Show" / "e1.avi", "352x240")
    clip(library / "SD Show" / "e1.avi", "720x480")
    clip(library / "Wide Film" / "f.mkv", "1920x800")
    (library / "SD Show" / "broken.mkv").write_bytes(b"not a video")
    (library / "SD Show" / "._e1.avi").write_bytes(b"mac metadata")
    listing, report = tmp_path / "files.csv", tmp_path / "summary.md"

    result = run(f"tv={library}", "--csv", listing, "--summary", report)

    assert result.returncode == 0, result.stderr
    with listing.open(newline="") as handle:
        found = {row["path"]: row["class"] for row in csv.DictReader(handle)}
    assert found == {
        "Low Show/e1.avi": "low (under 400 lines)",
        "SD Show/e1.avi": "SD",
        "Wide Film/f.mkv": "1080p",
        "SD Show/broken.mkv": "unreadable",
    }
    assert "4 video files" in report.read_text()


def test_refuses_to_write_into_a_library(tmp_path: Path) -> None:
    clip(tmp_path / "tv" / "a.avi", "320x240")
    result = run(f"tv={tmp_path / 'tv'}", "--csv", tmp_path / "tv" / "files.csv")
    assert result.returncode != 0
    assert "must not be inside" in result.stderr


def test_files_that_the_card_would_decode_wrongly_are_marked(tmp_path: Path) -> None:
    library = tmp_path / "tv"
    clip(library / "plain.avi", "352x240")
    shutil.copy(Path(__file__).parent / "fixtures" / "global_motion.avi", library)
    listing = tmp_path / "files.csv"
    result = run(f"tv={library}", "--csv", listing, "--summary", tmp_path / "summary.md")
    assert result.returncode == 0, result.stderr
    with listing.open(newline="") as handle:
        found = {row["path"]: row["global_motion"] for row in csv.DictReader(handle)}
    assert found == {"plain.avi": "none seen", "global_motion.avi": "yes"}


def test_upright_and_turned_phone_video_is_classed_by_its_lines(tmp_path: Path) -> None:
    library = tmp_path / "home"
    clip(library / "upright" / "a.mp4", "720x1280")
    clip(library / "flat.mp4", "1920x1080")
    (library / "turned").mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-display_rotation", "90", "-i", library / "flat.mp4", "-c", "copy",
         library / "turned" / "b.mp4"],
        check=True,
    )  # fmt: skip
    listing = tmp_path / "files.csv"
    result = run(f"home={library}", "--csv", listing, "--summary", tmp_path / "summary.md")
    assert result.returncode == 0, result.stderr
    with listing.open(newline="") as handle:
        rows = {row["path"]: row for row in csv.DictReader(handle)}
    assert {path: (row["class"], row["rotation"]) for path, row in rows.items()} == {
        "upright/a.mp4": ("720p", "0"),
        "flat.mp4": ("1080p", "0"),
        "turned/b.mp4": ("1080p", "90"),
    }
    assert rows["flat.mp4"]["nominal_fps"] == "25.0"
