"""The one command for those without a clone, `curl ... setup-openupscale.sh | bash`, with stand-ins for Docker,
nvidia-smi and ffmpeg. No network or GPU."""

import subprocess
import tarfile
from pathlib import Path

import pytest
from test_setup import ROOT, Machine

VERSION = (ROOT / "VERSION").read_text().strip()
# Passes a file:// download to the real curl, and stands in for the download of the weights.
CURL = """#!/usr/bin/env bash
[[ "$*" != *file://* ]] || exec /usr/bin/curl "$@"
while (($#)); do
    [[ $1 == -o ]] && { [[ $2 == /dev/null ]] || printf weights > "$2"; }
    shift
done
"""


def release(tmp_path: Path, repo: Path, without: str | None = None) -> Path:
    """What GitHub serves: the VERSION file of main, and the archive of the tag with every tracked file in one folder."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    served = tmp_path / "served"
    served.mkdir()
    (served / "VERSION").write_text(f"{VERSION}\n")
    archive = served / f"v{VERSION}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name in filter(None, listed.split("\0")):
            if without and name.startswith(without):
                continue
            # The test's manifest of weights, so that nothing large is fetched.
            source = repo / name if name == "models/manifest.tsv" else ROOT / name
            if source.is_file():
                tar.add(source, f"OpenUpscale-{VERSION}/{name}")
    return served


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    made = Machine(tmp_path)
    (made.fake / "bin/curl").write_text(CURL)
    served = release(tmp_path, made.repo).as_uri()
    made.env |= {"OPENUPSCALE_RAW_URL": served, "OPENUPSCALE_ARCHIVE_URL": served}
    return made


def install(
    machine: Machine, into: Path, *args: str, **env: str
) -> subprocess.CompletedProcess[str]:
    """As `curl ... | bash` runs it: the script comes through stdin."""
    return subprocess.run(
        ["bash", "-s", "--", "--dir", str(into), *args], input=(ROOT / "setup-openupscale.sh").read_text(),
        env={**machine.env, **env}, cwd=into.parent, capture_output=True, text=True, check=False,
        start_new_session=True,
    )  # fmt: skip


def test_it_installs_the_published_images_and_starts(machine: Machine, tmp_path: Path) -> None:
    into = tmp_path / "new home"
    result = install(machine, into, "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    log = machine.docker_log()
    pulled = [line.split()[1] for line in log.splitlines() if line.startswith("pull ")]
    assert pulled == [
        f"davidamacey/openupscale-{name}:{VERSION}" for name in ("api", "worker", "frontend")
    ]
    assert "build" not in log
    assert "compose up -d" in log
    assert "http://127.0.0.1:5480" in result.stdout
    for name in (
        "openupscale.sh",
        "docker-compose.yml",
        "docker-compose.prod.yml",
        "scripts/checks.sh",
    ):
        assert (into / name).is_file(), name
    assert (into / "photos/read.py").is_file()
    # Only what runs it: no source of the app, no tests, no checkout.
    for name in (".git", "backend", "frontend", "tests", "scripts/guards"):
        assert not (into / name).exists(), name


def test_a_release_without_the_photo_package_still_installs(
    machine: Machine, tmp_path: Path
) -> None:
    # The script comes from main, and the archive from the newest release, which may be older.
    older = tmp_path / "older"
    older.mkdir()
    served = release(older, machine.repo, without="photos/").as_uri()
    into = tmp_path / "app"
    result = install(machine, into, "--yes", "--no-start",
                     OPENUPSCALE_RAW_URL=served, OPENUPSCALE_ARCHIVE_URL=served)  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    assert (into / "openupscale.sh").is_file()


def test_running_it_again_updates_the_files_and_keeps_the_settings(
    machine: Machine, tmp_path: Path
) -> None:
    into = tmp_path / "app"
    assert install(machine, into, "--yes", "--port", "5999", "--no-start").returncode == 0
    (into / "openupscale.sh").write_text("old")
    again = install(machine, into, "--yes", "--no-start")
    assert again.returncode == 0, again.stdout + again.stderr
    assert "APP_PORT=5999" in (into / ".env").read_text()
    assert (into / "openupscale.sh").read_text() == (ROOT / "openupscale.sh").read_text()
    assert "compose up" not in machine.docker_log()


def test_it_does_not_write_over_a_checkout(machine: Machine, tmp_path: Path) -> None:
    into = tmp_path / "work"
    (into / ".git").mkdir(parents=True)
    result = install(machine, into, "--yes")
    assert result.returncode != 0
    assert "git" in result.stderr
    assert [path.name for path in into.iterdir()] == [".git"]


@pytest.mark.parametrize("missing", ["VERSION", f"v{VERSION}.tar.gz"])
def test_a_download_that_fails_leaves_nothing(
    machine: Machine, tmp_path: Path, missing: str
) -> None:
    (tmp_path / "served" / missing).unlink()
    into = tmp_path / "app"
    result = install(machine, into, "--yes")
    assert result.returncode != 0
    assert "could not download" in result.stderr
    assert not into.exists()


def test_without_a_terminal_it_says_which_flag_to_add(machine: Machine, tmp_path: Path) -> None:
    result = install(machine, tmp_path / "app")
    assert result.returncode != 0
    assert "--yes" in result.stderr
    assert not (tmp_path / "app").exists()
    assert machine.docker_log() == ""


def test_a_dry_run_leaves_nothing(machine: Machine, tmp_path: Path) -> None:
    result = install(machine, tmp_path / "app", "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Dry run: nothing changed." in result.stdout
    assert not (tmp_path / "app").exists()


def test_the_readme_leads_with_the_one_command() -> None:
    command = (
        "curl -fsSL https://raw.githubusercontent.com/davidamacey/OpenUpscale/main/setup-openupscale.sh"
        " | bash"
    )
    readme = (ROOT / "README.md").read_text()
    assert command in readme
    assert readme.index(command) < readme.index("git clone")


def test_an_earlier_version_can_be_asked_for(machine: Machine, tmp_path: Path) -> None:
    (tmp_path / "served/VERSION").write_text("9.9.9\n")
    into = tmp_path / "app"
    result = install(machine, into, "--yes", "--no-start", "--version", VERSION)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (into / "VERSION").read_text().strip() == VERSION
