"""Images are built from the files here: the scan refuses others, and the check leaves the app's own alone. With a
stand-in for Docker."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Keeps the label of every tag in a file, and logs what is asked of it.
DOCKER = """#!/usr/bin/env bash
echo "$*" >> "$FAKE/docker.log"
case "$1" in
    build)
        [[ -z ${FAKE_BUILD_FAIL-} ]] || exit 1
        while (($#)); do
            [[ $1 == --label ]] && label=${2#*=}
            [[ $1 == --tag || $1 == -t ]] && tag=$2
            shift
        done
        echo "$label" > "$FAKE/images/$tag" ;;
    run) exit "${FAKE_START-0}" ;;
    image)
        case $2 in
            inspect) cat "$FAKE/images/$3" 2> /dev/null ;;
            rm) shift 2; for tag in "$@"; do rm "$FAKE/images/$tag"; done ;;
        esac ;;
esac
"""
WEB = ["openupscale-api:local", "openupscale-frontend:local", "openupscale-worker:local"]


class Repo:
    def __init__(self, tmp: Path) -> None:
        self.root, self.fake = tmp / "my repo", tmp / "fake"
        (self.fake / "images").mkdir(parents=True)
        (self.fake / "bin").mkdir()
        for name in ("scripts", "backend", "runner", "models", "photos"):
            shutil.copytree(ROOT / name, self.root / name)
        for name in ("docker-compose.yml", "VERSION", "openupscale.sh"):
            shutil.copy(ROOT / name, self.root / name)
        (self.root / "frontend/src").mkdir(parents=True)
        shutil.copy(ROOT / "frontend/Dockerfile", self.root / "frontend/Dockerfile")
        # It reads a real image; tests/test_check_image.py is about it.
        (self.root / "scripts/release/check_image.py").write_text("#!/bin/sh\n")
        for name, text in {"docker": DOCKER, "trivy": '#!/bin/sh\necho "scanned $*"\n'}.items():
            (self.fake / "bin" / name).write_text(text)
            (self.fake / "bin" / name).chmod(0o755)

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        base = {"PATH": f"{self.fake}/bin:{os.environ['PATH']}", "FAKE": str(self.fake)}
        return subprocess.run([self.root / "scripts" / script, *args], env=base | env, check=False,
                              capture_output=True, text=True)  # fmt: skip

    def build(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return self.run("build_images.sh", *args, **env)

    def refused(self) -> list[str]:
        """The images that the scan refuses. It fails for them, and passes without."""
        done = self.run("scan_images.sh", *WEB)
        found = re.findall(r"^refused: (\S+)", done.stderr, re.MULTILINE)
        assert (done.returncode != 0) == bool(found), done.stdout + done.stderr
        return found

    def images(self) -> list[str]:
        return sorted(path.name for path in (self.fake / "images").iterdir())


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    made = Repo(tmp_path)
    (made.root / "weights/wheels").mkdir(parents=True)
    done = made.build("runner", "api", "worker", "frontend")
    assert done.returncode == 0, done.stderr
    return made


def test_what_was_just_built_is_scanned(repo: Repo) -> None:
    assert repo.refused() == []


@pytest.mark.parametrize(
    ("changed", "stale"),
    [
        ("backend/app/main.py", ["api", "worker"]),
        ("models/engines.tsv", ["api", "worker"]),
        ("backend/worker.Dockerfile", ["worker"]),
        ("backend/Dockerfile.dockerignore", ["api"]),
        ("runner/requirements.txt", ["worker"]),
        ("frontend/src/new.ts", ["frontend"]),
        ("photos/read.py", ["api", "worker"]),
        ("backend/openapi.json", []),
        ("backend/app/__pycache__/x.pyc", []),
    ],
)
def test_the_scan_refuses_an_image_of_other_files(
    repo: Repo, changed: str, stale: list[str]
) -> None:
    path = repo.root / changed
    path.parent.mkdir(exist_ok=True)
    with path.open("a") as file:
        file.write("\n# changed\n")
    # A build that fails leaves the old image under its tag.
    assert repo.build(FAKE_BUILD_FAIL="1").returncode != 0
    assert repo.refused() == [f"openupscale-{name}:local" for name in sorted(stale)]
    assert repo.build("runner", "api", "worker", "frontend").returncode == 0
    assert repo.refused() == []


def test_a_worker_on_an_old_runner_is_refused(repo: Repo) -> None:
    (repo.root / "runner/requirements.txt").write_text("other")
    assert repo.build("worker").returncode == 0
    assert repo.refused() == ["openupscale-worker:local"]


def test_the_worker_is_made_from_the_runner_image(repo: Repo) -> None:
    log = (repo.fake / "docker.log").read_text().splitlines()
    (worker,) = [line for line in log if "--tag openupscale-worker:local" in line]
    assert "RUNNER_IMAGE=openupscale-runner:local" in worker


def test_the_runner_image_is_made_of_the_photo_package_too(repo: Repo) -> None:
    for runner in ("runner", "public-runner"):
        script = f'ROOT="$1"; source "$ROOT/scripts/images.sh"; image_inputs {runner}'
        of = ["bash", "-c", script, "bash", str(repo.root)]
        old = subprocess.run(of, capture_output=True, text=True, check=True).stdout
        with (repo.root / "photos/read.py").open("a") as file:
            file.write(f"# for {runner}\n")
        assert subprocess.run(of, capture_output=True, text=True, check=True).stdout != old


def test_the_check_of_the_runner_builds_its_image_and_removes_it(repo: Repo) -> None:
    before = repo.images()
    assert "openupscale-runner:local" in before
    (repo.fake / "images/openupscale-runner:local").write_text("other")
    done = repo.build("--check", "runner")
    assert done.returncode == 0, done.stderr
    log = (repo.fake / "docker.log").read_text()
    assert "image rm openupscale-runner:check" in log
    assert repo.images() == before


def test_an_image_built_by_hand_is_refused(repo: Repo) -> None:
    (repo.fake / "images/openupscale-api:local").write_text("\n")
    assert repo.refused() == ["openupscale-api:local"]


def test_the_check_builds_what_changed_and_leaves_the_apps_images_alone(repo: Repo) -> None:
    (repo.root / "backend/app/main.py").write_text("# changed")
    before = {name: (repo.fake / "images" / name).read_text() for name in repo.images()}
    (repo.fake / "docker.log").unlink()
    done = repo.build("--check", "runner", "api", "worker", "frontend")
    assert done.returncode == 0, done.stderr
    log = (repo.fake / "docker.log").read_text().splitlines()
    built = [re.search(r"openupscale-(\S+)", line.split("--tag")[1])[1]
             for line in log if line.startswith("build ")]  # fmt: skip
    assert built == ["api:check", "worker:check"]
    assert {name: (repo.fake / "images" / name).read_text() for name in repo.images()} == before


@pytest.mark.parametrize("broken", [{"FAKE_BUILD_FAIL": "1"}, {"FAKE_START": "1"}])
def test_the_check_fails_when_an_image_cannot_be_built_or_started(repo: Repo, broken: dict) -> None:
    (repo.root / "backend/app/main.py").write_text("# changed")
    assert repo.build("--check", "api", **broken).returncode != 0
    assert "openupscale-api:check" not in repo.images()


def committed(repo: Repo) -> None:
    (repo.root / ".gitignore").write_text("weights/\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(repo.root)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "test: all"], check=True)


def uploads(repo: Repo) -> list[str]:
    log = (repo.fake / "docker.log").read_text().splitlines()
    return [line.removeprefix("push ") for line in log if line.startswith("push ")]


def test_a_release_uploads_the_images(repo: Repo) -> None:
    committed(repo)
    done = repo.run("release/build_push.sh", "--push", "--version=1.2.3")
    assert done.returncode == 0, done.stderr
    assert uploads(repo) == [
        f"davidamacey/openupscale-{name}:{tag}"
        for name in ("api", "frontend", "worker")
        for tag in ("1.2.3", "latest")
    ]


def test_a_release_uploads_nothing_when_the_worker_holds_what_it_may_not(repo: Repo) -> None:
    (repo.root / "scripts/release/check_image.py").write_text("#!/bin/sh\nexit 1\n")
    committed(repo)
    assert repo.run("release/build_push.sh", "--push").returncode != 0
    assert uploads(repo) == []


def test_a_release_uploads_nothing_unless_asked(repo: Repo) -> None:
    done = repo.run("release/build_push.sh")
    assert done.returncode == 0, done.stderr
    assert (
        "tag openupscale-api:local davidamacey/openupscale-api:"
        in (repo.fake / "docker.log").read_text()
    )
    assert uploads(repo) == []


def test_a_release_uploads_nothing_with_a_vulnerable_image(repo: Repo) -> None:
    committed(repo)
    (repo.fake / "bin/trivy").write_text('#!/bin/sh\ncase "$*" in *frontend*) exit 1 ;; esac\n')
    assert repo.run("release/build_push.sh", "--push").returncode != 0
    assert uploads(repo) == []


def test_a_release_uploads_nothing_that_no_commit_has(repo: Repo) -> None:
    not_a_repository = {"GIT_CEILING_DIRECTORIES": str(repo.root.parent)}
    assert repo.run("release/build_push.sh", "--push", **not_a_repository).returncode != 0
    committed(repo)
    (repo.root / "backend/app/main.py").write_text("# changed")
    done = repo.run("release/build_push.sh", "--push")
    assert done.returncode == 1
    assert "not committed" in done.stderr
    assert uploads(repo) == []
