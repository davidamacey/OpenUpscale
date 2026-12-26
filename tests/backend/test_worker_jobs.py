"""Upscale jobs: a cancelled job leaves no published file."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest
from app.worker import process, upscale
from app.worker.context import Context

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
    repo = tmp_path / "fake"
    (repo / "models").mkdir(parents=True)
    (repo / "models/manifest.tsv").write_text("")
    script = repo / "openupscale.sh"
    script.write_text(FAKE.replace("MODE_DIR", str(repo)))
    script.chmod(0o755)
    return Context(replace(context.settings, repo_root=repo), context.sessions), repo


def submit(client, path: str = "Show/one.mkv") -> dict:
    body = {"root": "tv", "path": path, "engine": "lanczos"}
    answer = client.post("/api/jobs", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()[0]


def published(context) -> list[Path]:
    return [p for p in context.settings.output_dir.rglob("*") if p.is_file()]


def alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError:
        return False
    return state != "Z"


def test_finished_job_is_published(client, fake):
    context, _ = fake
    job = submit(client)
    upscale.run_job(context, UUID(job["id"]))
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done", done["log"]
    assert done["output"] == "tv/Show/one.1080p.lanczos.mkv"
    assert published(context) == [context.settings.output_dir / done["output"]]


def test_failed_job_publishes_nothing(client, fake):
    context, repo = fake
    (repo / "fail").touch()
    job = submit(client)
    upscale.run_job(context, UUID(job["id"]))
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "failed"
    assert published(context) == []


def test_cancelling_a_running_job_stops_it_and_publishes_nothing(client, fake, monkeypatch):
    context, repo = fake
    monkeypatch.setattr(upscale, "CHECK_EVERY_S", 0.1)
    monkeypatch.setattr(process, "KILL_GRACE_S", 2)
    (repo / "hang").touch()
    job = submit(client)
    worker = threading.Thread(target=upscale.run_job, args=(context, UUID(job["id"])))
    worker.start()
    deadline = time.monotonic() + 20
    while not (repo / "child").exists() or not (repo / "child").read_text().strip():
        assert time.monotonic() < deadline, "the fake upscale never started"
        time.sleep(0.05)
    child = int((repo / "child").read_text())

    assert client.post(f"/api/jobs/{job['id']}/cancel").json()["status"] == "cancelled"
    worker.join(30)
    assert not worker.is_alive()
    assert not alive(child), "the engine process outlived the cancel"
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "cancelled"
    assert published(context) == []


def test_cancel_after_the_engine_finished_still_publishes_nothing(client, fake, monkeypatch):
    context, _ = fake
    job = submit(client)
    real_run = process.run

    def run_then_cancel(*args, **kwargs):
        done = real_run(*args, **kwargs)
        assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200
        return done

    monkeypatch.setattr(process, "run", run_then_cancel)
    upscale.run_job(context, UUID(job["id"]))
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "cancelled"
    assert published(context) == []


def test_a_cancelled_queued_job_never_runs(client, fake):
    context, _ = fake
    job = submit(client)
    client.post(f"/api/jobs/{job['id']}/cancel")
    upscale.run_job(context, UUID(job["id"]))
    assert published(context) == []
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200


def test_the_same_video_is_not_queued_twice_and_stems_do_not_collide(client, queue, settings):
    show = settings.media_dir / "tv/Show"
    os.link(show / "one.mkv", show / "one.mp4")
    first = submit(client)
    assert submit(client)["id"] == first["id"]
    assert len(queue.sent) == 1
    both = client.post("/api/jobs", json={"root": "tv", "path": "Show", "engine": "lanczos"})
    assert len({job["id"] for job in both.json()}) == 3
    with client.app.state.sessions() as session:
        from app.repositories import jobs as repo

        targets = {repo.get(session, UUID(job["id"])).target for job in both.json()}
    assert "tv/Show/one.mkv.1080p.lanczos.mkv" in targets
    assert "tv/Show/one.mp4.1080p.lanczos.mkv" in targets
    assert "tv/Show/two.1080p.lanczos.mkv" in targets


def test_job_pages_go_newest_first(client):
    client.post("/api/jobs", json={"root": "tv", "path": "Show", "engine": "lanczos"})
    first = client.get("/api/jobs", params={"limit": 1}).json()
    rest = client.get("/api/jobs", params={"limit": 5, "cursor": first["next_cursor"]}).json()
    assert [first["items"][0]["source"], rest["items"][0]["source"]] == [
        "tv/Show/two.mkv",
        "tv/Show/one.mkv",
    ]
    assert rest["next_cursor"] is None
