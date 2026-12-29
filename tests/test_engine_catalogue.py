"""models/engines.tsv is the one list of the models that the app offers; whoever runs them must know each."""

from __future__ import annotations

import csv
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def table(name: str) -> list[dict[str, str]]:
    lines = (ROOT / "models" / name).read_text().removeprefix("# ").splitlines()
    return list(csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))


ENGINES = table("engines.tsv")
WEIGHTS = {row["name"]: row for row in table("manifest.tsv")}


def media(row: dict[str, str]) -> set[str]:
    return set(row["media"].split(","))


def upscale(tmp_path: Path, engine: str) -> str:
    done = subprocess.run(
        [ROOT / "openupscale.sh", "upscale", tmp_path / "none.mkv", "--model", engine],
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    return done.stderr


@pytest.mark.parametrize("engine", [row["id"] for row in ENGINES if "video" in media(row)])
def test_the_command_line_takes_every_model_for_videos(tmp_path, engine):
    assert "no such file" in upscale(tmp_path, engine), "refused before it looked for the video"


@pytest.mark.parametrize("engine", [row["id"] for row in ENGINES if media(row) == {"photo"}])
def test_the_command_line_takes_no_photo_model_for_a_video(tmp_path, engine):
    assert "unknown model" in upscale(tmp_path, engine)


def test_the_runner_loads_the_files_of_the_catalogue():
    runner = "".join(path.read_text() for path in (ROOT / "runner").glob("*.py"))
    names = {name for row in ENGINES for name in row["weights"].split(",") if name}
    files = [WEIGHTS[name]["file"] for name in names]
    assert len(files) >= 4
    assert [file for file in files if f'"{file}"' not in runner] == []


def test_every_file_to_download_says_its_size():
    assert [name for name, row in WEIGHTS.items() if not int(row["bytes"]) > 0] == []


def test_every_row_says_what_it_is_for_and_how_a_photo_is_cut():
    for row in ENGINES:
        assert media(row) <= {"video", "photo"}, row["id"]
        assert row["step"] in ("upscale", "clean"), row["id"]
        assert (row["step"] == "clean") == (row["scale"] == "1" and row["id"] != "lanczos")
        tile, margin = int(row["tile"]), int(row["margin"])
        if "photo" in media(row):
            # runner/tiles.py: half the margin is seen only, and two neighbours share a whole one.
            assert margin >= 16, row["id"]
            assert margin % 2 == 0, row["id"]
            assert tile >= 3 * margin, row["id"]


def test_a_model_that_asks_for_a_credit_has_one():
    asking = [
        row
        for row in ENGINES
        if any(WEIGHTS[n]["licence"].startswith("CC-BY") for n in row["weights"].split(",") if n)
    ]
    assert len(asking) >= 5
    for row in asking:
        assert row["credit"].endswith(f", {WEIGHTS[row['weights']]['licence']}"), row["id"]
        assert " by " in row["credit"], row["id"]
        assert row["licence_page"].startswith("https://creativecommons.org/licenses/"), row["id"]


def test_an_installation_gets_the_photo_models_and_none_that_is_on_trial():
    script = 'ROOT=$1; source "$ROOT/scripts/checks.sh"; weight_groups /dev/null 1; echo "${weight_groups[*]}"'
    done = subprocess.run(
        ["bash", "-c", script, "-", ROOT], capture_output=True, text=True, check=True, timeout=30
    )
    assert done.stdout.split() == ["core", "photo", "grading"]
    photo = {name for name, row in WEIGHTS.items() if row["group"] == "photo"}
    assert photo == {"webphoto", "bhi-dat2", "anime6b", "text2hd", "dejpg", "scunet"}
