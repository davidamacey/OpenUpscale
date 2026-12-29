"""The worker's entry points on Celery's in-memory broker: what is sent, to which queue, what it runs."""

from __future__ import annotations

import importlib
import re
import time
from pathlib import Path
from queue import Empty
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.models import utcnow
from app.services.cards import worker_name
from app.services.dispatch import DOWNLOAD_QUEUE, GPU_QUEUE, CeleryDispatcher
from app.worker import process
from conftest import install, job_body

ROOT = Path(__file__).resolve().parents[2]
WAIT_S = 5


@pytest.fixture
def tasks(context, monkeypatch):
    """The module a worker runs, on this test's settings and with empty queues."""
    monkeypatch.setenv("CELERY_BROKER_URL", "memory://")
    module = importlib.import_module("app.worker.tasks")
    monkeypatch.setattr(module, "context", lambda: context)
    monkeypatch.setattr(module.heartbeat, "start", lambda *_: None)
    # The first sweep only, here instead of in a thread that never ends.
    monkeypatch.setattr(
        module.recover,
        "start",
        lambda context, dispatcher, sweep: sweep(context, dispatcher, utcnow()),
    )
    for queue in (GPU_QUEUE, "gpu0", "gpu2", DOWNLOAD_QUEUE):
        received(module.app, queue, wait_s=0)
    return module


def received(app, queue: str, wait_s: float = WAIT_S) -> list[tuple]:
    """Takes what waits in a queue: the task names with their arguments."""
    found = []
    with app.connection_for_read() as connection, connection.SimpleQueue(queue) as waiting:
        until = time.monotonic() + wait_s
        while True:
            try:
                while True:
                    message = waiting.get(block=False)
                    message.ack()
                    found.append((message.headers["task"], *message.payload[0]))
            except Empty:
                # Looked at least once, also with no time to wait.
                if found or time.monotonic() > until:
                    break
                time.sleep(0.02)
    return found


WORK = {
    "render_output": (GPU_QUEUE, "render", "render_output"),
    "grade_round": (GPU_QUEUE, "grade", "grade_round"),
    "make_originals": (GPU_QUEUE, "originals", "make_originals"),
    "previews": (GPU_QUEUE, "previews", "run_waiting"),
    "next_job": ("gpu2", "upscale", "run_next"),
    "smoke": (GPU_QUEUE, "maintenance", "smoke"),
    "model_files": (DOWNLOAD_QUEUE, "model_files", "run_waiting"),
    "index_library": (DOWNLOAD_QUEUE, "library", "index"),
}


@pytest.mark.parametrize("name", WORK)
def test_a_task_reaches_its_queue_and_runs_its_own_work(tasks, context, monkeypatch, name):
    queue, module, function = WORK[name]
    ran = []
    monkeypatch.setattr(getattr(tasks, module), function, lambda *args: ran.append(args))
    ids = [uuid4()] if name.endswith(("round", "output", "originals")) else []
    getattr(CeleryDispatcher(tasks.app), name)(*([2] if name == "next_job" else ids))
    ((task, *arguments),) = received(tasks.app, queue)
    assert arguments == [str(i) for i in ids]
    tasks.app.tasks[task](*arguments)
    assert ran == [(context, *ids)]


def test_every_queue_that_is_sent_to_has_a_worker():
    """A worker takes from the queues after -Q; anything else would wait for ever."""
    taken = {
        file: re.findall(r'"-Q", "([^"]+)"', (ROOT / file).read_text())
        for file in ("docker-compose.yml", "backend/worker.Dockerfile")
    }
    own = ("${WORKER_GPU:-0}", "${WORKER_GPU_2:-}", "${WORKER_GPU_3:-}")
    assert sorted(taken["docker-compose.yml"]) == sorted(
        [DOWNLOAD_QUEUE, *(f"{GPU_QUEUE},{worker_name(card)}" for card in own)]
    )
    assert taken["backend/worker.Dockerfile"] == []


def test_a_grade_is_sent_after_a_render_that_failed(tasks, monkeypatch):
    waiting = []

    def crash(*_args):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(tasks.render, "render_output", crash)
    monkeypatch.setattr(tasks.grade, "send_waiting", lambda *_args: waiting.append(True))
    with pytest.raises(RuntimeError, match="out of memory"):
        tasks.render_output(str(uuid4()))
    assert waiting == [True]


@pytest.mark.parametrize(
    ("role", "threads", "expected"), [("gpu", 2, ["openupscale.next_job"]), ("download", 0, [])]
)
def test_only_the_gpu_worker_picks_up_jobs_at_start(
    tasks, client, monkeypatch, role, threads, expected
):
    started = []
    for thread in (tasks.heartbeat, tasks.photos):
        monkeypatch.setattr(thread, "start", lambda *args: started.append(args))
    monkeypatch.setenv("WORKER_ROLE", role)
    client.post("/api/jobs", json=job_body("Show/one.mkv")).raise_for_status()
    tasks.on_ready(SimpleNamespace(hostname="gpu0@here"))
    sent = received(tasks.app, "gpu0", wait_s=WAIT_S if expected else 0.5)
    assert [name for name, *_ in sent] == expected
    assert len(started) == threads


@pytest.mark.parametrize(
    ("command", "log"),
    [(["sh", "-c", "echo no space; exit 3"], "no space"), (["/nowhere/fetch"], "/nowhere/fetch")],
)
def test_a_command_that_fails_is_reported_as_failed(client, context, monkeypatch, command, log):
    from app.worker import maintenance

    client.post("/api/system/smoke")
    real = maintenance.process.run
    monkeypatch.setattr(maintenance.process, "run", lambda _cmd, **kw: real(command, **kw))
    maintenance.smoke(context)
    task = client.get("/api/system/smoke").json()
    assert task["status"] == "failed"
    assert log in task["log"]


def test_the_smoke_test_of_a_video_leaves_out_the_models_for_photos(client, context, monkeypatch):
    from app.worker import maintenance

    install(context.settings, context.sessions, "bhi-dat2", "text2hd", "x4plus")
    client.post("/api/system/smoke")
    ran = []
    monkeypatch.setattr(
        maintenance.process, "run", lambda cmd, **_: ran.append(cmd) or process.Done(0, "")
    )
    maintenance.smoke(context)
    assert {"span", "x4plus"} <= set(ran[0]) and "text2hd" not in ran[0]
