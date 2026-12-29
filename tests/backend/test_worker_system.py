"""System report, background actions and what a restarted worker picks up."""

from __future__ import annotations

from app.models import utcnow
from app.repositories import jobs as jobs_repo
from app.repositories import state
from app.services.engines import catalogue
from app.worker import heartbeat, maintenance, recover
from conftest import on_card, queue_videos


def test_gpus_come_from_the_worker(client, context, monkeypatch):
    before = client.get("/api/system").json()
    assert [gpu["index"] for gpu in before["gpus"]] == [0]
    monkeypatch.setattr(heartbeat, "QUERY", ["echo", "GPU-7, NVIDIA RTX A6000, 12, 49140"])
    # Its own container calls every card 0: the number is that of the host.
    heartbeat.beat(on_card(context, 2))
    after = client.get("/api/system").json()
    assert after["worker_online"] is True
    assert after["gpus"][1] == {
        "index": 2, "uuid": "GPU-7", "name": "NVIDIA RTX A6000", "memory_used_mb": 12,
        "memory_total_mb": 49140, "online": True, "enabled": True, "busy": False, "hold": None,
            "encodes": [],
    }  # fmt: skip
    assert {f["name"] for f in after["folders"]} == {
        "tv",
        "movies",
        "home",
        "output",
        "models",
        "work",
        "uploads",
    }


def test_engines_report_what_is_installed(client):
    found = {e["id"]: e["installed"] for e in client.get("/api/engines").json()}
    # All of the catalogue. The fixtures install span; a plain resize and NVIDIA's have no file.
    there = {"lanczos", "span", "vsr", "vsr-ultra"}
    assert found == {name: name in there for name in catalogue()}


def test_a_model_that_the_worker_has_no_program_for_is_not_offered(client, context, monkeypatch):
    """As in the image from Docker Hub before NVIDIA's terms are accepted."""
    monkeypatch.setenv("NVIDIA_LICENSE_ACCEPTED", "no")
    monkeypatch.setattr(heartbeat, "QUERY", ["echo", "GPU-7, NVIDIA RTX A6000, 12, 49140"])
    heartbeat.beat(context)
    heartbeat.find_lacks(context)
    cards = {e["id"]: e for e in client.get("/api/engines").json()}
    for name in ("vsr", "vsr-ultra"):
        assert (cards[name]["state"], cards[name]["installed"]) == ("unavailable", False)
    assert "NVIDIA_LICENSE_ACCEPTED=yes" in cards["vsr"]["note"]
    assert cards["span"]["state"] == "ready"
    with context.sessions.begin() as session:
        kept = state.workers(session)[0].lacks
        state.save_lacks(session, "gpu0", kept | {"x2plus": "left out"})
    refused = client.post("/api/engines/x2plus/download")
    assert refused.status_code == 409
    assert "cannot run here" in refused.text
    with context.sessions.begin() as session:
        state.save_lacks(session, "gpu0", kept)
    # A second card whose worker has them can still take such work.
    second = on_card(context, 2)
    heartbeat.beat(second)
    with context.sessions.begin() as session:
        state.save_lacks(session, "gpu2", {})
    cards = {e["id"]: e for e in client.get("/api/engines").json()}
    assert cards["vsr"]["state"] == "built-in"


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
        assert jobs_repo.claim_next(session, "gpu0", 0, utcnow())
        assert state.claim_task(session, "smoke", "gpu0", utcnow())
    queue.sent.clear()
    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("next_job", 0)]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"
    assert client.get("/api/system/smoke").json()["status"] == "failed"
