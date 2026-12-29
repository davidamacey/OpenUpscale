"""Fixtures for the web app: SQLite, a fake queue and small generated videos. No containers, no GPU."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.db import make_sessions
from app.main import create_app
from app.models import Base, ModelFile, Preferences
from app.repositories import rounds
from app.services import cards, grading, weights
from app.worker import heartbeat, render
from app.worker.context import Context
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from sqlalchemy.exc import OperationalError


@event.listens_for(Engine, "connect")
def _no_wait_for_the_disk(connection, _record) -> None:
    """A test's database need not survive a power cut, and each table made is a write of its own."""
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA synchronous=OFF")


class FakeQueue:
    def __init__(self) -> None:
        self.sent: list[tuple] = []
        self.empty = True

    def _send(self, *message, card: int | None) -> None:
        self.sent.append(message if card is None else (*message, f"gpu{card}"))

    def render_output(self, output_id, card=None) -> None:
        self._send("render_output", output_id, card=card)

    def grade_round(self, round_id) -> None:
        self.sent.append(("grade_round", round_id))

    def make_originals(self, round_id) -> None:
        self.sent.append(("make_originals", round_id))

    def previews(self, card=None) -> None:
        self._send("previews", card=card)

    def next_job(self, card: int) -> None:
        self.sent.append(("next_job", card))

    def smoke(self) -> None:
        self.sent.append(("smoke",))

    def model_files(self) -> None:
        self.sent.append(("model_files",))

    def index_library(self) -> None:
        self.sent.append(("index_library",))

    def scans(self) -> None:
        self.sent.append(("scans",))

    def uploads(self) -> None:
        self.sent.append(("uploads",))

    def is_empty(self, _queue: str) -> bool:
        return self.empty


class Outage:
    """Sessions of a database that can go away. Queries that already have a session are not touched."""

    def __init__(self, sessions) -> None:
        self._sessions, self.kw, self.down = sessions, sessions.kw, False

    def _check(self) -> None:
        if self.down:
            raise OperationalError("SELECT 1", None, Exception("connection refused"))

    def __call__(self):
        self._check()
        return self._sessions()

    def begin(self):
        self._check()
        return self._sessions.begin()

    def for_seconds(self, seconds: float) -> None:
        self.down = True
        threading.Timer(seconds, self.over).start()

    def over(self) -> None:
        self.down = False


def install(settings, sessions, *names: str) -> None:
    """Files that count as downloaded and checked."""
    with sessions.begin() as session:
        for name in names:
            item = weights.manifest(settings)[name]
            (settings.model_store_dir / item.file).write_bytes(b"not a model")
            size, time = weights.on_disk(settings, item)
            session.add(ModelFile(name=name, status="ready", size_bytes=size, mtime_ns=time))


def gpu(used_mb: int = 100, total_mb: int = 49140) -> dict:
    """What a card says of itself."""
    return {
        "uuid": "GPU-1", "name": "NVIDIA RTX A6000", "memory_used_mb": used_mb,
        "memory_total_mb": total_mb,
    }  # fmt: skip


def on_card(context, card: int, total_mb: int = 49140) -> Context:
    """The worker of another card, which has reported once and is idle."""
    with context.sessions.begin() as session:
        cards.record(session, card, gpu(total_mb=total_mb), busy=False)
    return Context(context.settings.model_copy(update={"worker_gpu": card}), context.sessions)


def outputs_of(context, round_id) -> list:
    """The versions of a round, in the order in which they are made."""
    with context.sessions() as session:
        clips = rounds.get(session, round_id).clips
        return [output.public_id for clip in clips for output in clip.outputs]


def render_round(context, round_id) -> None:
    """As one worker does it, one message after the other."""
    for output_id in outputs_of(context, round_id):
        render.render_output(context, output_id)


def job_body(
    path: str,
    *,
    preset_id: str = "plain-resize",
    on_existing: str = "skip",
    card: int | None = None,
    **choices,
) -> dict:
    """A request for jobs. The choices are what differs from the preset."""
    overrides = choices.pop("overrides", {}) | choices
    asked = {
        "root": "tv",
        "path": path,
        "preset_id": preset_id,
        "on_existing": on_existing,
        "card": card,
    }
    return asked | {"overrides": overrides}


def queue_videos(client, path: str = "Show/one.mkv", **choices) -> list[dict]:
    """Queues them, and gives the new jobs in their order."""
    answer = client.post("/api/jobs", json=job_body(path, **choices))
    assert answer.status_code == 200, answer.text
    batch = answer.json()["batch"]
    rows = client.get("/api/jobs", params={"view": "waiting"}).json()["items"]
    return [row for row in rows if batch and row["batch"]["id"] == batch["id"]]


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
    for folder in (
        "media/tv/Show",
        "media/movies",
        "media/home",
        "uploads",
        "output",
        "work",
        "models",
    ):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("one.mkv", "two.mkv"):
        shutil.copy(sample, tmp_path / "media/tv/Show" / name)
    return Settings(
        database_url=f"sqlite:///{tmp_path}/app.db",
        broker_url="memory://",
        repo_root=ROOT,
        media_dir=tmp_path / "media",
        upload_dir=tmp_path / "uploads",
        output_dir=tmp_path / "output",
        work_dir=tmp_path / "work",
        model_store_dir=tmp_path / "models",
    )


@pytest.fixture(autouse=True)
def nvidia_smi(monkeypatch) -> None:
    """The cards of the test machine are not under test."""
    monkeypatch.setattr(heartbeat, "QUERY", ["echo", ", ".join(map(str, gpu().values()))])


@pytest.fixture
def context(settings) -> Context:
    sessions = make_sessions(settings)
    Base.metadata.create_all(sessions.kw["bind"])
    with sessions.begin() as session:
        # As the migration does. The disk of the test machine is not under test.
        session.add(Preferences(id=1, min_free_disk_gb=0))
        cards.record(session, 0, gpu(), busy=False)
    install(settings, sessions, "span")
    yield Context(settings, sessions)
    sessions.kw["bind"].dispose()


# Stands in for openupscale.sh: writes into -o like the real one, then does what MODE says.
FAKE = """#!/bin/bash
set -e
while (($#)); do [[ $1 == -o ]] && out=$2; [[ $1 == upscale ]] && src=$2; shift; done
name=$(basename "$src")
echo half > "$out/${name%.*}.1080p.mkv"
if [[ -f MODE_DIR/hang ]]; then
    sleep 60 &
    echo $! > MODE_DIR/child
    wait
fi
[[ ! -f MODE_DIR/fail ]] || exit 3
"""


@pytest.fixture
def fake(context, tmp_path) -> tuple[Context, Path]:
    """A context whose openupscale.sh is FAKE, and the folder where files choose what it does."""
    repo = tmp_path / "fake"
    (repo / "models").mkdir(parents=True)
    (repo / "models/manifest.tsv").write_text("# name\tgroup\tfile\tsha256\turl\tlicence\tbytes\n")
    script = repo / "openupscale.sh"
    script.write_text(FAKE.replace("MODE_DIR", str(repo)))
    script.chmod(0o755)
    return Context(context.settings.model_copy(update={"repo_root": repo}), context.sessions), repo


@pytest.fixture
def shaky(context) -> Context:
    """The same database through sessions that a test can take away: shaky.sessions.down."""
    return Context(context.settings, Outage(context.sessions))


@pytest.fixture
def grading_weights(context) -> None:
    items = weights.in_groups(context.settings, weights.GRADING)
    install(context.settings, context.sessions, *(item.name for item in items))


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(context, queue) -> TestClient:
    return TestClient(create_app(context.settings, context.sessions, queue))
