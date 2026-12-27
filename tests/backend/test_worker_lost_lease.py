"""A worker that stalled until another one took its work over: it stops, and changes nothing any more."""

from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from app.models import Job, Output, Preview, Round, utcnow
from app.repositories import grades, jobs
from app.repositories import previews as previews_repo
from app.repositories import rounds as rounds_repo
from app.worker import excerpts, grade, lease, previews, process, recover, render, upscale
from conftest import on_card, outputs_of
from sqlalchemy import select, update
from test_previews import ask
from test_worker_grade import stored_round as round_to_grade
from test_worker_jobs import submit
from test_worker_render import stored_round


@pytest.fixture(autouse=True)
def asks_every_time(monkeypatch):
    monkeypatch.setattr(lease, "RENEW_EVERY_S", 0)


@pytest.fixture
def other(context, queue):
    """The worker of another card. other.takes(table, claim) runs out the lease of the first, and claims."""
    made = on_card(context, 1)

    def takes(table, claim) -> None:
        with context.sessions.begin() as session:
            session.execute(update(table).values(heartbeat_at=utcnow() - timedelta(minutes=3)))
        recover.gpu(made, queue, utcnow() - timedelta(minutes=2))
        with context.sessions.begin() as session:
            assert claim(session)

    object.__setattr__(made, "takes", takes)
    return made


def only(context, table):
    with context.sessions() as session:
        return session.scalars(select(table)).one()


def test_a_job_that_was_taken_over_is_left_alone(client, fake, other, monkeypatch):
    context, _ = fake
    submit(client)
    stopped = []

    def run(command, *, should_stop, on_log, **_):
        assert should_stop() is False
        other.takes(Job, lambda s: jobs.claim_next(s, other.worker, other.card, utcnow()))
        stopped.append(should_stop())
        on_log("upscaling with the first worker")
        return process.Done(1, "error: the first worker failed")

    monkeypatch.setattr(process, "run", run)
    assert upscale.run_next(context)
    job = only(context, Job)
    assert stopped == [True]
    assert (job.status, job.worker, job.log, job.note) == ("running", other.worker, "", None)
    assert job.heartbeat_at is not None


def test_a_job_that_waits_again_is_left_alone(client, fake, queue, monkeypatch):
    context, _ = fake
    submit(client)

    def run(command, *, should_stop, on_log, **_):
        with context.sessions.begin() as session:
            session.execute(update(Job).values(status="queued", heartbeat_at=None))
        assert should_stop() is True
        on_log("upscaling with the first worker")
        return process.Done(1, "error: stopped", stopped=True)

    monkeypatch.setattr(process, "run", run)
    upscale.run_next(context)
    job = only(context, Job)
    assert (job.status, job.log, job.note, job.stage) == ("queued", "", None, None)


def test_a_cancelled_job_tried_again_on_another_card_keeps_its_folder(
    client, fake, other, monkeypatch
):
    """The second worker starts between the moment the first lets go of the job and the end of its clean-up."""
    context, _ = fake
    other = type(other)(
        other.settings.model_copy(update={"repo_root": context.settings.repo_root}), other.sessions
    )
    job = submit(client)
    started, released = threading.Event(), threading.Event()
    seen, threads = [], []

    def run(command, **_):
        folder = Path(command[command.index("-o") + 1])
        if not threads:
            client.post(f"/api/jobs/{job['id']}/cancel")
            return process.Done(143, "", stopped=True)
        made = folder / "one.1080p.mkv"
        made.write_text("half")
        started.set()
        released.wait(20)
        seen.append(made.is_file())
        return process.Done(0, "done")

    close = upscale._close

    def close_then_retry(*args, **options):
        close(*args, **options)
        if not threads:
            assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 200
            threads.append(threading.Thread(target=upscale.run_next, args=(other,)))
            threads[0].start()
            assert started.wait(20)

    monkeypatch.setattr(process, "run", run)
    monkeypatch.setattr(upscale, "_close", close_then_retry)
    upscale.run_next(context)
    released.set()
    threads[0].join(20)
    assert seen == [True]
    done = only(context, Job)
    assert (done.status, done.worker) == ("done", other.worker)
    assert not any((context.settings.output_dir / ".staging").iterdir())


def test_a_version_that_was_taken_over_is_left_alone(context, other, monkeypatch):
    round_id = stored_round(context, "progressive", ["lanczos"])
    (output,) = outputs_of(context, round_id)
    stopped = []

    def engine(own, *_):
        assert own.should_stop() is False
        other.takes(Output, lambda s: rounds_repo.claim_output(s, output, other.worker, utcnow()))
        stopped.append(own.should_stop())
        raise excerpts.RenderError("the first worker failed")

    monkeypatch.setattr(excerpts, "render_engine", engine)
    render.render_output(context, output)
    row, round_ = only(context, Output), only(context, Round)
    assert stopped == [True]
    assert (row.status, row.worker) == ("running", other.worker)
    assert (round_.status, round_.error) == ("rendering", None)


def test_a_grade_that_was_taken_over_is_left_alone(context, other, monkeypatch):
    round_id = round_to_grade(context, ["lanczos"], status="ready", grade_status="queued")
    stopped = []

    def graded(own, _round):
        assert own.should_stop() is False
        other.takes(Round, lambda s: grades.claim(s, round_id, other.worker, utcnow()))
        stopped.append(own.should_stop())
        return []

    monkeypatch.setattr(grade, "_grade", graded)
    grade.grade_round(context, round_id)
    row = only(context, Round)
    assert stopped == [True]
    assert (row.grade_status, row.worker) == ("running", other.worker)


def test_a_preview_that_was_taken_over_is_left_alone(client, context, other, monkeypatch):
    preview_id = UUID(ask(client).json()["id"])
    stopped, files = [], []

    def make(own, preview, folder):
        assert own.should_stop() is False
        other.takes(Preview, lambda s: previews_repo.claim(s, preview_id, other.worker, utcnow()))
        files.append(folder / "of-the-other")
        files[0].mkdir()
        stopped.append(own.should_stop())
        previews._note(own, preview.outputs[0], status="failed", note="the first worker failed")
        raise excerpts.RenderError("the first worker failed")

    monkeypatch.setattr(previews, "_make", make)
    previews.make(context, preview_id)
    with context.sessions() as session:
        row = previews_repo.get(session, preview_id)
        states = {output.status for output in row.outputs}
    assert stopped == [True]
    assert (row.status, row.worker, row.note) == ("running", other.worker, None)
    assert "failed" not in states
    assert files[0].is_dir()
