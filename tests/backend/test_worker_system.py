"""System report, background actions and what a restarted worker picks up."""

from __future__ import annotations

from app.models import utcnow
from app.repositories import jobs as jobs_repo
from app.repositories import state
from app.worker import heartbeat, maintenance, recover
from conftest import queue_videos


def test_gpus_come_from_the_worker(client, context, monkeypatch):
    before = client.get("/api/system").json()
    assert (before["worker_online"], before["gpus"]) == (False, [])
    monkeypatch.setattr(heartbeat, "QUERY", ["echo", "0, NVIDIA RTX A6000, 12, 49140"])
    heartbeat.beat(context)
    after = client.get("/api/system").json()
    assert after["worker_online"] is True
    assert after["gpus"] == [
        {"index": 0, "name": "NVIDIA RTX A6000", "memory_used_mb": 12, "memory_total_mb": 49140}
    ]
    assert {f["name"] for f in after["folders"]} == {
        "tv",
        "movies",
        "home",
        "output",
        "models",
        "work",
    }


def test_engines_report_what_is_installed(client):
    found = {e["id"]: e["installed"] for e in client.get("/api/engines").json()}
    assert found == {
        "lanczos": True,
        "span": True,
        "x2plus": False,
        "anime": False,
        "general": False,
        "x4plus": False,
        "vsr": True,
        "vsr-ultra": True,
    }


def test_a_background_action_is_queued_once_and_reports(client, context, queue, monkeypatch):
    assert client.get("/api/system/smoke").json() == {"status": "idle", "log": ""}
    for _ in range(2):
        assert client.post("/api/system/smoke").json()["status"] == "queued"
    assert queue.sent == [("smoke",)]
    real = maintenance.process.run
    monkeypatch.setattr(
        maintenance.process, "run", lambda _cmd, **kw: real(["echo", "ok span"], **kw)
    )
    maintenance.smoke(context)
    assert client.get("/api/system/smoke").json() == {"status": "done", "log": "ok span\n"}


def test_restart_queues_interrupted_work_again(client, context, queue):
    job = queue_videos(client)[0]
    client.post("/api/system/smoke")
    with context.sessions.begin() as session:
        assert jobs_repo.claim_next(session, "gpu", utcnow())
        assert state.claim_task(session, "smoke", utcnow())
    queue.sent.clear()
    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("next_job",)]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"
    assert client.get("/api/system/smoke").json()["status"] == "failed"
