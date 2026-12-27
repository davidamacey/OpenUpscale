"""Setup, doctor and help with stand-ins for Docker, nvidia-smi, curl and ffmpeg. No GPU, network or Docker."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = b"weights"

# Stands in for docker: logs every call; images exist once pulled or built.
DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE/docker.log"
case "$1 $2" in
    "info --format") [[ $3 == *Runtimes* ]] && echo "${FAKE_RUNTIMES-{\\"nvidia\\":1}}" || echo "$FAKE" ;;
    "image inspect") grep -qxF "$3" "$FAKE/images" 2> /dev/null ;;
    "pull "*) echo "$2" >> "$FAKE/images" ;;
    "build --build-context") echo openupscale-runner:local >> "$FAKE/images" ;;
    "compose build") printf 'openupscale-%s:local\\n' api worker frontend >> "$FAKE/images" ;;
    "compose ps") printf '%s\\n' ${FAKE_SERVICES-} ;;
esac
"""
NVIDIA_SMI = '#!/bin/sh\necho "0, Test GPU, ${FAKE_FREE:-20000}, 24000"\n'
# The download of the weights: writes what the test manifest expects.
CURL = """#!/usr/bin/env bash
while (($#)); do
    [[ $1 == -o ]] && { [[ $2 == /dev/null ]] && exit "${FAKE_HEALTH:-0}"; printf weights > "$2"; }
    shift
done
"""
FFMPEG = """#!/bin/sh
case "$*" in
    *-encoders*) echo "V..... hevc_nvenc"; echo "V..... libx265" ;;
    *hevc_nvenc*) exit "${FAKE_NVENC:-0}" ;;
esac
"""


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.repo = tmp / "repo"
        self.fake = tmp / "fake"
        self.home = tmp / "home"
        for folder in (self.fake / "bin", self.home, self.repo / "models", self.repo / "runner"):
            folder.mkdir(parents=True)
        for name in ("openupscale.sh", "setup-openupscale.sh", ".env.example", "runner/Dockerfile"):
            shutil.copy(ROOT / name, self.repo / name)
        shutil.copytree(ROOT / "scripts", self.repo / "scripts")
        digest = hashlib.sha256(WEIGHTS).hexdigest()
        (self.repo / "models/manifest.tsv").write_text(
            f"span\tcore\tspan.pth\t{digest}\thttps://example.invalid/span.pth\tx\n"
        )
        stubs = {"docker": DOCKER, "nvidia-smi": NVIDIA_SMI, "curl": CURL, "ffmpeg": FFMPEG}
        for name, text in stubs.items():
            (self.fake / "bin" / name).write_text(text)
            (self.fake / "bin" / name).chmod(0o755)
        self.env = {
            "PATH": f"{self.fake}/bin:{os.environ['PATH']}",
            "HOME": str(self.home),
            "FAKE": str(self.fake),
            "OPENUPSCALE_MEDIA_ROOTS": str(self.home),
        }

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.repo / script), *args], env={**self.env, **env}, capture_output=True,
            text=True, check=False, stdin=subprocess.DEVNULL,
        )  # fmt: skip

    def setup(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run("setup-openupscale.sh", *args, **env)

    def doctor(self, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run("openupscale.sh", "doctor", **env)

    def docker_log(self) -> str:
        log = self.fake / "docker.log"
        return log.read_text() if log.exists() else ""

    def setting(self, name: str) -> str:
        lines = (self.repo / ".env").read_text().splitlines()
        return next(line.split("=", 1)[1] for line in lines if line.startswith(f"{name}="))


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def test_a_script_must_say_yes_before_a_download(machine: Machine) -> None:
    result = machine.setup("--cli")
    assert result.returncode != 0
    assert "1.9 GB" in result.stdout
    assert "4.8 GB" in result.stdout
    assert "--yes" in result.stderr
    assert "pull" not in machine.docker_log()


def test_dry_run_changes_nothing(machine: Machine) -> None:
    result = machine.setup("--web", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "web app images" in result.stdout
    assert "pull" not in machine.docker_log()
    assert not (machine.repo / ".env").exists()


def test_command_line_install_and_rerun(machine: Machine) -> None:
    result = machine.setup("--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (machine.repo / "weights/span.pth").read_bytes() == WEIGHTS
    assert "compose build" not in machine.docker_log()
    assert not (machine.repo / ".env").exists()
    again = machine.run("openupscale.sh", "setup")
    assert again.returncode == 0, again.stderr
    assert "Nothing to download" in again.stdout
    assert machine.docker_log().count("pull ") == 1


def test_no_runner_fetches_only_the_video2x_engine(machine: Machine) -> None:
    result = machine.setup("--yes", "--no-runner")
    assert result.returncode == 0, result.stderr
    assert "build" not in machine.docker_log()
    assert not (machine.repo / "weights").exists()


def test_web_install_needs_no_editing_and_keeps_settings(machine: Machine) -> None:
    shows = machine.home / "tv_shows"
    films = machine.home / "My Films"
    shows.mkdir()
    films.mkdir()
    result = machine.setup("--web", "--yes", "--movies", str(films), "--port", "6000")
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.setting("MEDIA_TV") == str(shows)
    assert machine.setting("MEDIA_MOVIES") == str(films)
    assert Path(machine.setting("MEDIA_HOME")).is_dir()
    assert machine.setting("APP_PORT") == "6000"
    password = machine.setting("POSTGRES_PASSWORD")
    assert password != "change-me"
    assert password not in result.stdout + result.stderr
    assert (machine.repo / ".env").stat().st_mode & 0o077 == 0

    again = machine.setup("--yes")
    assert again.returncode == 0, again.stderr
    assert machine.setting("POSTGRES_PASSWORD") == password
    assert machine.setting("MEDIA_MOVIES") == str(films)
    assert machine.docker_log().count("compose build") == 2


def test_setup_refuses_output_inside_a_media_folder(machine: Machine) -> None:
    result = machine.setup("--web", "--yes", "--tv", str(machine.repo))
    assert result.returncode != 0
    assert "must not be inside MEDIA_TV" in result.stderr


def test_setup_stops_on_a_missing_requirement_with_a_fix(machine: Machine) -> None:
    result = machine.setup("--yes", FAKE_RUNTIMES="{}")
    assert result.returncode != 0
    assert "nvidia-ctk" in result.stdout
    assert "pull" not in machine.docker_log()


def test_doctor_on_a_fresh_clone_says_how_to_fix(machine: Machine) -> None:
    result = machine.doctor()
    assert result.returncode == 1
    assert "video2x engine image is missing" in result.stdout
    assert "fix: ./setup-openupscale.sh" in result.stdout
    assert "web app is not set up" in result.stdout


def test_doctor_passes_after_setup(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    result = machine.doctor()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "GPU 0: Test GPU, 20000 of 24000 MiB free" in result.stdout


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_NVENC": "1"}, "OPENUPSCALE_ENCODER=x265"),
        ({"FAKE_FREE": "100"}, "only 100 MiB free"),
        ({"OPENUPSCALE_GPU": "7"}, "there is no GPU 7"),
    ],
)
def test_doctor_reports_gpu_problems(machine: Machine, env: dict[str, str], message: str) -> None:
    assert message in machine.doctor(**env).stdout


def test_doctor_checks_the_web_app_without_printing_secrets(machine: Machine) -> None:
    assert machine.setup("--web", "--yes").returncode == 0
    with (machine.repo / ".env").open("a") as env_file:
        env_file.write("PLEX_TOKEN=do-not-print\n")
    services = "postgres redis api worker downloader frontend"
    good = machine.doctor(FAKE_SERVICES=services)
    assert good.returncode == 0, good.stdout
    assert "web app answers at http://127.0.0.1:5480" in good.stdout
    broken = machine.doctor(FAKE_SERVICES="postgres redis api", FAKE_HEALTH="22")
    assert broken.returncode == 1
    assert "services are not running: worker downloader frontend" in broken.stdout
    assert "does not answer" in broken.stdout
    for result in (good, broken):
        assert "do-not-print" not in result.stdout + result.stderr
        assert machine.setting("POSTGRES_PASSWORD") not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "command", ["setup", "doctor", "info", "preview", "upscale", "compare", "start", "logs"]
)
def test_every_command_has_help(machine: Machine, command: str) -> None:
    for args in (("help", command), (command, "--help")):
        result = machine.run("openupscale.sh", *args)
        assert result.returncode == 0, result.stderr
        assert command in result.stdout
    assert machine.docker_log() == ""


def test_plain_errors(machine: Machine) -> None:
    broken = machine.home / "broken.avi"
    broken.write_text("not a video")
    cases = {
        ("start",): "--web",
        ("upscale",): "help upscale",
        ("upscale", "x", "--nope"): "unknown option: --nope",
        ("upscale", "x", "--gpu", "a"): "--gpu must be",
    }
    for args, message in cases.items():
        result = machine.run("openupscale.sh", *args)
        assert result.returncode != 0
        assert message in result.stderr


def test_a_damaged_video_is_named(tmp_path: Path) -> None:
    broken = tmp_path / "broken.avi"
    broken.write_text("not a video")
    result = subprocess.run(
        [str(ROOT / "openupscale.sh"), "info", str(broken)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "cannot read a video stream" in result.stderr
