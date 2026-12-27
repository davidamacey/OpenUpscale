"""Fixtures for the web app: SQLite, a fake queue and small generated videos. No containers, no GPU."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.db import make_sessions
from app.main import create_app
from app.models import Base
from app.services import grading, weights
from app.worker.context import Context
from fastapi.testclient import TestClient


class FakeQueue:
    def __init__(self) -> None:
        self.sent: list[tuple] = []

    def render_round(self, round_id) -> None:
        self.sent.append(("render_round", round_id))

    def grade_round(self, round_id) -> None:
        self.sent.append(("grade_round", round_id))

    def upscale_job(self, job_id) -> None:
        self.sent.append(("upscale_job", job_id))

    def smoke(self) -> None:
        self.sent.append(("smoke",))

    def download(self) -> None:
        self.sent.append(("download",))


def readings(delta: float = 0.0, **changed) -> dict:
    """What the grader reports for one version: every measurement moved by delta, unless given."""
    every = {
        name: {"value": 1 + delta, "baseline": 1.0, "delta": delta}
        for name in grading.load_rules().metrics
    }
    return every | changed


def make_video(path: Path, seconds: int = 4) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
            "-i", f"testsrc=size=160x120:rate=25:duration={seconds}", "-f", "lavfi",
            "-i", f"sine=duration={seconds}", "-c:v", "mpeg4", "-q:v", "4", "-c:a", "aac",
            "-shortest", str(path),
        ],
        check=True,
        timeout=60,
    )  # fmt: skip
    return path


@pytest.fixture(scope="session")
def sample(tmp_path_factory) -> Path:
    return make_video(tmp_path_factory.mktemp("sample") / "sample.mkv")


@pytest.fixture
def settings(tmp_path, sample) -> Settings:
    for folder in ("media/tv/Show", "media/movies", "media/home", "output", "work", "models"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("one.mkv", "two.mkv"):
        shutil.copy(sample, tmp_path / "media/tv/Show" / name)
    # Present is all that "installed" means for this engine.
    (tmp_path / "models/2xLiveActionV1_SPAN_490000.pth").write_bytes(b"not a model")
    return Settings(
        database_url=f"sqlite:///{tmp_path}/app.db",
        broker_url="memory://",
        repo_root=ROOT,
        media_dir=tmp_path / "media",
        output_dir=tmp_path / "output",
        work_dir=tmp_path / "work",
        model_store_dir=tmp_path / "models",
    )


@pytest.fixture
def context(settings) -> Context:
    sessions = make_sessions(settings.database_url)
    Base.metadata.create_all(sessions.kw["bind"])
    yield Context(settings, sessions)
    sessions.kw["bind"].dispose()


@pytest.fixture
def grading_weights(settings) -> None:
    """Files that make the AI grade count as installed."""
    for item in weights.listed(settings, weights.GRADING):
        (settings.model_store_dir / item.file).write_bytes(b"not a model")


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(context, queue) -> TestClient:
    return TestClient(create_app(context.settings, context.sessions, queue))
