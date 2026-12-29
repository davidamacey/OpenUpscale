"""Every file a Dockerfile copies exists and is let through by its ignore list, so that an image can be built at all.
Whether it does build is checked by scripts/build_images.sh --check."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
# Every one of ours, with the folder it is built from.
CONTEXTS = {
    "backend/Dockerfile": ".",
    "backend/worker.Dockerfile": ".",
    "frontend/Dockerfile": "frontend",
    "runner/Dockerfile": "runner",
    "runner/public.Dockerfile": "runner",
}


def copied(dockerfile: Path) -> list[str]:
    lines = [
        line.split() for line in dockerfile.read_text().splitlines() if line.startswith("COPY ")
    ]
    return [word for words in lines if not words[1].startswith("--from") for word in words[1:-1]
            if not word.startswith("--")]  # fmt: skip


@pytest.mark.parametrize("name", [name for name, context in CONTEXTS.items() if context == "."])
def test_the_build_context_holds_every_copied_file(name: str) -> None:
    ignore = (ROOT / f"{name}.dockerignore").read_text().splitlines()
    allowed = [line[1:].rstrip("/") for line in ignore if line.startswith("!")]
    sources = copied(ROOT / name)
    assert sources
    missing = [s for s in sources if not any(s == a or s.startswith(f"{a}/") for a in allowed)]
    assert missing == []


@pytest.mark.parametrize("name", CONTEXTS)
def test_every_copied_file_exists(name: str) -> None:
    context = ROOT / CONTEXTS[name]
    sources = copied(ROOT / name)
    assert sources
    assert [source for source in sources if source != "." and not any(context.glob(source))] == []


def test_the_build_script_knows_every_image_and_builds_it_as_compose_does() -> None:
    text = (ROOT / "scripts/images.sh").read_text()
    lines = re.findall(r'^ +([\w| -]+)\) echo "(\S+) (\S+)" ;;', text, re.MULTILINE)
    recipes = [
        (image, context, file) for names, context, file in lines for image in names.split(" | ")
    ]
    assert {file: context for _, context, file in recipes} == CONTEXTS
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    built = {
        name: (str(Path(own["build"]["context"])), own["build"].get("dockerfile"), own["image"])
        for name, own in services.items()
        if "build" in own
    }
    ours = {
        image: (context, file if context == "." else None, f"openupscale-{image}:local")
        for image, context, file in recipes
        # The public ones are for Docker Hub, and Compose builds neither them nor the runner's.
        if image not in ("runner", "public-runner", "public-worker")
    }
    assert built == ours


def archives(dockerfile: str) -> dict[str, tuple[str, str]]:
    """The downloads of a Dockerfile: the name each is saved as, with its checksum and address."""
    text = (ROOT / dockerfile).read_text().replace("\\\n", " ")
    found = re.findall(
        r"^ADD --checksum=sha256:([0-9a-f]{64})\s+(\S+)\s+/(\S+)$", text, re.MULTILINE
    )
    assert len(found) == len(re.findall(r"^ADD ", text, re.MULTILINE)), (
        f"{dockerfile}: every ADD is checked"
    )
    return {name: (checksum, address) for checksum, address, name in found}


def stage(dockerfile: str, name: str) -> str:
    text = (ROOT / dockerfile).read_text()
    (found,) = [
        part
        for part in re.split(r"(?m)^(?=FROM )", text)
        if part.split("\n")[0].endswith(f" AS {name}")
    ]
    return "\n".join(line for line in found.splitlines() if line and not line.startswith("#"))


RUNNERS = ["runner/Dockerfile", "runner/public.Dockerfile"]


def test_the_runners_build_the_heic_reader_alike() -> None:
    for name in ("photo-sources", "photo"):
        assert stage(RUNNERS[0], name) == stage(RUNNERS[1], name)
    assert {"libde265-1.1.3.tar.gz", "libheif-1.23.7.tar.gz"} <= set(archives(RUNNERS[0]))


def test_the_runners_and_the_ci_have_one_exiftool() -> None:
    assert stage(RUNNERS[0], "exiftool-source") == stage(RUNNERS[1], "exiftool-source")
    checksum, address = archives(RUNNERS[0])["exiftool.tar.gz"]
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    assert checksum in ci and address in ci


@pytest.mark.parametrize("name", [*RUNNERS, "backend/Dockerfile"])
def test_python_reads_heic_with_the_same_releases_everywhere(name: str) -> None:
    ours = {
        file: what
        for file, what in archives(name).items()
        if file.startswith(("pillow_heif-", "pyvips-"))
    }
    assert set(ours) == {"pillow_heif-1.9.0.tar.gz", "pyvips-3.2.0.tar.gz"}
    assert ours.items() <= archives(RUNNERS[0]).items()
    # The wheel of pillow-heif holds x265, which is GPL.
    for requirements in ("runner/requirements.txt", "runner/public-requirements.txt",
                         "backend/requirements.txt", "backend/photo-requirements.txt"):  # fmt: skip
        assert not re.search(r"(?mi)^pillow.heif", (ROOT / requirements).read_text()), requirements


@pytest.mark.parametrize("name", [name for name in CONTEXTS if name != "frontend/Dockerfile"])
def test_every_image_that_runs_python_on_files_has_the_photo_package(name: str) -> None:
    lines = [line for line in (ROOT / name).read_text().splitlines() if line.startswith("COPY ")]
    wanted = (
        "COPY --from=photos *.py /app/photos/"
        if CONTEXTS[name] == "runner"
        else "COPY photos /app/photos"
    )
    assert wanted in lines
    if CONTEXTS[name] == "runner":
        builder = (
            "scripts/build_runner.sh" if name == "runner/Dockerfile" else "scripts/build_images.sh"
        )
        assert '--build-context "photos=$ROOT/photos"' in (ROOT / builder).read_text()


def test_the_photo_program_knows_the_version_it_writes_into_a_photo() -> None:
    """In the runner of the worker: openupscale.sh and the web app both read /app/VERSION."""
    assert "VERSION" in copied(ROOT / "backend/worker.Dockerfile")


@pytest.mark.parametrize(
    ("service", "dockerfile"),
    [("api", "backend/Dockerfile"), ("worker", "backend/worker.Dockerfile")],
)
def test_in_development_the_code_of_a_service_is_that_of_the_repository(
    service: str, dockerfile: str
) -> None:
    folders = {source for source in copied(ROOT / dockerfile) if (ROOT / source).is_dir()}
    override = yaml.safe_load((ROOT / "docker-compose.override.yml").read_text())["services"]
    mounted = [volume.split(":")[0].removeprefix("./") for volume in override[service]["volumes"]]
    assert "photos" in folders
    assert [f for f in folders if not any(f == m or f.startswith(f"{m}/") for m in mounted)] == []


def triggers(workflow: str) -> dict:
    # YAML 1.1 reads the key "on" as true.
    return yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())[True]


def test_a_change_to_a_folder_that_an_image_copies_builds_it_in_ci() -> None:
    lines = (ROOT / "backend/Dockerfile").read_text().splitlines()
    sources = [s for line in lines if line.startswith("COPY ") for s in line.split()[1:-1]]
    folders = {s.split("/")[0] for s in sources if "/" in s and not s.startswith(("--", "/"))} | {
        "photos"
    }
    for event in ("push", "pull_request"):
        assert (
            folders - {p.removesuffix("/**") for p in triggers("images.yml")[event]["paths"]}
            == set()
        )


def test_a_branch_with_a_pull_request_builds_the_docs_once() -> None:
    assert triggers("docs.yml")["push"]["branches"] == ["main"]
