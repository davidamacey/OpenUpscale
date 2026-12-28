"""Upscale jobs: a cancelled job leaves no published file."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from uuid import UUID

import pytest
from app.worker import lease, process, upscale
from conftest import job_body, queue_videos


def submit(client, path: str = "Show/one.mkv", **choices) -> dict:
    (job,) = queue_videos(client, path, **choices)
    return job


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
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done", done["log"]
    assert done["output"] == "tv/Show/one.1080p.lanczos.mkv"
    assert published(context) == [context.settings.output_dir / done["output"]]


def test_failed_job_publishes_nothing(client, fake):
    context, repo = fake
    (repo / "fail").touch()
    job = submit(client)
    upscale.run_next(context)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "failed"
    assert published(context) == []


@pytest.mark.parametrize(
    ("said", "note"),
    [
        (
            "WARNING: 2 damaged packets were left out",
            "the source is damaged: 2 damaged packets were left out",
        ),
        ("note: 10 of 15000 pictures are missing", "10 of 15000 pictures are missing"),
    ],
)
def test_a_finished_job_says_what_its_damaged_source_cost(client, fake, said, note):
    context, repo = fake
    script = repo / "openupscale.sh"
    script.write_text(f"{script.read_text()}echo '{said}' >&2\n")
    job = submit(client)
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert (done["status"], done["note"]) == ("done", note)


def test_a_video_that_is_big_enough_says_so(client, context):
    source = context.settings.media_roots()["tv"] / "Show" / "one.mkv"
    big = source.with_name("big.mkv")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", source, "-vf", "scale=1920:1080", "-frames:v", "2", big],
        check=True,
    )
    job = submit(client, "Show/big.mkv")
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert (done["status"], done["note"]) == ("failed", upscale.BIG_ALREADY)
    assert published(context) == []


def test_cancelling_a_running_job_stops_it_and_publishes_nothing(client, fake, monkeypatch):
    context, repo = fake
    monkeypatch.setattr(lease, "RENEW_EVERY_S", 0.1)
    monkeypatch.setattr(process, "KILL_GRACE_S", 2)
    (repo / "hang").touch()
    job = submit(client)
    worker = threading.Thread(target=upscale.run_next, args=(context,))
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
    upscale.run_next(context)
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "cancelled"
    assert published(context) == []


def test_a_cancelled_queued_job_never_runs(client, fake):
    context, _ = fake
    job = submit(client)
    client.post(f"/api/jobs/{job['id']}/cancel")
    upscale.run_next(context)
    assert published(context) == []
    assert client.post(f"/api/jobs/{job['id']}/cancel").status_code == 200


def test_the_same_video_is_not_queued_twice_and_stems_do_not_collide(client, queue, settings):
    show = settings.media_dir / "tv/Show"
    os.link(show / "one.mkv", show / "one.mp4")
    submit(client)
    queue.empty = False
    again = client.post("/api/jobs", json=job_body("Show/one.mkv")).json()
    assert (again["batch"], again["already"]) == (None, 1)
    assert queue.sent == [("next_job", 0)]
    assert len(queue_videos(client, "Show")) == 2
    every = client.get("/api/jobs").json()["items"]
    with client.app.state.sessions() as session:
        from app.repositories import jobs as repo

        targets = {repo.get(session, UUID(job["id"])).target for job in every}
    assert "tv/Show/one.mkv.1080p.lanczos.mkv" in targets
    assert "tv/Show/one.mp4.1080p.lanczos.mkv" in targets
    assert "tv/Show/two.1080p.lanczos.mkv" in targets


def test_another_motion_setting_is_another_file(client, fake):
    context, _ = fake
    first = submit(client)
    upscale.run_next(context)
    second = submit(client, motion="bob")
    assert (second["id"] != first["id"], second["motion"]) == (True, "bob")
    upscale.run_next(context)
    done = client.get(f"/api/jobs/{second['id']}").json()
    assert (done["status"], done["output"]) == ("done", "tv/Show/one.1080p.lanczos.bob.mkv")
    assert "skip" not in done["log"]
    assert len(published(context)) == 2


def test_an_engine_that_prints_nul_leaves_a_log_that_can_be_stored(tmp_path):
    done = process.run(["printf", r"before\0after"], timeout_s=10)
    assert (done.ok, done.log) == (True, "beforeafter")


def test_job_pages_go_newest_first(client):
    client.post("/api/jobs", json=job_body("Show"))
    first = client.get("/api/jobs", params={"limit": 1}).json()
    rest = client.get("/api/jobs", params={"limit": 5, "cursor": first["next_cursor"]}).json()
    assert [first["items"][0]["source"], rest["items"][0]["source"]] == [
        "tv/Show/two.mkv",
        "tv/Show/one.mkv",
    ]
    assert rest["next_cursor"] is None


# 244 bytes: a file may have it, but not the longer name of its upscale.
TOO_LONG = "\u6620" * 80 + ".mkv"


def test_a_name_too_long_for_its_upscale_is_left_out(client, context):
    show = context.settings.media_roots()["tv"] / "Show"
    (show / TOO_LONG).write_bytes((show / "one.mkv").read_bytes())
    plan = client.post("/api/jobs/plan", json=job_body("Show"))
    assert plan.status_code == 200, plan.text
    assert (plan.json()["new"], plan.json()["too_long"]) == (2, 1)
    queued = client.post("/api/jobs", json=job_body("Show")).json()
    assert (queued["batch"]["queued"], queued["too_long"]) == (2, 1)
    alone = client.post("/api/jobs", json=job_body(f"Show/{TOO_LONG}")).json()
    assert (alone["batch"], alone["too_long"]) == (None, 1)


@pytest.mark.parametrize(("over", "left_out"), [(0, 0), (1, 1)])
def test_the_longest_name_that_fits_keeps_room_for_a_number(client, context, over, left_out):
    show = context.settings.media_roots()["tv"] / "Show"
    ending = ".1080p.lanczos (99).mkv"
    name = "a" * (255 - len(ending) + over) + ".mkv"
    (show / name).write_bytes((show / "one.mkv").read_bytes())
    plan = client.post("/api/jobs/plan", json=job_body(f"Show/{name}")).json()
    assert (plan["new"], plan["too_long"]) == (1 - left_out, left_out)
