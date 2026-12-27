"""Previews: a few seconds with the settings of a job, beside a plain resize and the original."""

from __future__ import annotations

import os
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from app.models import Job, Preview, utcnow
from app.repositories import previews as repo
from app.services import cards
from app.services.previews import folder_of, video_path
from app.worker import cleanup, excerpts, previews, recover, tasks, upscale
from conftest import gpu, install, make_video, on_card, queue_videos
from sqlalchemy import select, update
from test_api_blind import all_scores, make_ready, new_round, set_statuses
from test_worker_render import streams

PLAIN = {"preset_id": "plain-resize", "overrides": {"height": 480}}


@pytest.fixture(autouse=True)
def cpu_encoder(monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")


def ask(client, *settings: dict, **changed):
    body = {"root": "tv", "path": "Show/one.mkv", "start_s": 1, "seconds": 3}
    return client.post("/api/previews", json=body | {"settings": settings or [PLAIN]} | changed)


def get(client, preview: dict) -> dict:
    return client.get(f"/api/previews/{preview['id']}").json()


def with_motion(motion: str, **overrides) -> dict:
    return {"preset_id": "plain-resize", "overrides": {"height": 480, "motion": motion} | overrides}


@pytest.fixture
def quick(monkeypatch):
    """Engines and copies that only write a file."""

    def engine(
        _context, excerpt, engine, _height, folder, _written=None, _aspect="source", _cleanup=()
    ):
        folder.mkdir(parents=True)
        (folder / "made").write_bytes(b"x" * 1000)
        return excerpts.Made(
            folder / "made", log='upscaling\n{"engine": "span", "fps": 50.0}\ndone: x'
        )

    def copy(_context, _excerpt, _master, target, **_):
        target.write_bytes(b"0123456789")

    monkeypatch.setattr(excerpts, "render_engine", engine)
    monkeypatch.setattr(excerpts, "review_copy", copy)


@pytest.mark.parametrize(
    ("motion", "frames", "rate"),
    [("progressive", 75, "25/1"), ("ivtc", 60, "20/1"), ("bob", 150, "50/1")],
)
def test_every_side_has_the_same_frames(client, context, motion, frames, rate):
    asked = ask(client, with_motion(motion, output_settings={"container": "mp4", "codec": "h264"}))
    assert asked.status_code == 200, asked.text
    assert asked.json()["status"] == "queued"
    previews.run_waiting(context)
    shown = get(client, asked.json())
    assert (shown["status"], shown["note"]) == ("done", None)
    assert [o["label"] for o in shown["outputs"]] == ["Plain resize", "Plain resize, changed"]
    videos = [shown["original"]["video_url"], *(o["video_url"] for o in shown["outputs"])]
    seen = []
    for url in videos:
        answer = client.get(url, headers={"Range": "bytes=0-9"})
        assert (answer.status_code, len(answer.content)) == (206, 10)
        path = context.settings.work_dir / "check.mp4"
        path.write_bytes(client.get(url).content)
        video = streams(path)["video"]
        seen.append((video["nb_read_frames"], video["r_frame_rate"]))
    assert seen == [(str(frames), rate)] * 3
    left = {p.name for p in folder_of(context.settings, UUID(shown["id"])).iterdir()}
    assert left == {url_name for url_name in left if url_name.endswith(".mp4")}
    assert len(left) == 3


def test_where_it_starts_and_what_it_refuses(client, context, queue):
    made = ask(client, start_s=None).json()
    assert (made["start_s"], made["seconds"]) == (0.8, 3)
    assert queue.sent == [("previews",)]
    assert ask(client, path="../../secret.mkv").status_code == 400
    assert ask(client, path="Show").status_code == 400
    assert ask(client, start_s=90).status_code == 400
    assert ask(client, seconds=16).status_code == 422
    assert ask(client, *[PLAIN] * 4).status_code == 422
    assert "differ" in ask(client, PLAIN, PLAIN).json()["detail"]
    assert "motion" in ask(client, PLAIN, with_motion("bob")).json()["detail"]
    missing = ask(client, {"preset_id": "plain-resize", "overrides": {"engine": "x2plus"}})
    assert "not downloaded" in missing.json()["detail"]
    for _ in range(9):
        ask(client)
    assert ask(client).status_code == 409


def test_what_it_would_cost_and_queueing_it_as_it_was(client, context, quick):
    context.settings.media_dir.joinpath("tv/Show/one.mkv").unlink()
    make_video(context.settings.media_dir / "tv/Show/one.mkv", seconds=60)
    own = {"name": "Mine", "source_kind": "film", "engine": "span", "height": 720}
    saved = client.post("/api/presets", json=own).json()
    written = {"codec": "h264", "quality": "best"}
    setting = {"preset_id": saved["id"], "overrides": {"output_settings": written}}
    preview = ask(client, setting).json()
    previews.run_waiting(context)
    shown = get(client, preview)
    plain, mine = shown["outputs"]
    assert (plain["engine"], plain["height"]) == ("lanczos", 720)
    # 1500 frames at 50 a second, and up to a third slower; 1000 bytes for 3 of 60 seconds.
    assert mine["time_s"] == pytest.approx({"low": 30, "high": 39}, abs=1)
    assert mine["size_bytes"] == pytest.approx({"low": 14_000, "high": 26_000}, rel=0.01)

    client.delete(f"/api/presets/{saved['id']}")
    url = f"/api/previews/{shown['id']}/outputs/{mine['id']}/queue"
    assert client.post(url, json={}).json()["batch"]["queued"] == 1
    job = client.get("/api/jobs").json()["items"][0]
    assert (job["preset"], job["engine"], job["height"]) == ("Mine", "span", 720)
    assert (job["output_settings"]["codec"], job["output_settings"]["quality"]) == ("h264", "best")


def test_one_that_fails_leaves_the_others(client, context, monkeypatch):
    real = excerpts.render_engine

    def engine(ctx, excerpt, name, *rest):
        if name == "span":
            raise excerpts.RenderError("boom", "out of memory")
        return real(ctx, excerpt, name, *rest)

    monkeypatch.setattr(excerpts, "render_engine", engine)
    span = {"preset_id": "film", "overrides": {"height": 480}}
    both, alone = ask(client, span, PLAIN).json(), ask(client, span).json()
    previews.run_waiting(context)
    shown = get(client, both)
    assert shown["status"] == "done"
    assert [o["status"] for o in shown["outputs"]] == ["done", "failed", "done"]
    assert shown["outputs"][1]["note"] == "out of memory"
    shown = get(client, alone)
    assert (shown["status"], shown["note"]) == ("failed", "out of memory")


def test_cancelling_stops_it_and_leaves_no_files(client, context, monkeypatch):
    preview = ask(client).json()

    def engine(ctx, *_):
        assert client.post(f"/api/previews/{preview['id']}/cancel").status_code == 200
        excerpts.must(ctx, ["sleep", "30"], "upscaling")

    monkeypatch.setattr(excerpts, "render_engine", engine)
    monkeypatch.setattr("app.worker.lease.RENEW_EVERY_S", 0)
    previews.run_waiting(context)
    shown = get(client, preview)
    assert (shown["status"], {o["status"] for o in shown["outputs"]}) == (
        "cancelled",
        {"cancelled"},
    )
    assert not folder_of(context.settings, UUID(preview["id"])).exists()
    assert client.post(f"/api/previews/{uuid4()}/cancel").status_code == 404


def keep_busy(context) -> None:
    with context.sessions.begin() as session:
        cards.record(session, 0, gpu(), busy=True)


def test_it_goes_before_the_next_video_and_says_what_it_waits_for(client, context, quick):
    job = queue_videos(client)[0]
    preview = ask(client).json()
    assert preview["waits_for"] is None
    assert upscale.run_next(context) is False
    with context.sessions.begin() as session:
        session.execute(
            update(Job).values(
                status="running", started_at=utcnow() - timedelta(minutes=5), stage="upscaling",
                heartbeat_at=utcnow(), frames_done=0, frames_total=6000, fps=10.0,
            )
        )  # fmt: skip
    keep_busy(context)
    assert "about 10 min" in get(client, preview)["waits_for"]
    on_card(context, 2)
    assert get(client, preview)["waits_for"] is None, "another card is free"
    previews.run_waiting(context)
    assert get(client, preview)["status"] == "done"
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "running"


def test_it_says_when_the_card_is_full_and_when_the_time_is_unknown(client, context):
    preview = ask(client).json()
    with context.sessions.begin() as session:
        cards.record(session, 0, gpu(48000), busy=False)
    assert "waiting for memory on card 0" in get(client, preview)["waits_for"]
    queue_videos(client)
    keep_busy(context)
    with context.sessions.begin() as session:
        session.execute(update(Job).values(status="running", heartbeat_at=utcnow()))
    text = "It starts after the video that is being upscaled."
    assert get(client, preview)["waits_for"] == text


def test_a_worker_makes_previews_before_a_round(client, context, monkeypatch):
    order = []
    monkeypatch.setattr(tasks, "context", lambda: context)
    monkeypatch.setattr(tasks, "_wake", lambda: None)
    monkeypatch.setattr(tasks.previews, "run_waiting", lambda _: order.append("previews"))
    monkeypatch.setattr(tasks.render, "render_output", lambda *_: order.append("round"))
    tasks.render_output(str(uuid4()))
    assert order == ["previews", "round"]


def test_an_interrupted_preview_is_made_again(client, context, queue, quick):
    preview = ask(client).json()
    with context.sessions.begin() as session:
        assert repo.claim(session, UUID(preview["id"]), "gpu0", utcnow() - timedelta(hours=1))
    queue.sent.clear()
    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("previews",)]
    previews.run_waiting(context)
    assert get(client, preview)["status"] == "done"


def test_a_model_in_a_preview_cannot_be_removed(client, context):
    with context.sessions.begin() as session:
        row = tasks.model_files.repo.get(session, "span")
        row.managed = True
    ask(client, {"preset_id": "film"})
    refused = client.delete("/api/engines/span/weights")
    assert (refused.status_code, "preview" in refused.json()["detail"]) == (409, True)


def test_a_finished_file_is_compared_with_its_source(client, context):
    job = queue_videos(client, height=480)[0]
    assert client.post(f"/api/jobs/{job['id']}/preview", json={}).status_code == 409
    assert upscale.run_next(context)
    made = client.post(f"/api/jobs/{job['id']}/preview", json={"start_s": 1, "seconds": 3})
    assert made.status_code == 200, made.text
    previews.run_waiting(context)
    shown = get(client, made.json())
    assert [(o["label"], o["status"]) for o in shown["outputs"]] == [
        ("Plain resize", "done"),
        ("Finished file", "done"),
    ]
    finished = shown["outputs"][1]
    assert (finished["time_s"], finished["can_queue"]) == (None, False)
    counts = {
        streams(video_path(context.settings, UUID(shown["id"]), UUID(o["id"])))["video"][
            "nb_read_frames"
        ]
        for o in shown["outputs"]
    }
    assert counts == {"75"}


def files_of(context, preview: dict, size: int = 10) -> None:
    folder = folder_of(context.settings, UUID(preview["id"]))
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "a.mp4").open("wb") as file:
        file.truncate(size)


def test_old_and_large_previews_go_and_rounds_stay(client, context):
    old, large, new, waiting = (ask(client).json() for _ in range(4))
    files_of(context, old)
    files_of(context, large, 15_000_000_000)
    files_of(context, new, 15_000_000_000)
    with context.sessions.begin() as session:
        done = select(Preview.id).where(Preview.public_id != UUID(waiting["id"]))
        session.execute(update(Preview).where(Preview.id.in_(done)).values(status="done"))
        week = utcnow() - timedelta(days=8)
        ids = [UUID(p["id"]) for p in (old, waiting)]
        session.execute(update(Preview).where(Preview.public_id.in_(ids)).values(created_at=week))
    round_ = new_round(client)
    make_ready(context, round_)
    lost = context.settings.work_dir / "previews" / str(uuid4())
    lost.mkdir()
    os.utime(lost, (0, 0))
    cleanup.clean(context, utcnow())
    left = {p["id"] for p in (old, large, new, waiting) if "detail" not in get(client, p)}
    assert left == {new["id"], waiting["id"]}
    kept = {p.name for p in (context.settings.work_dir / "previews").iterdir()}
    assert kept == {new["id"]}
    assert len(list((context.settings.work_dir / "rounds" / round_["id"]).iterdir())) == 4


# A preview names its models. It must never show a part of a video that somebody still judges blind.


@pytest.mark.parametrize("path", ["Show/one.mkv", "Show//one.mkv", "./Show/one.mkv"])
def test_no_preview_of_a_part_that_is_judged_blind(client, context, path):
    round_ = new_round(client)  # one.mkv from 1 s for 2 s
    refused = ask(client, path=path, start_s=0, seconds=3)
    assert (refused.status_code, "blind round" in refused.json()["detail"]) == (409, True)
    make_ready(context, round_)
    assert ask(client, path=path, start_s=2.5).status_code == 409
    assert ask(client, path=path, start_s=3).status_code == 200
    client.put(f"/api/rounds/{round_['id']}/scores", json={"scores": all_scores(round_)})
    assert ask(client, path=path, start_s=0).status_code == 200


@pytest.mark.parametrize("kind", ["symlink_to", "hardlink_to"])
def test_a_link_does_not_get_round_blind_judging(client, context, quick, kind):
    show = context.settings.media_dir / "tv/Show"
    getattr(show / "link.mkv", kind)(show / "one.mkv")
    (show / "copy.mkv").write_bytes((show / "one.mkv").read_bytes())
    early = ask(client, path="Show/link.mkv").json()
    previews.run_waiting(context)
    assert get(client, early)["status"] == "done"
    video = get(client, early)["original"]["video_url"]
    round_ = new_round(client)  # one.mkv from 1 s for 2 s
    assert ask(client, path="Show/link.mkv").status_code == 409
    assert ask(client, path="Show/copy.mkv").status_code == 200
    assert get(client, early)["original"]["video_url"] is None
    assert client.get(video).status_code == 404
    make_ready(context, round_)
    client.put(f"/api/rounds/{round_['id']}/scores", json={"scores": all_scores(round_)})
    assert ask(client, path="Show/link.mkv").status_code == 200


def test_an_earlier_preview_is_hidden_while_the_same_part_is_judged(client, context, quick):
    preview = ask(client).json()
    previews.run_waiting(context)
    shown = get(client, preview)
    urls = [shown["original"]["video_url"], *(o["video_url"] for o in shown["outputs"])]
    assert [client.get(url).status_code for url in urls] == [200] * 3
    round_ = new_round(client)
    for status in ("rendering", "ready"):
        set_statuses(context, round_["id"], ["done"] * 4, status)
        hidden = get(client, preview)
        assert hidden["hidden"] is True
        assert [hidden["original"]["video_url"], *(o["video_url"] for o in hidden["outputs"])] == [
            None
        ] * 3
        assert [client.get(url).status_code for url in urls] == [404] * 3
    set_statuses(context, round_["id"], ["done"] * 4, "scored")
    assert get(client, preview)["hidden"] is False
    assert client.get(urls[1]).status_code == 200


def test_waiting_for_a_round_says_nothing_about_it(client, context):
    install(context.settings, context.sessions, "anime")
    preview = ask(client, path="Show/two.mkv", start_s=2.5, seconds=3)
    round_ = new_round(client)
    keep_busy(context)
    text = get(client, preview.json())["waits_for"]
    assert text == "It starts after the blind round that is being rendered."
    assert round_["name"] not in text
