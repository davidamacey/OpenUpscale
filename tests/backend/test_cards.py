"""More than one graphics card: a worker each, work only on a card that has room, and choosing between them."""

from __future__ import annotations

import threading
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.models import Job, Output, Round, TaskRun, WorkerState, utcnow
from app.repositories import jobs as repo
from app.repositories import rounds as rounds_repo
from app.worker import (
    admission,
    cleanup,
    excerpts,
    heartbeat,
    process,
    recover,
    render,
    tasks,
    upscale,
)
from conftest import gpu, job_body, on_card, outputs_of, queue_videos
from sqlalchemy import select, update
from test_worker_render import stored_round

FULL_MB = 46000


def report(monkeypatch, used_mb: int) -> None:
    """What nvidia-smi says from now on."""
    line = ", ".join(str(value) for value in gpu(used_mb).values())
    monkeypatch.setattr(heartbeat, "QUERY", ["echo", line])


def shown(client, job: dict) -> dict:
    return client.get(f"/api/jobs/{job['id']}").json()


def card(client, index: int = 0) -> dict:
    return next(g for g in client.get("/api/system").json()["gpus"] if g["index"] == index)


class Control:
    """Stands in for app.control: the queues that each worker takes from."""

    def __init__(self) -> None:
        self.taken: dict[str, set[str]] = {}

    def add_consumer(self, queue: str, destination: list[str]) -> None:
        self.taken.setdefault(destination[0], set()).add(queue)

    def cancel_consumer(self, queue: str, destination: list[str]) -> None:
        self.taken.setdefault(destination[0], set()).discard(queue)


@pytest.fixture
def control(context, monkeypatch) -> Control:
    """Celery's control and the context of the tasks."""
    made = Control()
    monkeypatch.setattr(tasks, "app", SimpleNamespace(control=made))
    monkeypatch.setattr(tasks, "context", lambda: context)
    monkeypatch.setattr(tasks, "_wake", lambda: None)
    monkeypatch.setattr(
        tasks, "current_task", SimpleNamespace(request=SimpleNamespace(hostname="gpu0@here"))
    )
    return made


def test_two_cards_work_on_two_files_at_once(client, fake):
    context, _ = fake
    jobs = queue_videos(client, "Show")
    both, first = threading.Barrier(2), threading.Event()
    real = process.run

    def run(command, **options):
        # Neither gets on before the other has started.
        first.set()
        both.wait(30)
        return real(command, **options)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(process, "run", run)
        workers = [
            threading.Thread(target=upscale.run_next, args=(one,))
            for one in (context, on_card(context, 2))
        ]
        for worker in workers:
            worker.start()
            # SQLite cannot skip a locked row. That two claims at once differ is tested in tests/db.
            assert first.wait(30)
        for worker in workers:
            worker.join(60)
    assert [shown(client, job)["status"] for job in jobs] == ["done", "done"]


def test_a_job_says_which_card_works_on_it(client, context):
    first, second = queue_videos(client, "Show")
    with context.sessions.begin() as session:
        repo.claim_next(session, "gpu2", 2, utcnow())
    assert (shown(client, first)["runs_on"], shown(client, second)["runs_on"]) == (2, None)


def test_a_restarted_worker_leaves_what_another_one_does(client, context, queue):
    other = on_card(context, 2)
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    mine, theirs = outputs_of(context, round_id)
    recent = utcnow() - timedelta(seconds=30)
    with context.sessions.begin() as session:
        assert rounds_repo.claim_output(session, mine, context.worker, recent)
        assert rounds_repo.claim_output(session, theirs, other.worker, recent)
        session.add(TaskRun(kind="smoke", status="running", worker="gpu2", heartbeat_at=recent))
    queue.empty = False
    recover.gpu(context, queue, utcnow())
    with context.sessions() as session:
        states = dict(session.execute(select(Output.public_id, Output.status)).all())
    assert states == {mine: "queued", theirs: "running"}
    assert client.get("/api/system/smoke").json()["status"] == "running"
    assert queue.sent == [("render_output", mine)]


def test_what_a_dead_worker_left_is_taken_over_when_its_lease_has_run_out(client, context, queue):
    round_id = stored_round(context, "progressive", ["lanczos"])
    (output,) = outputs_of(context, round_id)
    with context.sessions.begin() as session:
        long_ago = utcnow() - timedelta(minutes=3)
        assert rounds_repo.claim_output(session, output, "gpu2", long_ago)
    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("render_output", output)]


def test_a_round_is_made_on_two_cards_from_one_excerpt(context, monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    cuts, both = [], threading.Barrier(2)
    cut, engine = excerpts.cut_excerpt, excerpts.render_engine

    def counted(*args):
        cuts.append(1)
        return cut(*args)

    def together(*args, **options):
        both.wait(60)
        return engine(*args, **options)

    monkeypatch.setattr(render, "WAIT_S", 0.05)
    monkeypatch.setattr(excerpts, "cut_excerpt", counted)
    monkeypatch.setattr(excerpts, "render_engine", together)
    workers = [
        threading.Thread(target=render.render_output, args=(worker, output))
        for worker, output in zip(
            (context, on_card(context, 2)), outputs_of(context, round_id), strict=True
        )
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(120)
    with context.sessions() as session:
        round_ = rounds_repo.get(session, round_id)
    assert (round_.status, len(cuts)) == ("ready", 1)
    assert {output.worker for output in round_.clips[0].outputs} == {"gpu0", "gpu2"}


def test_a_full_card_takes_nothing_and_says_why(client, fake, control, monkeypatch):
    context, _ = fake
    monkeypatch.setattr(tasks, "context", lambda: context)
    (job,) = queue_videos(client)
    report(monkeypatch, FULL_MB)
    tasks.next_job()
    assert shown(client, job)["status"] == "queued"
    assert control.taken["gpu0@here"] == set()
    hold = client.get("/api/queue").json()["hold"]
    assert hold == ("waiting for memory on card 0: 3.1 GB are free, and work starts from 5 GB")
    report(monkeypatch, 100)
    tasks.next_job()
    assert shown(client, job)["status"] == "done"
    assert client.get("/api/queue").json()["hold"] is None


def test_a_card_that_does_not_answer_takes_nothing(client, context, control, monkeypatch):
    (job,) = queue_videos(client)
    monkeypatch.setattr(heartbeat, "QUERY", ["false"])
    tasks.next_job()
    assert shown(client, job)["status"] == "queued"
    found = card(client)
    assert found["hold"] == (
        "card 0 does not answer: run nvidia-smi on this machine; if it works there, "
        "`./openupscale.sh stop` and `start`"
    )
    assert found["name"] == "NVIDIA RTX A6000", "what it said last is still known"


def test_one_full_card_does_not_hold_the_queue(client, context, monkeypatch):
    other = on_card(context, 2)
    report(monkeypatch, FULL_MB)
    heartbeat.beat(context)
    assert client.get("/api/queue").json()["hold"] is None
    heartbeat.beat(other)
    hold = client.get("/api/queue").json()["hold"]
    assert ("card 0" in hold, "card 2" in hold) == (True, True)


def test_a_worker_takes_messages_again_when_its_card_has_room(context, control, monkeypatch):
    report(monkeypatch, FULL_MB)
    admission.look(tasks.app, context, "gpu0@here")
    assert control.taken["gpu0@here"] == set()
    report(monkeypatch, 100)
    admission.look(tasks.app, context, "gpu0@here")
    assert control.taken["gpu0@here"] == {"gpu", "gpu0"}


def test_the_memory_of_its_own_work_does_not_stop_a_card(client, context, control, monkeypatch):
    with admission.admitted(context) as may:
        assert may
        assert card(client)["busy"] is True
        report(monkeypatch, FULL_MB)
        admission.look(tasks.app, context, "gpu0@here")
        assert control.taken["gpu0@here"] == {"gpu", "gpu0"}
        assert (card(client)["busy"], card(client)["hold"]) == (True, None)
    report(monkeypatch, 100)
    admission.look(tasks.app, context, "gpu0@here")
    assert card(client)["busy"] is False


def test_a_card_that_is_switched_off_finishes_its_file(client, fake, control, monkeypatch):
    context, _ = fake
    monkeypatch.setattr(tasks, "context", lambda: context)
    first, second = queue_videos(client, "Show")
    real = process.run

    def run(command, **options):
        answer = client.put("/api/system/gpus/0", json={"enabled": False})
        assert (answer.status_code, answer.json()["enabled"]) == (200, False)
        return real(command, **options)

    with monkeypatch.context() as patch:
        patch.setattr(process, "run", run)
        tasks.next_job()
    tasks.next_job()
    assert [shown(client, job)["status"] for job in (first, second)] == ["done", "queued"]
    assert card(client)["hold"] == "card 0 is switched off"


def test_a_card_that_is_switched_on_again_is_woken_and_stays_off_until_then(client, context, queue):
    queue_videos(client)
    client.put("/api/system/gpus/0", json={"enabled": False})
    heartbeat.beat(context)
    assert card(client)["enabled"] is False, "a heartbeat does not switch it on"
    queue.sent.clear()
    assert client.put("/api/system/gpus/0", json={"enabled": True}).json()["hold"] is None
    assert queue.sent == [("next_job", 0)]
    assert client.put("/api/system/gpus/7", json={"enabled": True}).status_code == 404


def test_every_card_is_woken_for_new_jobs(client, context, queue):
    on_card(context, 2)
    queue_videos(client)
    assert queue.sent == [("next_job", 0), ("next_job", 2)]


def test_a_job_for_one_card_is_left_by_the_others(client, fake):
    context, _ = fake
    other = on_card(context, 2)
    (tied,) = queue_videos(client, "Show/one.mkv", card=2)
    (free,) = queue_videos(client, "Show/two.mkv")
    assert (tied["card"], tied["waits_for"], free["card"]) == (2, None, None)
    assert upscale.run_next(context) is True
    assert upscale.run_next(context) is False
    assert [shown(client, job)["status"] for job in (tied, free)] == ["queued", "done"]
    assert upscale.run_next(other) is True
    assert shown(client, tied)["status"] == "done"


def test_a_job_explains_what_is_wrong_with_its_card(client, context, monkeypatch):
    other = on_card(context, 2)
    (job,) = queue_videos(client, card=2)
    report(monkeypatch, FULL_MB)
    heartbeat.beat(other)
    assert "waiting for memory on card 2" in shown(client, job)["waits_for"]
    with context.sessions.begin() as session:
        gone = utcnow() - timedelta(minutes=5)
        session.execute(update(WorkerState).where(WorkerState.name == "gpu2").values(seen_at=gone))
    assert "card 2 is not running" in shown(client, job)["waits_for"]
    assert card(client, 2)["online"] is False


def test_a_job_for_a_card_that_is_not_there_is_refused(client):
    answer = client.post("/api/jobs", json=job_body("Show/one.mkv", card=7))
    assert (answer.status_code, answer.json()["detail"]) == (400, "there is no card 7")


def test_a_card_that_was_taken_out_is_forgotten_after_a_week(client, context):
    on_card(context, 2)
    with context.sessions.begin() as session:
        session.execute(
            update(WorkerState)
            .where(WorkerState.name == "gpu2")
            .values(seen_at=utcnow() - timedelta(days=8))
        )
    assert [g["index"] for g in client.get("/api/system").json()["gpus"]] == [0]


def test_only_one_worker_cleans_up(context):
    cleaned = []

    def clean_up(worker, now) -> None:
        recover.clean_if_due(
            worker, now, recover.CLEAN, worker.worker, lambda *_: cleaned.append(1)
        )

    for worker in (context, on_card(context, 2)):
        clean_up(worker, utcnow())
    assert len(cleaned) == 1
    clean_up(context, utcnow() + timedelta(hours=2))
    assert len(cleaned) == 2


def test_a_cancelled_round_keeps_its_files_while_a_card_still_works_on_it(context):
    round_id = stored_round(context, "progressive", ["lanczos"])
    (output,) = outputs_of(context, round_id)
    folder = context.settings.work_dir / "rounds" / str(round_id)
    folder.mkdir(parents=True)
    with context.sessions.begin() as session:
        assert rounds_repo.claim_output(session, output, "gpu2", utcnow())
        session.execute(update(Round).values(status="cancelled"))
    cleanup.clean(context, utcnow())
    assert folder.exists()
    cleanup.clean(context, utcnow() + timedelta(minutes=5))
    assert not folder.exists()


def test_the_time_left_is_shared_by_the_cards(client, context):
    one, _ = queue_videos(client, "Show")
    began = utcnow()
    with context.sessions.begin() as session:
        session.execute(
            update(Job)
            .where(Job.public_id == UUID(one["id"]))
            .values(
                status="done",
                output_bytes=5,
                started_at=began,
                finished_at=began + timedelta(minutes=10),
            )
        )
    assert client.get("/api/queue").json()["waiting_s"] == 600
    on_card(context, 2)
    assert client.get("/api/queue").json()["waiting_s"] == 300


def test_a_message_for_work_that_is_gone_is_ignored(context, monkeypatch):
    cuts = []
    monkeypatch.setattr(excerpts, "cut_excerpt", lambda *_: cuts.append(1))
    render.render_output(context, uuid4())
    assert cuts == []
