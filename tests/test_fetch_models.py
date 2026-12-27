"""The weight download: only a file with the right checksum gets its name, and the environment names the store."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GOOD = b"the right weights"


@pytest.fixture
def repo(tmp_path) -> Path:
    """A copy of the script, so that no test can reach the real model store."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "models").mkdir()
    for name in ("fetch_models.sh", "checks.sh", "env_file.sh"):
        shutil.copy(ROOT / "scripts" / name, tmp_path / "scripts" / name)
    (tmp_path / "source.pth").write_bytes(GOOD)
    listed(tmp_path, GOOD)
    return tmp_path


def listed(repo: Path, content: bytes) -> None:
    row = ("span", "core", "span.pth", hashlib.sha256(content).hexdigest())
    line = "\t".join((*row, f"file://{repo}/source.pth", "MIT"))
    (repo / "models/manifest.tsv").write_text(f"# name\n{line}\n")


def fetch(repo: Path, **env: str) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if k not in ("MODEL_STORE_DIR", "MODEL_MANIFEST")}
    return subprocess.run(
        [str(repo / "scripts/fetch_models.sh")],
        env={**clean, **env}, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def test_a_download_with_a_wrong_checksum_is_not_installed(repo):
    listed(repo, b"something else")
    done = fetch(repo)
    assert done.returncode == 1
    assert "checksum does not match" in done.stderr
    assert list((repo / "weights").iterdir()) == []
    listed(repo, GOOD)
    assert fetch(repo).returncode == 0
    assert (repo / "weights/span.pth").read_bytes() == GOOD


def test_a_damaged_file_is_replaced_and_a_good_one_is_not_fetched_again(repo):
    (repo / "weights").mkdir()
    (repo / "weights/span.pth").write_bytes(b"damaged")
    assert fetch(repo).returncode == 0
    assert (repo / "weights/span.pth").read_bytes() == GOOD
    (repo / "source.pth").unlink()
    assert fetch(repo).returncode == 0


def test_a_damaged_file_stays_when_the_new_one_is_wrong_too(repo):
    (repo / "weights").mkdir()
    (repo / "weights/span.pth").write_bytes(b"of another project")
    listed(repo, b"something else")
    assert fetch(repo).returncode == 1
    assert (repo / "weights/span.pth").read_bytes() == b"of another project"


def test_the_environment_goes_before_the_settings_file(repo):
    (repo / ".env").write_text("MODEL_STORE_DIR=./configured  # weights\n")
    assert fetch(repo, MODEL_STORE_DIR=str(repo / "given")).returncode == 0
    assert (repo / "given/span.pth").is_file()
    assert not (repo / "configured").exists()
    assert fetch(repo).returncode == 0
    assert (repo / "configured/span.pth").is_file()


def test_the_command_line_uses_the_same_order(repo):
    (repo / ".env").write_text("MODEL_STORE_DIR=/configured\n")
    script = f'ROOT={repo}; source "$ROOT/scripts/checks.sh"; echo "$model_store"'
    for env, expected in (({"MODEL_STORE_DIR": "/given"}, "/given"), ({}, "/configured")):
        done = subprocess.run(
            ["bash", "-c", script],
            env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True, check=True,
        )  # fmt: skip
        assert done.stdout.strip() == expected
