"""The lane of the photos with the real program of the runner, where only the models are stood in for."""

from __future__ import annotations

import os
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import photo_rows as rows
import pytest
from app.models import Clip, Job, Output, Preferences, Preview, Round, WorkerState, utcnow
from app.repositories import jobs as jobs_repo
from app.services import photo_pictures
from app.worker import cleanup, heartbeat, photos, process, render, upscale
from conftest import gpu, install, queue_videos
from PIL import Image
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "photos"))
from stand_in import CRASHES, ODD, STAND_IN

WITHIN_S = 60


class Bench:
    """A lane that a test turns by hand, and what the stand-in wrote down."""

    def __init__(self, context, client, log: Path) -> None:
        self.context, self.client, self.log = context, client, log
        self.lane = photos.Lane(context)
        self.stop = threading.Event()

    def photo(self, name: str, mark: tuple[int, int, int] | None = None) -> None:
        file = rows.photo(self.context.settings, name)
        if mark:
            with Image.open(file) as picture:
                picture.putpixel((0, 0), mark)
                picture.save(file)

    def queue(self, *names: str, **choices) -> None:
        for name in names:
            if not (self.context.settings.media_dir / "home" / name).exists():
                self.photo(name)
        asked = [{"root": "home", "path": name} for name in names]
        answer = self.client.post("/api/photos/jobs", json={"photos": asked, **choices})
        assert answer.status_code == 200, answer.text

    def preview(self) -> dict:
        body = {"root": "home", "path": "a.png", "settings": [{}, {"engine": "webphoto"}]}
        answer = self.client.post("/api/photos/previews", json=body)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def until(self, reached, within_s: float = WITHIN_S) -> None:
        ends = time.monotonic() + within_s
        while not reached():
            assert time.monotonic() < ends, (self.states(), self.said(""))
            self.lane.turn(self.stop)

    def turns(self, count: int = 3) -> None:
        for _ in range(count):
            self.lane.turn(self.stop)

    def all(self, table) -> list:
        with self.context.sessions() as session:
            return list(session.scalars(select(table).order_by(table.id)))

    def states(self, table=Job) -> list[str]:
        return [row.status for row in self.all(table)]

    def said(self, what: str) -> list[str]:
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line for line in lines if line.startswith(what)]

    def made(self) -> list[str]:
        """Every file below the output folder, hidden ones too."""
        folder = self.context.settings.output_dir
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


@pytest.fixture
def bench(context, client, tmp_path, monkeypatch):
    install(context.settings, context.sessions, "x4plus", "webphoto")
    folder = tmp_path / "stand-in"
    folder.mkdir()
    (folder / "sitecustomize.py").write_text(STAND_IN)
    monkeypatch.setenv("PYTHONPATH", str(folder))
    monkeypatch.setenv("STAND_IN_LOG", str(tmp_path / "stand-in.log"))
    monkeypatch.setattr(photos, "LOOK_EVERY_S", 0.05)
    monkeypatch.setattr(photos, "LOOK_BUSY_S", 0.05)
    monkeypatch.setattr(heartbeat, "ask_card", gpu)
    found = Bench(context, client, tmp_path / "stand-in.log")
    yield found
    found.lane.end()


def change(context, table, **values) -> None:
    with context.sessions.begin() as session:
        for row in session.scalars(select(table)):
            for name, value in values.items():
                setattr(row, name, value)


def test_photos_are_made_and_published_with_the_model_loaded_once(bench):
    bench.queue(*(f"{n}.jpg" for n in range(6)), settings={"format": "png"})
    bench.until(lambda: set(bench.states()) == {"done"})
    # A second batch finds the program running.
    bench.queue("later.png")
    bench.until(lambda: set(bench.states()) == {"done"})
    assert bench.made() == sorted(
        [*(f"home/{n}.2x.x4plus.png" for n in range(6)), "home/later.2x.x4plus.png"]
    )
    assert len(bench.said("load")) == len(bench.said("start")) == 1
    for job in bench.all(Job):
        file = bench.context.settings.output_dir / job.target
        assert (job.pixels, job.output_bytes) == (64 * 48, file.stat().st_size)
        assert job.started_at and job.finished_at and job.heartbeat_at is None
        assert "card" in job.log and job.note is None
        with Image.open(file) as picture:
            assert picture.size == (128, 96)


def test_a_result_gets_the_name_of_what_it_became(bench):
    """The queue had not opened it, and took it for a JPEG."""
    home = bench.context.settings.media_dir / "home"
    Image.new("RGBA", (40, 40), (1, 2, 3, 90)).save(home / "a.webp")
    with bench.context.sessions.begin() as session:
        session.add(rows.job("a.webp", engine="x4plus", target="home/a.2x.x4plus.jpg"))
    bench.until(lambda: bench.states() == ["done"])
    assert bench.all(Job)[0].target == "home/a.2x.x4plus.png"
    assert bench.made() == ["home/a.2x.x4plus.png"]


def test_a_file_that_is_there_is_never_replaced(bench):
    bench.queue("a.png", "b.png")
    folder = bench.context.settings.output_dir / "home"
    folder.mkdir()
    (folder / "a.2x.x4plus.png").write_text("mine")
    bench.until(lambda: bench.states() == ["done", "done"])
    assert (folder / "a.2x.x4plus.png").read_text() == "mine"
    assert "skipped" in bench.all(Job)[0].note


def test_one_bad_photo_does_not_stop_the_others(bench):
    bench.photo("bad.png", ODD)
    bench.photo("kills.png", CRASHES)
    bench.queue("bad.png", "good.png", "kills.png", "gone.png", "last.png")
    (bench.context.settings.media_dir / "home/gone.png").unlink()
    bench.until(lambda: not {"queued", "running"} & set(bench.states()))
    assert bench.states() == ["failed", "done", "failed", "failed", "done"]
    notes = [job.note for job in bench.all(Job)]
    assert "the model is odd" in notes[0] and "twice" in notes[2] and "no such file" in notes[3]


def test_photos_start_while_a_video_runs(bench, monkeypatch):
    queue_videos(bench.client)
    started, over = threading.Event(), threading.Event()

    def film(*_, **__):
        started.set()
        over.wait(WITHIN_S)
        return process.Done(1, "error: ended by the test")

    monkeypatch.setattr(process, "run", film)
    video = threading.Thread(target=upscale.run_next, args=(bench.context,))
    video.start()
    try:
        assert started.wait(WITHIN_S)
        bench.queue("a.png")
        bench.until(lambda: bench.states()[-1] == "done")
        assert bench.states()[0] == "running"
    finally:
        over.set()
        video.join(WITHIN_S)


def test_a_preview_goes_before_the_queue_and_has_all_its_pictures(bench):
    bench.queue("a.png", *(f"{n}.png" for n in range(5)))
    asked = bench.preview()
    bench.turns(1)
    assert {one.piece.table for one in bench.lane._open.values()} == {Preview}
    bench.until(lambda: bench.states(Preview) == ["done"])
    preview = bench.client.get(f"/api/previews/{asked['id']}").json()
    urls = [preview["original_picture_url"], *(o["picture_url"] for o in preview["outputs"])]
    for url, size in zip(urls, [(64, 48), *[(128, 96)] * 3], strict=True):
        answer = bench.client.get(url)
        assert answer.status_code == 200, url
        (bench.log.parent / "shown.webp").write_bytes(answer.content)
        with Image.open(bench.log.parent / "shown.webp") as picture:
            assert (picture.format, picture.size) == ("WEBP", size)
    assert all(o["status"] == "done" for o in preview["outputs"])
    bench.until(lambda: set(bench.states()) == {"done"})


def test_a_preview_with_one_version_left_is_still_shown(bench):
    bench.photo("a.png")
    bench.preview()
    with bench.context.sessions.begin() as session:
        session.scalars(select(Preview)).one().outputs[1].engine = "nomos2"
    bench.until(lambda: bench.states(Preview) == ["done"])
    with bench.context.sessions() as session:
        outputs = session.scalars(select(Preview)).one().outputs
        assert [o.status for o in outputs] == ["done", "failed", "done"]


def new_round(bench) -> UUID:
    bench.photo("a.png")
    body = {
        "name": "scans", "source_kind": "old-photo", "engines": ["x4plus", "webphoto"],
        "clips": [{"root": "home", "path": "a.png", "area": {"x": 0, "y": 0, "w": 30, "h": 20}}],
    }  # fmt: skip
    answer = bench.client.post("/api/photos/rounds", json=body)
    assert answer.status_code == 200, answer.text
    return UUID(answer.json()["id"])


def test_a_round_is_made_without_saying_how(bench, monkeypatch):
    # As it is when the grader is installed.
    monkeypatch.setattr(render.weights, "grading", lambda *_: SimpleNamespace(status="ready"))
    round_id = new_round(bench)
    bench.until(lambda: bench.states(Round) == ["ready"] and drawn(bench))
    [round_] = bench.all(Round)
    assert round_.grade_status == "off"
    clip = bench.client.get(f"/api/rounds/{round_id}").json()["clips"][0]
    for url in (clip["original_picture_url"], *(o["picture_url"] for o in clip["outputs"])):
        answer = bench.client.get(url)
        assert answer.status_code == 200, url
        for tell in ("x4plus", "webphoto"):
            assert tell not in str(answer.headers) and tell.encode() not in answer.content
    # The time of a file would tell how long its model took.
    folder = bench.context.settings.work_dir / "rounds" / str(round_id)
    names = [str(row.public_id) for row in bench.all(Output)]
    assert {(folder / f"{name}.webp").stat().st_mtime for name in names} == {0}


def drawn(bench) -> bool:
    return [clip.original_status for clip in bench.all(Clip)] == ["done"]


def test_a_round_that_fails_does_not_name_the_model(bench):
    new_round(bench)
    with bench.context.sessions.begin() as session:
        session.scalars(select(Output)).first().engine = "nomos2"
    bench.until(lambda: bench.states(Round) == ["failed"])
    assert "nomos2" not in bench.all(Round)[0].error


def test_a_paused_queue_holds_photos_but_not_a_preview(bench):
    bench.queue("a.png")
    change(bench.context, Preferences, queue_paused=True)
    bench.turns()
    assert (bench.states(), bench.said("start")) == (["queued"], [])
    bench.preview()
    bench.until(lambda: bench.states(Preview) == ["done"])
    bench.turns()
    assert bench.states() == ["queued"]
    change(bench.context, Preferences, queue_paused=False)
    bench.until(lambda: bench.states() == ["done"])


def test_a_card_that_is_full_or_switched_off_starts_nothing(bench, monkeypatch):
    bench.queue("a.png")
    monkeypatch.setattr(heartbeat, "ask_card", lambda: gpu(used_mb=47_000))
    bench.turns()
    monkeypatch.setattr(heartbeat, "ask_card", lambda: None)
    bench.turns()
    assert bench.said("start") == []
    monkeypatch.setattr(heartbeat, "ask_card", gpu)
    heartbeat.beat(bench.context)
    change(bench.context, WorkerState, enabled=False)
    bench.turns()
    assert (bench.states(), bench.said("start")) == (["queued"], [])
    change(bench.context, WorkerState, enabled=True)
    bench.until(lambda: bench.states() == ["done"])


def running(bench):
    return lambda: any(job.started_at and job.status == "running" for job in bench.all(Job))


def test_a_running_photo_says_that_it_is_upscaled(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_TAKES", "1")
    bench.queue("a.png")
    bench.until(running(bench))
    [job] = bench.client.get("/api/jobs").json()["items"]
    assert job["progress"]["stage"] == "upscaling"


def test_a_cancelled_photo_is_thrown_away_and_can_be_tried_again(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_TAKES", "1")
    bench.queue("a.png")
    bench.until(running(bench))
    [job] = bench.all(Job)
    url = f"/api/jobs/{job.public_id}"
    assert bench.client.post(f"{url}/cancel").json()["status"] == "cancelled"
    assert bench.client.post(f"{url}/retry").status_code == 409, "it is still running"
    bench.until(lambda: bench.all(Job)[0].heartbeat_at is None)
    assert (bench.states(), bench.made()) == (["cancelled"], [])
    assert bench.client.post(f"{url}/retry").status_code == 200
    bench.until(lambda: bench.states() == ["done"])


def test_a_photo_that_another_worker_took_over_is_left_alone(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_TAKES", "1")
    bench.queue("a.png")
    bench.until(running(bench))
    change(bench.context, Job, worker="gpu7")
    before = bench.all(Job)[0].heartbeat_at
    bench.until(lambda: not bench.lane._open)
    [job] = bench.all(Job)
    assert (job.status, job.worker, job.heartbeat_at) == ("running", "gpu7", before)
    assert bench.made() == []


def test_the_lease_is_renewed_while_a_photo_is_made(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_TAKES", "3")
    bench.queue("a.png")
    bench.until(running(bench))
    first = bench.all(Job)[0].heartbeat_at
    bench.until(lambda: bench.all(Job)[0].heartbeat_at > first)
    assert bench.states() == ["running"]


def test_a_program_that_does_not_start_fails_nothing_at_first(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_BROKEN", "yes")
    bench.queue("a.png", "b.png")
    bench.until(lambda: bench.all(Job)[0].interrupted == 1)
    bench.turns(10)
    assert bench.states() == ["queued", "queued"], "the lane rests"
    assert [job.interrupted for job in bench.all(Job)] == [1, 1]
    monkeypatch.setattr(photos, "REST_S", 0)
    bench.lane._rests_until = 0
    bench.until(lambda: set(bench.states()) == {"failed"})
    assert jobs_repo.STOPPED["photo"] == bench.all(Job)[0].note


def test_a_program_that_was_killed_gives_its_photos_back(bench, monkeypatch):
    monkeypatch.setenv("STAND_IN_TAKES", "2")
    monkeypatch.setattr(photos, "REST_S", 0)
    bench.queue("a.png")
    bench.until(running(bench))
    bench.lane._program._child.kill()
    bench.until(lambda: bench.states() == ["done"])
    assert bench.all(Job)[0].interrupted == 1
    assert len(bench.said("start")) == 2


def test_the_model_leaves_the_card_when_nothing_was_asked_for_a_while(bench, monkeypatch):
    monkeypatch.setattr(photos, "KEEP_MODEL_S", 0.5)
    bench.queue("a.png")
    bench.until(lambda: bench.states() == ["done"])
    child = bench.lane._program._child
    bench.until(lambda: bench.lane._program is None)
    assert child.poll() is not None
    assert not (bench.context.settings.output_dir / ".staging/photos.gpu0").exists()


def test_the_lane_goes_on_after_an_error_of_its_own(bench, monkeypatch):
    real, calls = photos.Lane._look, []

    def look(self, session):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("a defect")
        return real(self, session)

    monkeypatch.setattr(photos.Lane, "_look", look)
    bench.queue("a.png")
    thread = threading.Thread(target=photos.run, args=(bench.lane, bench.stop))
    thread.start()
    ends = time.monotonic() + WITHIN_S
    while bench.states() != ["done"] and time.monotonic() < ends:
        time.sleep(0.1)
    bench.stop.set()
    thread.join(WITHIN_S)
    assert bench.states() == ["done"]
    assert bench.lane._program is None


def test_old_pictures_of_results_are_deleted(context):
    folder = context.settings.work_dir / photo_pictures.FOLDER / "ab"
    folder.mkdir(parents=True)
    for name, days in (("old.webp", 8), ("new.webp", 6)):
        (folder / name).touch()
        then = (utcnow() - timedelta(days=days)).timestamp()
        os.utime(folder / name, (then, then))
    cleanup.clean(context, utcnow())
    assert [path.name for path in folder.iterdir()] == ["new.webp"]
