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


@pytest.mark.parametrize("engine", [row["id"] for row in ENGINES])
def test_the_command_line_takes_every_model_of_the_catalogue(tmp_path, engine):
    done = subprocess.run(
        [ROOT / "openupscale.sh", "upscale", tmp_path / "none.mkv", "--model", engine],
        capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    assert "no such file" in done.stderr, "refused before it looked for the video"


def test_the_runner_loads_the_files_of_the_catalogue():
    runner = "".join(path.read_text() for path in (ROOT / "runner").glob("*.py"))
    names = {name for row in ENGINES for name in row["weights"].split(",") if name}
    files = [WEIGHTS[name]["file"] for name in names]
    assert len(files) >= 4
    assert [file for file in files if f'"{file}"' not in runner] == []


def test_every_file_to_download_says_its_size():
    assert [name for name, row in WEIGHTS.items() if not int(row["bytes"]) > 0] == []
