"""The queue: its order, what holds it, batches, progress, and trying again."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.models import Batch, Job, utcnow
from app.repositories import jobs as repo
from app.repositories import state
from app.services import media
from app.services.errors import Unavailable
from app.worker import process, progress, recover, upscale
from conftest import job_body, queue_videos
from sqlalchemy import update
from sqlalchemy.dialects import postgresql
from test_worker_render import stored_round

LINE = "frame 251 of 90000 (0%), 25.0 fps, 0:59:50 left"


def change(context, job: dict, **values) -> None:
    with context.sessions.begin() as session:
        session.execute(update(Job).where(Job.public_id == UUID(job["id"])).values(**values))


def prefer(context, **values) -> None:
    with context.sessions.begin() as session:
        for name, value in values.items():
            setattr(state.preferences(session), name, value)


def shown(client, job: dict) -> dict:
    return client.get(f"/api/jobs/{job['id']}").json()


def sources(client, **params) -> list[str]:
    return [j["source"][8:] for j in client.get("/api/jobs", params=params).json()["items"]]


def test_the_order_is_the_oldest_first_and_a_job_can_go_to_the_top(client, fake):
    context, _ = fake
    one, two = queue_videos(client, "Show")
    assert sources(client, view="waiting") == ["one.mkv", "two.mkv"]
    moved = client.post(f"/api/jobs/{two['id']}/move", json={"to": "top"})
    assert moved.status_code == 200
    first = client.get("/api/jobs", params={"view": "waiting", "limit": 1}).json()
    assert first["items"][0]["id"] == two["id"]
    assert sources(client, view="waiting", cursor=first["next_cursor"]) == ["one.mkv"]
    assert upscale.run_next(context)
    assert (shown(client, two)["status"], shown(client, one)["status"]) == ("done", "queued")
    assert client.post(f"/api/jobs/{two['id']}/move", json={"to": "top"}).status_code == 409
    assert client.post(f"/api/jobs/{uuid4()}/move", json={"to": "top"}).status_code == 404
    assert (sources(client, view="finished"), sources(client, view="now")) == (["two.mkv"], [])


def test_two_workers_skip_what_the_other_has_locked():
    query = str(repo.claim_next_query(0).compile(dialect=postgresql.dialect()))
    assert query.endswith("FOR UPDATE SKIP LOCKED")


def test_pausing_keeps_the_next_job_and_survives_a_restart(client, fake, queue):
    context, _ = fake
    (job, _) = queue_videos(client, "Show")
    paused = client.put("/api/queue", json={"paused": True}).json()
    assert (paused["paused"], paused["hold"], paused["waiting"]) == (True, "the queue is paused", 2)
    assert upscale.run_next(context) is False
    recover.gpu(context, queue, utcnow())
    assert client.get("/api/queue").json()["paused"] is True
    assert shown(client, job)["status"] == "queued"
    queue.sent.clear()
    assert client.put("/api/queue", json={"paused": False}).json()["hold"] is None
    assert queue.sent == [("next_job", 0)]
    assert upscale.run_next(context) is True


def test_a_job_waits_for_space(client, fake):
    context, _ = fake
    queue_videos(client)
    prefer(context, min_free_disk_gb=10**9)
    assert "waiting for space" in client.get("/api/queue").json()["hold"]
    assert upscale.run_next(context) is False
    prefer(context, min_free_disk_gb=0)
    assert upscale.run_next(context) is True


@pytest.mark.parametrize("gone", ["emptied", "missing"])
def test_the_queue_waits_for_a_media_folder_that_is_away(client, fake, gone):
    context, _ = fake
    one, two = queue_videos(client, "Show")
    folder = context.settings.media_dir / "tv"
    away = folder.rename(folder.with_name("away"))
    if gone == "emptied":
        folder.mkdir()
    assert upscale.run_next(context) is False
    assert client.get("/api/queue").json()["hold"] == (
        "waiting for the media folder tv: it is empty or cannot be read. "
        "If the share is mounted, restart the app"
    )
    assert [shown(client, job)["status"] for job in (one, two)] == ["queued", "queued"]
    if gone == "emptied":
        folder.rmdir()
    away.rename(folder)
    assert client.get("/api/queue").json()["hold"] is None
    assert upscale.run_next(context) is True
    assert shown(client, one)["status"] == "done"


def test_a_job_that_keeps_stopping_the_worker_fails_at_the_third_time(client, fake, queue):
    context, _ = fake
    one, two = queue_videos(client, "Show")

    def die() -> None:
        """The machine goes down during the job, and the worker's next start finds it."""
        with context.sessions.begin() as session:
            assert repo.claim_next(session, context.worker, context.card, utcnow())
        recover.gpu(context, queue, utcnow() + timedelta(seconds=1))

    for _ in range(2):
        die()
        assert shown(client, one)["status"] == "queued"
    die()
    failed = shown(client, one)
    assert (failed["status"], failed["note"]) == (
        "failed",
        "the worker stopped 3 times during this video: see `./openupscale.sh logs worker`",
    )
    assert failed["finished_at"] is not None
    assert shown(client, two)["status"] == "queued"
    assert client.post(f"/api/jobs/{one['id']}/retry").status_code == 200
    die()
    assert shown(client, one)["status"] == "queued"


def test_one_deleted_video_fails_alone(client, fake):
    context, _ = fake
    one, two = queue_videos(client, "Show")
    (context.settings.media_dir / "tv/Show/one.mkv").unlink()
    assert upscale.run_next(context) is True
    assert upscale.run_next(context) is True
    assert [shown(client, job)["status"] for job in (one, two)] == ["failed", "done"]


def test_a_round_that_waits_goes_before_the_jobs(client, fake):
    context, _ = fake
    (job,) = queue_videos(client)
    stored_round(context, "progressive", ["lanczos", "lanczos"])
    assert upscale.run_next(context) is False
    assert shown(client, job)["status"] == "queued"


def test_a_batch_is_counted_and_cancelled_as_one(client, context):
    answer = client.post("/api/jobs", json=job_body("Show")).json()
    batch = answer["batch"]
    assert (batch["label"], batch["queued"], answer["already"]) == ("tv/Show", 2, 0)
    other = client.post("/api/jobs", json=job_body("Show/one.mkv", height=720)).json()["batch"]
    with context.sessions.begin() as session:
        repo.claim_next(session, "gpu0", 0, utcnow())
    listed = client.get("/api/batches", params={"active": True}).json()["items"]
    assert [(b["label"], b["queued"], b["running"]) for b in listed] == [
        ("tv/Show/one.mkv", 1, 0),
        ("tv/Show", 1, 1),
    ]
    done = client.post(f"/api/batches/{batch['id']}/cancel").json()
    assert (done["queued"], done["running"], done["cancelled"]) == (0, 0, 2)
    left = client.get("/api/batches", params={"active": True}).json()["items"]
    assert [b["id"] for b in left] == [other["id"]]
    first = client.get("/api/batches", params={"limit": 1}).json()
    rest = client.get("/api/batches", params={"cursor": first["next_cursor"]}).json()
    assert [b["id"] for b in first["items"] + rest["items"]] == [other["id"], batch["id"]]
    assert client.post(f"/api/batches/{uuid4()}/cancel").status_code == 404


def test_a_batch_with_no_jobs_is_not_listed_and_breaks_nothing(client, context):
    batch = client.post("/api/jobs", json=job_body("Show")).json()["batch"]
    empty = uuid4()
    with context.sessions.begin() as session:
        session.add(Batch(public_id=empty, label="left behind"))
    listed = client.get("/api/batches")
    assert listed.status_code == 200
    assert [b["id"] for b in listed.json()["items"]] == [batch["id"]]
    assert client.post(f"/api/batches/{empty}/cancel").status_code == 404


def test_a_failed_job_is_tried_again_with_its_settings(client, fake, queue):
    context, folder = fake
    (folder / "fail").touch()
    (job,) = queue_videos(client, output_settings={"quality": "best"})
    upscale.run_next(context)
    failed = shown(client, job)
    assert (failed["status"], failed["finished_at"] is not None) == ("failed", True)
    (folder / "fail").unlink()
    queue.sent.clear()
    again = client.post(f"/api/jobs/{job['id']}/retry").json()
    assert (again["status"], again["note"], again["log"], again["finished_at"]) == (
        "queued",
        None,
        "",
        None,
    )
    assert queue.sent == [("next_job", 0)]
    upscale.run_next(context)
    done = shown(client, job)
    assert (done["status"], done["output_settings"]["quality"]) == ("done", "best")
    assert done["output_bytes"] == len("half\n")
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 409


def test_a_cancelled_job_is_tried_again_once_the_worker_has_let_go(client, context):
    (job,) = queue_videos(client)
    with context.sessions.begin() as session:
        repo.claim_next(session, "gpu0", 0, utcnow())
    client.post(f"/api/jobs/{job['id']}/cancel")
    refused = client.post(f"/api/jobs/{job['id']}/retry")
    assert (refused.status_code, "still being stopped" in refused.json()["detail"]) == (409, True)
    # Its worker died: nobody will say that it has let go.
    change(context, job, heartbeat_at=utcnow() - timedelta(minutes=3))
    assert client.post(f"/api/jobs/{job['id']}/retry").json()["status"] == "queued"


def test_trying_again_is_refused_while_another_job_makes_the_file(client):
    (job,) = queue_videos(client)
    client.post(f"/api/jobs/{job['id']}/cancel")
    queue_videos(client)
    answer = client.post(f"/api/jobs/{job['id']}/retry")
    assert (answer.status_code, "the same file" in answer.json()["detail"]) == (409, True)


def test_a_restart_queues_only_what_is_its_own_or_long_abandoned(client, context, queue):
    mine, others = queue_videos(client, "Show")
    with context.sessions.begin() as session:
        repo.claim_next(session, "gpu0", 0, utcnow())
        repo.claim_next(session, "gpu2", 2, utcnow())
    recover.gpu(context, queue, utcnow() + timedelta(seconds=1))
    assert [shown(client, job)["status"] for job in (mine, others)] == ["queued", "running"]
    change(context, others, heartbeat_at=utcnow() - timedelta(minutes=3))
    recover.gpu(context, queue, utcnow())
    assert shown(client, others)["status"] == "queued"


def test_progress_is_stored_and_the_time_left_waits_until_it_settles(client, fake, monkeypatch):
    context, _ = fake
    (job,) = queue_videos(client)
    seen = []

    def run(_command, **options):
        options["on_log"](f"motion: ivtc\nupscaling one.mkv (span, 1440x1080)\n{LINE}")
        seen.append(shown(client, job)["progress"])
        change(context, job, started_at=utcnow() - timedelta(minutes=1))
        seen.append(shown(client, job)["progress"])
        return process.Done(1, "error: no")

    monkeypatch.setattr(process, "run", run)
    upscale.run_next(context)
    early = {"stage": "upscaling", "frames_done": 251, "frames_total": 90000, "fps": 25.0}
    assert seen == [{**early, "left_s": None}, {**early, "left_s": 3590}]
    assert shown(client, job)["progress"] is None


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        ("", ("preparing", None, None, None)),
        ("motion: bob", ("repairing", None, None, None)),
        ("motion: bob\nupscaling a.mkv (span, 2x2)", ("upscaling", None, None, None)),
        (LINE, ("upscaling", 251, 90000, 25.0)),
        ("frame 40, 8.0 fps", ("upscaling", 40, None, 8.0)),
        # Read while it was being written.
        (f"{LINE}\nframe 300 of 9", ("upscaling", 251, 90000, 25.0)),
        (f"{LINE}\nframe 300 of 90000 (0%), 2", ("upscaling", 251, 90000, 25.0)),
        (
            f"{LINE}\nframe=  120 fps= 60 q=20.0 size=  512kB time=00:00:04.80 bitrate=1 speed=2.4x",
            ("writing", 120, 90000, 60.0),
        ),
        (
            "upscaling a.mkv (lanczos, 2x2)\nframe=   12 fps=6.0 q=2.0 size= 5kB speed=1x",
            ("upscaling", 12, None, 6.0),
        ),
    ],
)
def test_progress_is_read_from_whole_lines_only(log, expected):
    assert progress.read(log) == progress.Progress(*expected)


def test_the_time_for_all_is_told_only_when_every_kind_of_job_was_measured(client, context):
    one, _ = queue_videos(client, "Show")
    assert client.get("/api/queue").json()["waiting_s"] is None
    began = utcnow()
    change(
        context, one, status="done", output_bytes=5, started_at=began,
        finished_at=began + timedelta(minutes=10),
    )  # fmt: skip
    assert client.get("/api/queue").json()["waiting_s"] == 600
    queue_videos(client, height=720)
    assert client.get("/api/queue").json()["waiting_s"] is None


def test_a_list_has_no_logs_and_a_job_has(client, fake):
    context, _ = fake
    (job,) = queue_videos(client)
    upscale.run_next(context)
    assert "log" not in client.get("/api/jobs").json()["items"][0]
    assert "log" in shown(client, job)


def test_too_many_videos_are_refused_and_jobs_wait_for_a_broker(client, monkeypatch, queue):
    monkeypatch.setattr(media, "MAX_FOLDER_JOBS", 1)
    refused = client.post("/api/jobs", json=job_body("Show"))
    assert (refused.status_code, "more than 1 videos" in refused.json()["detail"]) == (400, True)

    def away(_name):
        raise Unavailable("the job queue is not reachable, try again")

    monkeypatch.setattr(queue, "is_empty", away)
    (job,) = queue_videos(client)
    assert shown(client, job)["status"] == "queued"
