"""A database that goes away, and work that nobody is doing any more: nothing stays "running" for ever."""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.models import Job, Round, utcnow
from app.repositories import jobs, state
from app.repositories import rounds as rounds_repo
from app.services.dispatch import GPU_QUEUE, CeleryDispatcher
from app.worker import grade, maintenance, process, recover, render, upscale
from app.worker.celery_app import make_celery
from sqlalchemy import select, update
from test_worker_jobs import published, submit
from test_worker_render import stored_round

STALE = utcnow() - timedelta(minutes=10)


def status_of(context, job_id: str) -> str:
    with context.sessions() as session:
        return session.scalar(select(Job.status).where(Job.public_id == UUID(job_id)))


def round_of(context, round_id: UUID) -> Round:
    with context.sessions() as session:
        return rounds_repo.get(session, round_id)


def set_heartbeat(context, table, moment) -> None:
    with context.sessions.begin() as session:
        session.execute(update(table).values(heartbeat_at=moment))


def test_a_job_survives_an_outage_while_the_engine_runs_and_when_it_ends(
    client,
    fake,
    shaky,
    monkeypatch,
):
    context, _ = fake
    job = submit(client)
    real = process.run

    def run(command, **options):
        # Down before the first question whether to stop, and still down when the engine is ready.
        shaky.sessions.for_seconds(3)
        assert options["should_stop"]() is False
        options["on_log"]("half way")
        return real(command, **options)

    monkeypatch.setattr(process, "run", run)
    upscale.run_job(type(context)(context.settings, shaky.sessions), UUID(job["id"]))
    assert status_of(context, job["id"]) == "done"
    assert len(published(context)) == 1


def test_a_job_whose_commit_was_lost_after_the_file_was_moved_is_still_done(client, fake, shaky):
    context, _ = fake
    job = submit(client)
    with context.sessions.begin() as session:
        assert jobs.claim(session, UUID(job["id"]), utcnow())
        row = jobs.get(session, UUID(job["id"]))
    made = context.settings.output_dir / "made.mkv"
    made.write_text("x")
    final = context.settings.output_dir / "final.mkv"
    real, failures = shaky.sessions._sessions.begin, []

    class LostCommit:
        def __enter__(self):
            self.inner = real()
            return self.inner.__enter__()

        def __exit__(self, *_):
            lost = shaky.sessions
            lost.down = True
            try:
                lost._check()
            except Exception as error:
                self.inner.__exit__(type(error), error, None)
                raise
            finally:
                lost.down = False

    def begin():
        failures.append(1)
        return LostCommit() if len(failures) == 1 else real()

    shaky.sessions.begin = begin
    upscale._close(shaky, row, "done", "", made, final)
    assert len(failures) == 2
    assert status_of(context, job["id"]) == "done"
    assert final.is_file()


def test_a_round_survives_an_outage_while_an_engine_runs(shaky, monkeypatch):
    round_id = stored_round(shaky, "progressive", ["lanczos", "lanczos"])
    asked = []

    def engine(*_):
        asked.append(1)
        shaky.sessions.for_seconds(1.5)
        raise render.RenderError("boom")

    monkeypatch.setattr(render, "render_engine", engine)
    render.render_round(shaky, round_id)
    assert len(asked) == 2
    assert round_of(shaky, round_id).status == "failed"


def test_a_background_action_survives_an_outage(client, shaky, monkeypatch):
    client.post("/api/engines/download")
    real = process.run

    def run(_command, **options):
        shaky.sessions.for_seconds(1.5)
        options["on_log"]("half way")
        return real(["echo", "ok"], **options)

    monkeypatch.setattr(process, "run", run)
    maintenance.download(shaky)
    assert client.get("/api/engines/download").json() == {"status": "done", "log": "ok\n"}


def test_a_defect_fails_the_round_once_instead_of_for_ever(context, monkeypatch):
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    monkeypatch.setattr(render, "render_engine", lambda *_: [].pop())
    with pytest.raises(IndexError):
        render.render_round(context, round_id)
    assert round_of(context, round_id).status == "failed"


def test_without_a_database_grading_goes_on(shaky):
    shaky.sessions.down = True
    assert grade._round_waits(shaky) is False


def test_the_sweep_queues_what_nobody_works_on_and_leaves_the_rest(client, context, queue):
    lost, alive = submit(client), submit(client, "Show/two.mkv")
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    with context.sessions.begin() as session:
        for job in (lost, alive):
            assert jobs.claim(session, UUID(job["id"]), utcnow())
        session.execute(
            update(Job).where(Job.public_id == UUID(lost["id"])).values(heartbeat_at=STALE)
        )
        assert rounds_repo.claim(session, round_id, STALE)
        output = rounds_repo.get(session, round_id).clips[0].outputs[0]
        assert rounds_repo.claim_output(session, output.id)
    queue.sent.clear()
    queue.empty = False
    recover.gpu(context, queue, utcnow() - timedelta(minutes=2))
    assert queue.sent == [("render_round", round_id), ("upscale_job", UUID(lost["id"]))]
    assert [status_of(context, job["id"]) for job in (lost, alive)] == ["queued", "running"]
    assert {o.status for o in round_of(context, round_id).clips[0].outputs} == {"queued"}


def test_a_message_that_was_lost_is_sent_again_only_when_the_queue_is_empty(client, context, queue):
    job = submit(client)
    client.post("/api/system/smoke")
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    queue.sent.clear()
    queue.empty = False
    recover.gpu(context, queue, utcnow())
    assert queue.sent == []
    queue.empty = True
    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("render_round", round_id), ("upscale_job", UUID(job["id"])), ("smoke",)]


def test_recovery_is_tried_until_the_database_answers(client, shaky, queue, monkeypatch):
    monkeypatch.setattr(recover, "RETRY_S", 0.1)
    job = submit(client)
    with shaky.sessions.begin() as session:
        assert jobs.claim(session, UUID(job["id"]), STALE)
    queue.sent.clear()
    shaky.sessions.for_seconds(1)
    stop = threading.Event()
    args = (shaky, queue, recover.gpu, utcnow(), stop)
    worker = threading.Thread(target=recover.run, args=args)
    worker.start()
    deadline = time.monotonic() + 20
    while not queue.sent and time.monotonic() < deadline:
        time.sleep(0.05)
    stop.set()
    worker.join(20)
    assert queue.sent == [("upscale_job", UUID(job["id"]))]


def test_only_old_heartbeats_are_stale_and_none_of_this_worker_right_after_an_outage():
    now = utcnow()
    started = now - timedelta(hours=1)
    assert recover.stale_before(now, now, None) == now
    assert recover.stale_before(now, started, None) == now - timedelta(minutes=2)
    assert recover.stale_before(now, started, now - timedelta(seconds=30)) == started
    assert recover.stale_before(now, started, now - timedelta(minutes=5)) > started


def test_running_work_renews_its_heartbeat(client, fake, monkeypatch):
    context, _ = fake
    job = submit(client)
    seen = []

    def run(_command, **options):
        set_heartbeat(context, Job, STALE)
        assert options["should_stop"]() is False
        with context.sessions() as session:
            seen.append(session.scalar(select(Job.heartbeat_at)))
        return process.Done(1, "")

    monkeypatch.setattr(process, "run", run)
    upscale.run_job(context, UUID(job["id"]))
    assert seen[0].replace(tzinfo=None) > STALE.replace(tzinfo=None)


def test_a_smoke_test_that_lost_its_worker_can_be_started_again(client, context, queue):
    client.post("/api/system/smoke")
    with context.sessions.begin() as session:
        assert state.claim_task(session, "smoke", STALE)
    recover.gpu(context, queue, utcnow())
    assert client.get("/api/system/smoke").json()["status"] == "failed"
    assert client.post("/api/system/smoke").json()["status"] == "queued"


def test_the_queue_says_whether_it_is_empty():
    dispatcher = CeleryDispatcher(make_celery("memory://"))
    assert dispatcher.is_empty(GPU_QUEUE)
    dispatcher.upscale_job(uuid4())
    assert not dispatcher.is_empty(GPU_QUEUE)
