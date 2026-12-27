"""Every file a Dockerfile copies is let through by its ignore list, so that an image can be built at all."""

from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
# Those built from the repository's root, each with an ignore list that lets in only what is named.
DOCKERFILES = ("backend/Dockerfile", "backend/worker.Dockerfile")


def copied(dockerfile: Path) -> list[str]:
    lines = [
        line.split() for line in dockerfile.read_text().splitlines() if line.startswith("COPY ")
    ]
    return [word for words in lines if not words[1].startswith("--from") for word in words[1:-1]
            if not word.startswith("--")]  # fmt: skip


@pytest.mark.parametrize("name", DOCKERFILES)
def test_the_build_context_holds_every_copied_file(name: str) -> None:
    ignore = (ROOT / f"{name}.dockerignore").read_text().splitlines()
    allowed = [line[1:].rstrip("/") for line in ignore if line.startswith("!")]
    sources = copied(ROOT / name)
    assert sources
    missing = [s for s in sources if not any(s == a or s.startswith(f"{a}/") for a in allowed)]
    assert missing == []
