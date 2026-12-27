"""The original excerpt beside the versions: the source's own pixels, in step with every version."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from uuid import UUID

import pytest
from app.models import utcnow
from app.repositories import rounds as repo
from app.services.rounds import original_path, review_path
from app.worker import cleanup, excerpts, originals, recover, render
from test_worker_render import stored_round, streams


@pytest.fixture(autouse=True)
def cpu_encoder(monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True, timeout=60)


def clip_of(context, round_id: UUID):
    with context.sessions() as session:
        return repo.get(session, round_id).clips[0]


def make_old(context, round_id: UUID) -> Path:
    """As a round from before originals were made, after the sweep: only the versions are there."""
    path = original_path(context.settings, round_id, clip_of(context, round_id).public_id)
    path.unlink()
    with context.sessions.begin() as session:
        repo.get(session, round_id).clips[0].original_status = "queued"
    cleanup.clean(context, utcnow())
    return path


def mean_yuv(path: Path) -> list[float]:
    """Mean luma and chroma of the first picture, as stored."""
    done = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-frames:v", "1", "-vf",
         "signalstats,metadata=print:file=-", "-f", "null", "-"],
        capture_output=True, check=True, text=True, timeout=60,
    )  # fmt: skip
    found = dict(re.findall(r"signalstats\.([YUV]AVG)=([\d.]+)", done.stdout))
    return [float(found[name]) for name in ("YAVG", "UAVG", "VAVG")]


@pytest.mark.parametrize("motion", ["auto", "bob"])
def test_the_original_is_the_source_in_step_with_the_versions(context, motion):
    round_id = stored_round(context, motion, ["lanczos"])
    render.render_round(context, round_id)
    clip = clip_of(context, round_id)
    assert clip.original_status == "done"
    path = original_path(context.settings, round_id, clip.public_id)
    assert path.stat().st_mtime == 0
    version = review_path(context.settings, round_id, clip.outputs[0].public_id)
    mine, theirs = streams(path), streams(version)
    for key in ("nb_read_frames", "r_frame_rate", "codec_name", "pix_fmt", "color_space"):
        assert mine["video"][key] == theirs["video"][key], key
    assert (mine["video"]["width"], mine["video"]["height"]) == (160, 120)
    assert mine["audio"]["codec_name"] == "aac"


def test_the_original_has_the_colours_of_the_versions(context):
    source = context.settings.media_dir / "tv/Show/one.mkv"
    ffmpeg("-f", "lavfi", "-i", "color=0xC03018:size=160x120:rate=25:duration=4",
           "-c:v", "mpeg4", "-q:v", "4", str(source))  # fmt: skip
    round_id = stored_round(context, "progressive", ["lanczos"])
    render.render_round(context, round_id)
    clip = clip_of(context, round_id)
    mine = mean_yuv(original_path(context.settings, round_id, clip.public_id))
    assert mine == pytest.approx(
        mean_yuv(review_path(context.settings, round_id, clip.outputs[0].public_id)), abs=1
    )
    # Not simply the stored values under another name.
    assert mine != pytest.approx(mean_yuv(source), abs=3)


def test_the_original_keeps_the_shape_of_dvd_pixels(context):
    source = context.settings.media_dir / "tv/Show/one.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=720x480:rate=25:duration=4", "-vf", "setsar=8/9",
           "-c:v", "mpeg4", "-q:v", "4", str(source))  # fmt: skip
    round_id = stored_round(context, "progressive", ["lanczos"])
    render.render_round(context, round_id)
    clip = clip_of(context, round_id)
    video = streams(original_path(context.settings, round_id, clip.public_id))["video"]
    assert (video["width"], video["height"]) == (720, 480)
    assert video["sample_aspect_ratio"] == "8:9"


def test_an_old_round_gets_its_original_from_the_source(context, queue):
    round_id = stored_round(context, "bob", ["lanczos"])
    render.render_round(context, round_id)
    path = make_old(context, round_id)

    recover.gpu(context, queue, utcnow())
    assert queue.sent == [("make_originals", round_id)]
    originals.make_originals(context, round_id)
    clip = clip_of(context, round_id)
    assert clip.original_status == "done"
    assert streams(path)["video"]["nb_read_frames"] == "100"
    left = {p.name for p in path.parent.iterdir()}
    assert left == {path.name, f"{clip.outputs[0].public_id}.mp4"}

    queue.sent.clear()
    recover.gpu(context, queue, utcnow())
    assert queue.sent == []
    cleanup.clean(context, utcnow())
    assert path.is_file()


def test_an_old_round_keeps_the_timing_it_was_judged_with(context, monkeypatch):
    """Motion detection may have changed since: the versions decide, not today's answer."""
    round_id = stored_round(context, "auto", ["lanczos"])
    render.render_round(context, round_id)
    path = make_old(context, round_id)
    monkeypatch.setattr(excerpts, "detect", lambda *_args: ("bob", "tff"))
    originals.make_originals(context, round_id)
    video = streams(path)["video"]
    assert (video["nb_read_frames"], video["r_frame_rate"]) == ("50", "25/1")


def test_a_failed_original_does_not_fail_the_round(context, monkeypatch, client, queue):
    def failing(*_args):
        raise excerpts.RenderError("boom")

    round_id = stored_round(context, "progressive", ["lanczos"])
    with monkeypatch.context() as patch:
        patch.setattr(excerpts, "make_original", failing)
        render.render_round(context, round_id)
    assert clip_of(context, round_id).original_status == "failed"
    shown = client.get(f"/api/rounds/{round_id}").json()
    assert shown["status"] == "ready"
    assert shown["clips"][0]["original"] == {"status": "failed", "video_url": None}

    again = client.post(f"/api/rounds/{round_id}/originals").json()
    assert again["clips"][0]["original"]["status"] == "queued"
    assert queue.sent == [("make_originals", round_id)]


def test_a_missing_source_leaves_the_round_as_it_was(context):
    round_id = stored_round(context, "progressive", ["lanczos"])
    render.render_round(context, round_id)
    make_old(context, round_id)
    (context.settings.media_dir / "tv/Show/one.mkv").unlink()
    originals.make_originals(context, round_id)
    with context.sessions() as session:
        round_ = repo.get(session, round_id)
    assert (round_.status, round_.error) == ("ready", None)
    assert round_.clips[0].original_status == "failed"


def test_the_original_is_never_an_entry(context, client):
    round_id = stored_round(context, "progressive", ["lanczos"])
    render.render_round(context, round_id)
    clip = client.get(f"/api/rounds/{round_id}").json()["clips"][0]
    assert [o["label"] for o in clip["outputs"]] == ["A"]
    assert clip["original"]["status"] == "done"
    assert "lanczos" not in json.dumps(clip)
    video = client.get(clip["original"]["video_url"])
    assert (video.status_code, video.headers["content-type"]) == (200, "video/mp4")
    score = {"rank": 1, "output_id": clip["id"]}
    assert client.put(f"/api/rounds/{round_id}/scores", json={"scores": [score]}).status_code == 400


def test_the_original_is_not_shown_while_the_round_is_rendered(context, client):
    round_id = stored_round(context, "progressive", ["lanczos"])
    clip = clip_of(context, round_id)
    path = original_path(context.settings, round_id, clip.public_id)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x")
    with context.sessions.begin() as session:
        repo.get(session, round_id).clips[0].original_status = "done"
    shown = client.get(f"/api/rounds/{round_id}").json()["clips"][0]["original"]
    assert shown == {"status": "queued", "video_url": None}
    assert client.get(f"/api/clips/{clip.public_id}/original").status_code == 404
