"""Setup, doctor and help with stand-ins for Docker, nvidia-smi, curl and ffmpeg. No GPU, network or Docker."""

import hashlib
import os
import pty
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
    "volume inspect") grep -qxF "$3" "$FAKE/volumes" 2> /dev/null ;;
    "build --build-context")
        while [[ $1 != -t ]]; do shift; done
        echo "$2" >> "$FAKE/images" ;;
    "build --load")
        [[ -z ${FAKE_BUILD_FAIL-} ]] || exit 1
        while [[ $1 != --tag ]]; do shift; done
        echo "$2" >> "$FAKE/images" ;;
    "pull "*)
        [[ -z ${FAKE_PULL_FAIL-} ]] || exit 1
        echo "$2" >> "$FAKE/images" ;;
    "compose ps")
        if [[ ${!#} == migrate ]]; then echo "${FAKE_MIGRATE_EXIT-0}"; else printf '%s\\n' ${FAKE_SERVICES-}; fi ;;
    "run --rm") exit "${FAKE_NO_PHOTOS-0}" ;;
    "compose exec") [[ -z ${FAKE_DUMP_FAIL-} ]] && echo dump ;;
esac
"""
NVIDIA_SMI = """#!/bin/sh
echo "0, Test GPU, ${FAKE_FREE:-20000}, 24000"
[ -z "$FAKE_SECOND" ] || echo "1, Other GPU, $FAKE_SECOND, 24000"
"""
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
    *av1_nvenc*) exit "${FAKE_AV1:-1}" ;;
esac
"""


class Machine:
    def __init__(self, tmp: Path) -> None:
        self.repo = tmp / "my repo"
        self.fake = tmp / "fake"
        self.home = tmp / "home"
        for folder in (self.fake / "bin", self.home, self.repo / "models", self.repo / "runner"):
            folder.mkdir(parents=True)
        for name in ("openupscale.sh", "setup-openupscale.sh", ".env.example", "VERSION",
                     "runner/Dockerfile"):  # fmt: skip
            shutil.copy(ROOT / name, self.repo / name)
        shutil.copytree(ROOT / "scripts", self.repo / "scripts")
        for name in ("backend/Dockerfile", "backend/worker.Dockerfile", "frontend/Dockerfile"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, self.repo / name)
        digest = hashlib.sha256(WEIGHTS).hexdigest()
        (self.repo / "models/manifest.tsv").write_text(
            f"span\tcore\tspan.pth\t{digest}\thttps://example.invalid/span.pth\tx\t150000000\n"
            f"arniqa\tgrading\tarniqa.pth\t{digest}\thttps://example.invalid/arniqa.pth\tx\t268000000\n"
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

    def run(
        self, script: str, *args: str, typed: str = "", **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.repo / script), *args], env={**self.env, **env}, capture_output=True,
            text=True, check=False, input=typed,
        )  # fmt: skip

    def setup(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run("setup-openupscale.sh", *args, **env)

    def doctor(self, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run("openupscale.sh", "doctor", **env)

    def docker_log(self) -> str:
        log = self.fake / "docker.log"
        return log.read_text() if log.exists() else ""

    def secret(self, name: str) -> str:
        return (self.repo / "secrets" / name).read_text().strip()

    def setting(self, name: str) -> str:
        lines = (self.repo / ".env").read_text().splitlines()
        return next(line.split("=", 1)[1] for line in lines if line.startswith(f"{name}="))


def builds(machine: Machine) -> tuple[int, int]:
    """How often the runner image and the web app images were built."""
    log = machine.docker_log().splitlines()
    runner = sum(line.startswith("build ") and "-t openupscale-runner:" in line for line in log)
    web = [sum(f"--tag openupscale-{name}:local" in line for line in log)
           for name in ("api", "worker", "frontend")]  # fmt: skip
    assert len(set(web)) == 1
    return runner, web[0]


def install_web(machine: Machine, *args: str) -> None:
    result = machine.setup("--build", "--web", "--yes", *args)
    assert result.returncode == 0, result.stdout + result.stderr


def edit_env(machine: Machine, name: str, line: str) -> None:
    env_file = machine.repo / ".env"
    lines = env_file.read_text().splitlines()
    env_file.write_text("".join(f"{line if x.startswith(name + '=') else x}\n" for x in lines))


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def test_a_script_must_say_yes_before_a_download(machine: Machine) -> None:
    result = machine.setup("--build", "--cli")
    assert result.returncode != 0
    assert "model runner image:" in result.stdout
    assert "150 MB" in result.stdout
    assert "--yes" in result.stderr
    assert "build" not in machine.docker_log()


def test_dry_run_changes_nothing(machine: Machine) -> None:
    result = machine.setup("--build", "--web", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "web app images" in result.stdout
    assert "build" not in machine.docker_log()
    assert not (machine.repo / ".env").exists()


def test_command_line_install_and_rerun(machine: Machine) -> None:
    result = machine.setup("--build", "--cli", "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (machine.repo / "weights/span.pth").read_bytes() == WEIGHTS
    assert builds(machine) == (1, 0)
    assert machine.setting("COMPOSE_FILE") == "docker-compose.yml"
    again = machine.run("openupscale.sh", "setup")
    assert again.returncode == 0, again.stderr
    assert "Nothing to download" in again.stdout
    assert machine.docker_log().count("build --build-context") == 1


def test_web_install_needs_no_editing_and_keeps_settings(machine: Machine) -> None:
    shows = machine.home / "tv_shows"
    films = machine.home / "My Films"
    shows.mkdir()
    films.mkdir()
    result = machine.setup("--build", "--web", "--yes", "--movies", str(films), "--port", "6000")
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.setting("MEDIA_TV") == str(shows)
    assert machine.setting("MEDIA_MOVIES") == str(films)
    assert machine.setting("MEDIA_HOME") == ""
    assert machine.setting("APP_PORT") == "6000"
    password = machine.secret("db_password")
    assert len(password) == 64
    assert password not in result.stdout + result.stderr
    assert password not in (machine.repo / ".env").read_text()
    for private in (".env", "secrets", "secrets/db_password"):
        assert (machine.repo / private).stat().st_mode & 0o077 == 0

    again = machine.setup("--yes")
    assert again.returncode == 0, again.stderr
    assert machine.secret("db_password") == password
    assert machine.setting("MEDIA_MOVIES") == str(films)
    assert builds(machine) == (1, 1)


def test_setup_refuses_output_inside_a_media_folder(machine: Machine) -> None:
    result = machine.setup("--build", "--web", "--yes", "--tv", str(machine.repo))
    assert result.returncode != 0
    assert "must not be inside MEDIA_TV" in result.stderr


def test_setup_and_start_refuse_engines_inside_a_media_folder(machine: Machine) -> None:
    shows = machine.home / "tv"
    shows.mkdir()
    install_web(machine)
    edit_env(machine, "ENGINE_CACHE_DIR", f"ENGINE_CACHE_DIR={shows}/engines")
    for result in (machine.setup("--yes"), machine.run("openupscale.sh", "start")):
        assert result.returncode != 0
        assert "ENGINE_CACHE_DIR must not be inside" in result.stderr
    assert not (shows / "engines").exists()


def test_setup_stops_on_a_missing_requirement_with_a_fix(machine: Machine) -> None:
    result = machine.setup("--build", "--cli", "--yes", FAKE_RUNTIMES="{}")
    assert result.returncode != 0
    assert "nvidia-ctk" in result.stdout
    assert "build" not in machine.docker_log()


def test_doctor_on_a_fresh_clone_says_how_to_fix(machine: Machine) -> None:
    result = machine.doctor()
    assert result.returncode == 1
    assert "model runner image is missing" in result.stdout
    assert "fix: ./setup-openupscale.sh" in result.stdout
    assert "web app is not set up" in result.stdout


def test_the_runner_image_is_built_and_missed_when_it_is_gone(machine: Machine) -> None:
    assert machine.setup("--build", "--cli", "--yes").returncode == 0
    images = machine.fake / "images"
    assert images.read_text().split() == ["openupscale-runner:local"]
    images.write_text("")
    result = machine.doctor()
    assert "model runner image is missing" in result.stdout
    assert machine.setup("--yes").returncode == 0
    assert "openupscale-runner:local" in images.read_text()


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


@pytest.mark.parametrize(
    ("fails", "said"), [("0", "the card encodes AV1"), ("1", "av1 writes HEVC")]
)
def test_doctor_says_whether_the_card_encodes_av1(machine: Machine, fails: str, said: str) -> None:
    assert said in machine.doctor(FAKE_AV1=fails).stdout


def test_doctor_checks_the_web_app_without_printing_secrets(machine: Machine) -> None:
    assert machine.setup("--build", "--web", "--yes").returncode == 0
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
        assert machine.secret("db_password") not in result.stdout + result.stderr
    assert "still in .env" in good.stdout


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


@pytest.mark.parametrize(
    ("args", "env"),
    [(("--tv", "{repo}", "--port", "6001"), {}), (("--port", "6001"), {"FAKE_BUILD_FAIL": "1"})],
)  # fmt: skip
def test_a_failed_run_leaves_settings_unchanged(
    machine: Machine, args: tuple[str, ...], env: dict[str, str]
) -> None:
    install_web(machine)
    before = (machine.repo / ".env").read_bytes()
    (machine.fake / "images").write_text("")  # so that there is something to build
    result = machine.setup("--yes", *(a.format(repo=machine.repo) for a in args), **env)
    assert result.returncode != 0
    assert (machine.repo / ".env").read_bytes() == before
    assert not list(machine.repo.glob(".env.new*"))


def test_a_refused_first_install_writes_no_settings(machine: Machine) -> None:
    assert machine.setup("--web", "--yes", "--tv", str(machine.repo)).returncode != 0
    assert not (machine.repo / ".env").exists()
    assert not (machine.repo / "output").exists()


def test_media_option_keeps_folders_it_does_not_find(machine: Machine) -> None:
    films = machine.home / "films"
    films.mkdir()
    install_web(machine, "--movies", str(films))
    other = machine.home / "other"
    (other / "tv").mkdir(parents=True)
    result = machine.setup("--yes", "--media", str(other))
    assert result.returncode == 0, result.stderr
    assert machine.setting("MEDIA_TV") == str(other / "tv")
    assert machine.setting("MEDIA_MOVIES") == str(films)


def test_an_update_adds_no_media_folder_that_nobody_asked_for(machine: Machine) -> None:
    films = machine.home / "films"
    films.mkdir()
    install_web(machine, "--movies", str(films))
    assert machine.setting("MEDIA_TV") == ""
    (machine.home / "tv").mkdir()  # there now, or at first left out on purpose
    again = machine.setup("--yes")
    assert again.returncode == 0, again.stdout + again.stderr
    assert machine.setting("MEDIA_TV") == ""
    assert machine.setting("MEDIA_MOVIES") == str(films)
    asked = machine.setup("--yes", "--media", str(machine.home))  # control: asking still adds it
    assert asked.returncode == 0, asked.stdout + asked.stderr
    assert machine.setting("MEDIA_TV") == str(machine.home / "tv")


def test_files_without_a_final_newline_are_not_glued(machine: Machine) -> None:
    install_web(machine)
    env_file = machine.repo / ".env"
    kept = [
        x
        for x in env_file.read_text().splitlines()
        if not x.startswith(("WORKER_GPU=", "PLEX_TOKEN="))
    ]
    env_file.write_text("\n".join([*kept, "PLEX_TOKEN=abc123"]))
    store = machine.home / "store"
    result = machine.setup("--yes", "--gpu", "0", "--models-dir", str(store))
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.secret("plex_token") == "abc123"
    assert machine.setting("PLEX_TOKEN") == ""
    assert machine.setting("WORKER_GPU") == "0"
    assert machine.setting("MODEL_STORE_DIR") == str(store)


def test_the_model_store_may_not_be_in_a_media_folder(machine: Machine) -> None:
    (machine.home / "tv").mkdir()
    result = machine.setup(
        "--build", "--cli", "--yes", "--models-dir", str(machine.home / "tv/weights")
    )
    assert result.returncode != 0
    assert "inside a media folder" in result.stderr
    assert not (machine.home / "tv/weights").exists()
    assert not (machine.repo / ".env").exists()


def test_the_command_line_keeps_its_model_store_without_a_web_app(machine: Machine) -> None:
    store = machine.home / "my store"
    result = machine.setup("--build", "--cli", "--yes", "--models-dir", str(store))
    assert result.returncode == 0, result.stdout + result.stderr
    assert (machine.repo / ".env").read_text() == (
        f"MODEL_STORE_DIR={store}\nCOMPOSE_FILE=docker-compose.yml\n"
    )
    # Still no web app, for a rerun, the doctor and the start.
    assert machine.setup("--build", "--cli", "--yes").returncode == 0
    assert "compose" not in machine.docker_log().replace("compose version", "")
    assert "web app is not set up" in machine.doctor().stdout
    assert "--web" in machine.run("openupscale.sh", "start").stderr
    install_web(machine)
    assert machine.setting("MODEL_STORE_DIR") == str(store)
    assert machine.setting("APP_PORT") == "5480"


@pytest.mark.parametrize("web", [True, False])
def test_the_second_settings_file_is_moved_once(machine: Machine, web: bool) -> None:
    old = machine.repo / "config.local"
    store = machine.home / "old store"
    old.write_text(f"MODEL_STORE_DIR={str(store).replace(' ', chr(92) + ' ')}\n")
    assert "no longer read" in machine.doctor().stderr
    result = machine.setup("--yes", *(["--web"] if web else []))
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.setting("MODEL_STORE_DIR") == str(store)
    assert (store / "span.pth").read_bytes() == WEIGHTS
    assert not old.exists()


def test_two_different_stores_are_not_guessed_between(machine: Machine) -> None:
    install_web(machine)
    (machine.repo / "config.local").write_text("MODEL_STORE_DIR=/elsewhere\n")
    refused = machine.setup("--yes")
    assert (refused.returncode, "different model stores" in refused.stderr) == (1, True)
    assert (machine.repo / "config.local").exists()


def test_a_media_folder_that_is_not_there_stays_unused(machine: Machine) -> None:
    install_web(machine)
    assert machine.setting("MEDIA_TV") == ""
    assert "MEDIA_TV" not in machine.doctor().stdout


def published(machine: Machine) -> list[str]:
    version = (machine.repo / "VERSION").read_text().strip()
    return [f"davidamacey/openupscale-{name}:{version}" for name in ("api", "worker", "frontend")]


def test_published_images_are_downloaded_and_nothing_is_built(machine: Machine) -> None:
    result = machine.setup("--published", "--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    log = machine.docker_log()
    assert [
        line.removeprefix("pull ") for line in log.splitlines() if line.startswith("pull ")
    ] == (published(machine))
    assert "build" not in log
    # --yes is not a yes to NVIDIA's terms.
    assert machine.setting("NVIDIA_LICENSE_ACCEPTED") == "no"
    assert "NVIDIA's parts are off" in machine.doctor().stdout
    files = "docker-compose.yml:docker-compose.prod.yml"
    assert machine.setting("COMPOSE_FILE") == files
    assert "web app image is missing" not in machine.doctor().stdout

    # An update keeps to them, in the new version.
    (machine.repo / "VERSION").write_text("9.9.9\n")
    again = machine.setup("--yes")
    assert again.returncode == 0, again.stdout + again.stderr
    assert machine.setting("COMPOSE_FILE") == files
    assert machine.setting("IMAGE_TAG") == "9.9.9"
    assert f"pull {published(machine)[1]}" in machine.docker_log()


def test_a_yes_to_nvidias_terms_is_kept_and_downloads_nothing_more(machine: Machine) -> None:
    result = machine.setup("--published", "--yes", "--accept-nvidia-license")
    assert result.returncode == 0, result.stdout + result.stderr
    assert machine.setting("NVIDIA_LICENSE_ACCEPTED") == "yes"
    assert "nvidia_parts.py" not in machine.docker_log()
    assert "from NVIDIA" not in result.stdout  # the download of its parts that setup once listed
    assert "NVIDIA's terms are accepted" in machine.doctor().stdout
    assert machine.setup("--yes").returncode == 0
    assert machine.setting("NVIDIA_LICENSE_ACCEPTED") == "yes"


def test_an_image_built_here_asks_nothing_of_nvidias_parts(machine: Machine) -> None:
    assert machine.setup("--build", "--web", "--yes").returncode == 0
    assert "NVIDIA's parts" not in machine.doctor().stdout


def test_doctor_misses_a_published_image(machine: Machine) -> None:
    assert machine.setup("--published", "--yes").returncode == 0
    (machine.fake / "images").write_text("openupscale-api:local\nopenupscale-frontend:local\n")
    found = machine.doctor().stdout
    for image in published(machine):
        assert f"web app image is missing: {image}" in found


def test_a_version_that_is_not_published_says_what_to_do(machine: Machine) -> None:
    result = machine.setup("--published", "--yes", FAKE_PULL_FAIL="1")
    assert result.returncode != 0
    assert "without --published" in result.stderr
    assert not (machine.repo / ".env").exists()


def test_setup_names_nvidias_terms_before_it_downloads(machine: Machine) -> None:
    result = machine.setup("--build", "--cli")
    assert "NVIDIA's terms" in result.stdout
    assert "build" not in machine.docker_log()


def test_a_rerun_builds_only_when_asked(machine: Machine) -> None:
    install_web(machine)
    again = machine.setup()
    assert again.returncode == 0, again.stderr
    assert builds(machine) == (1, 1)
    assert machine.setup("--rebuild").returncode != 0
    assert builds(machine) == (1, 1)
    assert machine.setup("--rebuild", "--yes").returncode == 0
    assert builds(machine) == (2, 2)


def test_no_download_onto_a_full_disk(machine: Machine) -> None:
    df = machine.fake / "bin/df"
    df.write_text("#!/bin/sh\necho header\necho 'd 1 1 0 100% /'\n")
    df.chmod(0o755)
    result = machine.setup("--yes")
    assert result.returncode != 0
    assert "0 GB free" in result.stdout
    assert "build" not in machine.docker_log()


def test_quoted_settings_are_read_as_compose_reads_them(machine: Machine) -> None:
    shows = machine.home / "My TV"
    shows.mkdir()
    install_web(machine)
    edit_env(machine, "MEDIA_TV", f'MEDIA_TV="{shows}"')
    edit_env(machine, "MEDIA_HOME", f"MEDIA_HOME='{shows}'  # camera")
    result = machine.setup("--yes")
    assert result.returncode == 0, result.stderr
    assert "folder does not exist" not in machine.doctor().stdout


def test_a_missing_folder_names_the_option(machine: Machine) -> None:
    install_web(machine)
    edit_env(machine, "MEDIA_TV", "MEDIA_TV=/nonexistent")
    assert "--tv)" in machine.setup("--yes").stderr.replace(",", ")")


@pytest.mark.parametrize("port", ["0", "99999"])
def test_a_port_out_of_range_is_refused(machine: Machine, port: str) -> None:
    result = machine.setup("--build", "--web", "--yes", "--port", port)
    assert result.returncode != 0
    assert "--port" in result.stderr


def test_the_saved_web_gpu_is_the_one_checked(machine: Machine) -> None:
    result = machine.setup("--build", "--web", "--yes", "--gpu", "1", FAKE_SECOND="20000")
    assert result.returncode == 0, result.stderr
    again = machine.setup("--yes", FAKE_SECOND="100")
    assert "GPU 1 has only 100 MiB" in again.stdout
    assert "GPU 1 has only 100 MiB" in machine.doctor(FAKE_SECOND="100").stdout
    assert "device=0" not in machine.docker_log()


def test_several_cards_are_kept_checked_and_changed(machine: Machine) -> None:
    result = machine.setup("--build", "--web", "--yes", "--gpu", "1,0", FAKE_SECOND="20000")
    assert result.returncode == 0, result.stdout + result.stderr
    names = ("WORKER_GPU", "WORKER_GPU_2", "WORKER_GPU_3")
    assert [machine.setting(name) for name in names] == ["1", "0", ""]
    for card in "01":
        assert f"device={card} " in machine.docker_log(), "a container is tried with every card"
    again = machine.setup("--yes", FAKE_SECOND="100")
    assert "GPU 1 has only 100 MiB" in again.stdout
    assert [machine.setting(name) for name in names] == ["1", "0", ""]
    services = "postgres redis api worker downloader frontend"
    broken = machine.doctor(FAKE_SERVICES=services, FAKE_SECOND="20000")
    assert "services are not running: worker-2" in broken.stdout
    fixed = machine.doctor(FAKE_SERVICES=f"{services} worker-2", FAKE_SECOND="20000")
    assert fixed.returncode == 0, fixed.stdout
    assert machine.setup("--yes", "--gpu", "0").returncode == 0
    assert [machine.setting(name) for name in names] == ["0", "", ""]


@pytest.mark.parametrize("cards", ["0,0", "0,", "0,1,2,3", "a"])
def test_a_list_of_cards_that_cannot_work_is_refused(machine: Machine, cards: str) -> None:
    result = machine.setup("--build", "--web", "--yes", "--gpu", cards, FAKE_SECOND="20000")
    assert result.returncode != 0
    assert "--gpu" in result.stderr
    assert not (machine.repo / ".env").exists()


def test_a_card_that_is_missing_is_named(machine: Machine) -> None:
    result = machine.setup("--build", "--web", "--yes", "--gpu", "0,5")
    assert result.returncode != 0
    assert "there is no GPU 5" in result.stdout


def test_the_same_card_twice_in_the_settings_is_found(machine: Machine) -> None:
    install_web(machine)
    edit_env(machine, "WORKER_GPU_2", "WORKER_GPU_2=0")
    assert "more than once" in machine.doctor().stdout
    started = machine.run("openupscale.sh", "start")
    assert (started.returncode, "more than once" in started.stderr) == (1, True)
    assert "up -d" not in machine.docker_log()


def test_it_asks_which_cards_when_there_are_several(machine: Machine) -> None:
    ours, theirs = pty.openpty()
    os.write(ours, b"0,1\n" + b"\n" * 4)
    result = subprocess.run(
        [str(machine.repo / "setup-openupscale.sh"), "--build", "--web", "--dry-run"],
        env={**machine.env, "FAKE_SECOND": "20000"}, capture_output=True, text=True,
        check=False, stdin=theirs, timeout=60,
    )  # fmt: skip
    os.close(ours)
    os.close(theirs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Which cards may the web app use" in result.stderr
    assert "WORKER_GPU = 0,1" in result.stdout


def test_temporary_settings_are_ignored_by_git(tmp_path: Path) -> None:
    # A repository of its own, so that it also passes in a source download.
    shutil.copy(ROOT / ".gitignore", tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    result = subprocess.run(
        ["git", "-C", str(tmp_path), "check-ignore", "-q", ".env.new.x1"], check=False
    )
    assert result.returncode == 0


def test_a_file_name_that_looks_like_an_option(tmp_path: Path) -> None:
    clip = tmp_path / "in" / "a -h b.avi"
    clip.parent.mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:duration=0.2",
         "-c:v", "mpeg4", str(clip)],
        check=True,
    )  # fmt: skip
    result = subprocess.run(
        [str(ROOT / "openupscale.sh"), "upscale", str(clip), "-o", str(tmp_path / "out"), "--dry-run"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert "plan:" in result.stdout, result.stdout[:200]


def test_readme_clone_command_runs() -> None:
    assert (
        "git clone https://github.com/davidamacey/OpenUpscale.git"
        in (ROOT / "README.md").read_text()
    )


def test_a_new_installation_takes_the_published_images_with_every_model(machine: Machine) -> None:
    result = machine.setup("--yes")
    assert result.returncode == 0, result.stdout + result.stderr
    log = machine.docker_log()
    assert [
        line.removeprefix("pull ") for line in log.splitlines() if line.startswith("pull ")
    ] == published(machine)
    assert "build" not in log
    assert "model weights: 418 MB" in result.stdout
    assert sorted(path.name for path in (machine.repo / "weights").glob("*.pth")) == [
        "arniqa.pth",
        "span.pth",
    ]
    for name in ("MODEL_STORE_DIR", "OUTPUT_DIR", "WORK_DIR", "PUID", "WORKER_GPU", "APP_PORT"):
        assert machine.setting(name), name
    assert machine.doctor().returncode == 0, machine.doctor().stdout
    # Not started without being asked to.
    assert "compose up" not in log


def test_the_command_line_alone_takes_the_published_worker(machine: Machine) -> None:
    assert machine.setup("--cli", "--yes").returncode == 0
    pulls = [line for line in machine.docker_log().splitlines() if line.startswith("pull ")]
    assert pulls == [f"pull {published(machine)[1]}"]
    assert [path.name for path in (machine.repo / "weights").glob("*.pth")] == ["span.pth"]
    assert "web app is not set up" in machine.doctor().stdout
    again = machine.setup("--yes")
    assert again.returncode == 0, again.stdout + again.stderr
    assert machine.docker_log().count("pull ") == 1


@pytest.mark.parametrize("web", [True, False])
def test_an_installation_that_builds_keeps_building(machine: Machine, web: bool) -> None:
    assert machine.setup("--build", "--yes", *([] if web else ["--cli"])).returncode == 0
    assert machine.setup("--yes").returncode == 0
    assert "pull " not in machine.docker_log()


def test_an_installation_can_be_moved_to_building_and_back(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    assert machine.setup("--build", "--yes").returncode == 0
    assert machine.setting("COMPOSE_FILE") == "docker-compose.yml"
    assert "--tag openupscale-api:local" in machine.docker_log()
    assert machine.setup("--published", "--yes").returncode == 0
    assert machine.setting("COMPOSE_FILE") == "docker-compose.yml:docker-compose.prod.yml"


def test_the_grading_models_are_left_out_when_the_grade_is_off(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    edit_env(machine, "AI_GRADE", "AI_GRADE=off")
    (machine.repo / "weights/arniqa.pth").unlink()
    assert machine.setup("--yes").returncode == 0
    assert not (machine.repo / "weights/arniqa.pth").exists()


def test_it_starts_the_web_app_when_asked_to(machine: Machine) -> None:
    result = machine.setup("--yes", "--start")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "compose up -d" in machine.docker_log()
    assert "running, open http://127.0.0.1:5480" in result.stdout


def backups(machine: Machine) -> list[Path]:
    return sorted((machine.repo / "results/backups").glob("*.dump"))


def test_an_update_of_a_running_installation_saves_the_database_first(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    assert not backups(machine), "a new installation has nothing to save"
    result = machine.setup("--yes", FAKE_SERVICES="postgres redis api")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(backups(machine)) == 1
    assert "To go back" in result.stdout


def test_an_update_stops_when_the_database_cannot_be_saved(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    before = machine.docker_log().count("pull ")
    (machine.fake / "images").write_text("")
    result = machine.setup("--yes", FAKE_SERVICES="postgres", FAKE_DUMP_FAIL="1")
    assert result.returncode != 0
    assert "database could not be" in result.stderr
    assert machine.docker_log().count("pull ") == before


def test_doctor_names_the_log_of_a_failed_migration(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    result = machine.doctor(FAKE_MIGRATE_EXIT="1")
    assert result.returncode != 0
    assert "./openupscale.sh logs migrate" in result.stdout
    assert "logs migrate" not in machine.doctor().stdout


def test_doctor_warns_of_a_page_open_to_the_network(machine: Machine) -> None:
    assert machine.setup("--yes").returncode == 0
    edit_env(machine, "APP_BIND", "APP_BIND=0.0.0.0")
    lines = machine.doctor().stdout.splitlines()
    assert [line.split()[0] for line in lines if "without sign-in" in line] == ["WARN"]


def test_setup_says_that_an_open_page_takes_uploads_from_everybody(machine: Machine) -> None:
    first = machine.setup("--yes")
    assert "upload files to this machine" not in first.stdout
    edit_env(machine, "APP_BIND", "APP_BIND=0.0.0.0")
    assert "upload files to this machine" in machine.setup("--yes").stdout
    (machine.repo / "secrets/household_passphrase_argon2").write_text("hash")
    assert "upload files to this machine" not in machine.setup("--yes").stdout


def test_the_folder_for_uploads_is_made_also_for_settings_that_do_not_name_it(
    machine: Machine,
) -> None:
    install_web(machine)
    folder = machine.repo / "uploads"
    folder.rmdir()
    edit_env(machine, "UPLOAD_DIR", "")
    assert "folder for uploads does not exist" in machine.doctor().stdout
    assert machine.run("openupscale.sh", "start").returncode == 0
    assert folder.is_dir()
    folder.rmdir()
    assert machine.setup("--yes").returncode == 0
    assert folder.is_dir()


@pytest.mark.parametrize("folder", ["tv/uploads", "out/uploads", "out", "."])
def test_uploads_share_no_folder_with_media_or_results(machine: Machine, folder: str) -> None:
    (machine.home / "tv").mkdir()
    install_web(machine)
    edit_env(machine, "OUTPUT_DIR", f"OUTPUT_DIR={machine.home}/out")
    edit_env(machine, "UPLOAD_DIR", f"UPLOAD_DIR={machine.home / folder}")
    for result in (machine.setup("--yes"), machine.run("openupscale.sh", "start")):
        assert result.returncode != 0
        assert "UPLOAD_DIR" in result.stderr and "inside" in result.stderr
    assert "UPLOAD_DIR is inside" in machine.doctor().stdout
    assert not (machine.home / "tv/uploads").exists()


def test_doctor_names_a_runner_image_that_cannot_do_photos(machine: Machine) -> None:
    assert machine.setup("--build", "--cli", "--yes").returncode == 0
    assert "ok    the model runner image can do photos" in machine.doctor().stdout
    result = machine.doctor(FAKE_NO_PHOTOS="1")
    assert result.returncode == 1
    assert "FAIL  the model runner image cannot do photos" in result.stdout
