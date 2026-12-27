"""Cancelling a round, the reason a failed one gives, and what stays in the work folder."""

from __future__ import annotations

import os
import threading
import time
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.models import Job, Round, utcnow
from app.repositories import rounds as repo
from app.services.rounds import review_path
from app.worker import cleanup, excerpts, lease, process
from conftest import queue_videos, render_round
from sqlalchemy import update
from test_api_blind import assert_blind, make_ready, new_round, outputs, set_statuses
from test_worker_render import stored_round


def test_cancelling_stops_the_engine_and_the_round_stays_cancelled(client, context, monkeypatch):
    monkeypatch.setattr(lease, "RENEW_EVERY_S", 0.1)
    round_id = stored_round(context, "progressive", ["lanczos", "span"])
    started = threading.Event()

    def engine(ctx, *_):
        started.set()
        excerpts.must(ctx, ["sleep", "60"], "upscaling")

    monkeypatch.setattr(excerpts, "render_engine", engine)
    worker = threading.Thread(target=render_round, args=(context, round_id))
    began = time.monotonic()
    worker.start()
    assert started.wait(30)
    answer = client.post(f"/api/rounds/{round_id}/cancel")
    assert (answer.status_code, answer.json()["status"]) == (200, "cancelled")
    worker.join(30)
    assert not worker.is_alive()
    assert time.monotonic() - began < 50
    shown = client.get(f"/api/rounds/{round_id}").json()
    assert shown["status"] == "cancelled"
    assert {o["status"] for o in outputs(shown)} == {"cancelled"}
    # A task delivered late does nothing.
    render_round(context, round_id)
    assert client.get(f"/api/rounds/{round_id}").json()["status"] == "cancelled"


def test_only_a_round_being_rendered_can_be_cancelled(client, context):
    created = new_round(client)
    url = f"/api/rounds/{created['id']}/cancel"
    make_ready(context, created)
    assert client.post(url).status_code == 409
    set_statuses(context, created["id"], ["queued"] * 4, "rendering")
    assert_blind(client.post(url))
    assert client.post(url).json()["status"] == "cancelled"
    assert client.post(f"/api/rounds/{uuid4()}/cancel").status_code == 404


@pytest.mark.parametrize(
    ("printed", "reason"),
    [
        ("span: CUDA out of memory", "ran out of memory"),
        ("span: No space left on device", "the disk is full"),
        ("span: KeyError", "the reason is in the worker's log"),
    ],
)
def test_a_failed_round_says_why_without_naming_an_engine(
    client, context, monkeypatch, printed, reason
):
    round_id = stored_round(context, "progressive", ["lanczos", "span"])

    def engine(ctx, _excerpt, name, *_):
        excerpts.must(ctx, ["sh", "-c", f"echo '{printed}'; exit 1"], f"upscaling with {name}")

    monkeypatch.setattr(excerpts, "render_engine", engine)
    render_round(context, round_id)
    answer = client.get(f"/api/rounds/{round_id}")
    assert answer.json()["status"] == "failed"
    assert reason in answer.json()["error"]
    assert_blind(answer)


def test_a_reason_is_not_shown_while_the_round_is_rendered(client, context):
    created = new_round(client)
    with context.sessions.begin() as session:
        repo.set_error(session, repo.get(session, UUID(created["id"])).id, "early")
    assert client.get(f"/api/rounds/{created['id']}").json()["error"] is None


def work_folder(context, round_id) -> tuple:
    """(round folder, review copy, folder with the excerpt and masters)."""
    with context.sessions() as session:
        clip = repo.get(session, UUID(str(round_id))).clips[0]
    copy = review_path(context.settings, round_id, clip.outputs[0].public_id)
    masters = copy.parent / str(clip.public_id)
    (masters / "source").mkdir(parents=True)
    (masters / "source/excerpt.mkv").write_text("x")
    copy.write_text("x")
    return copy.parent, copy, masters


@pytest.mark.parametrize(
    ("status", "grade_status", "keeps_copy", "keeps_masters"),
    [
        ("rendering", "off", True, True),
        ("ready", "queued", True, True),
        ("scored", "running", True, True),
        ("ready", "done", True, False),
        ("scored", "off", True, False),
        ("failed", "off", False, False),
        ("cancelled", "off", False, False),
    ],
)
def test_what_a_round_keeps_on_disk(context, status, grade_status, keeps_copy, keeps_masters):
    round_id = stored_round(context, "progressive", ["lanczos", "span"])
    _, copy, masters = work_folder(context, round_id)
    with context.sessions.begin() as session:
        session.execute(update(Round).values(status=status, grade_status=grade_status))
    cleanup.clean(context, utcnow())
    assert (copy.exists(), masters.exists()) == (keeps_copy, keeps_masters)


def test_a_cancelled_round_is_deleted_only_after_its_engine_has_stopped(context):
    round_id = stored_round(context, "progressive", ["lanczos", "span"])
    folder, _, _ = work_folder(context, round_id)
    with context.sessions.begin() as session:
        session.execute(update(Round).values(status="cancelled", heartbeat_at=utcnow()))
    cleanup.clean(context, utcnow())
    assert folder.exists()
    cleanup.clean(context, utcnow() + timedelta(minutes=5))
    assert not folder.exists()


def test_only_old_round_folders_without_a_row_are_deleted(context):
    parent = context.settings.work_dir / "rounds"
    old, new, foreign = parent / str(uuid4()), parent / str(uuid4()), parent / "notes"
    elsewhere = context.settings.work_dir / "elsewhere"
    for folder in (old, new, foreign, elsewhere):
        folder.mkdir(parents=True)
        (folder / "file").write_text("x")
    link = parent / str(uuid4())
    link.symlink_to(elsewhere)
    month_ago = time.time() - 30 * 86400
    for folder in (old, foreign, elsewhere):
        os.utime(folder, (month_ago, month_ago))

    cleanup.clean(context, utcnow())
    assert old.exists(), "a database without any round may be the wrong one"
    stored_round(context, "progressive", ["lanczos", "span"])
    cleanup.clean(context, utcnow())
    assert not old.exists()
    assert all(path.exists() for path in (new, foreign, link, elsewhere / "file"))


def test_a_stopped_command_is_not_a_failure(context):
    stopping = lease.Lease(context, lambda _session, _now: False)
    done = process.run(["sleep", "60"], timeout_s=60, should_stop=stopping.lost)
    assert (done.stopped, done.ok) == (True, False)


def test_the_folder_of_a_job_goes_when_nobody_works_on_it(client, context):
    """A worker that died never deletes it, and it can hold gigabytes."""
    staging = context.settings.output_dir / ".staging"
    cases = {
        "running": ("running", utcnow()),
        "stopping": ("cancelled", utcnow()),
        "cancelled": ("cancelled", utcnow() - timedelta(minutes=5)),
        "failed": ("failed", None),
    }
    folders = {}
    for name, (status, heartbeat) in cases.items():
        (job,) = queue_videos(client)
        with context.sessions.begin() as session:
            values = {"status": status, "heartbeat_at": heartbeat, "target": f"tv/{name}.mkv"}
            session.execute(update(Job).where(Job.public_id == UUID(job["id"])).values(**values))
        folders[name] = staging / f"{job['id']}.gpu0"
    # As earlier versions named them.
    folders["failed"] = folders["failed"].with_suffix("")
    folders["not ours"] = staging / "notes"
    folders["of another database"] = staging / f"{uuid4()}.gpu0"
    for folder in folders.values():
        folder.mkdir(parents=True)
    cleanup.clean(context, utcnow())
    left = {name for name, folder in folders.items() if folder.exists()}
    assert left == {"running", "stopping", "not ours", "of another database"}
