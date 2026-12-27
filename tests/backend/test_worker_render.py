"""The render pipeline on generated clips, with the real openupscale.sh and the model-free engine."""

from __future__ import annotations

import json
import subprocess
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from uuid import UUID

import pytest
from app.models import Clip, Output, Round
from app.repositories import rounds as repo
from app.services.rounds import review_path
from app.worker import excerpts
from conftest import render_round


@pytest.fixture(autouse=True)
def cpu_encoder(monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")


def stored_round(context, motion: str, engines: list[str]) -> UUID:
    clip = Clip(position=0, root="tv", path="Show/one.mkv", start_s=1.0, seconds=2)
    clip.outputs = [Output(label="ABC"[i], engine=e) for i, e in enumerate(engines)]
    round_ = Round(
        name="r",
        source_kind="film",
        held_out=False,
        height=480,
        motion=motion,
        status="rendering",
        clips=[clip],
    )
    with context.sessions.begin() as session:
        session.add(round_)
    return round_.public_id


def streams(path: Path) -> dict:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        check=True,
        timeout=60,
    )
    return {s["codec_type"]: s for s in json.loads(done.stdout)["streams"]}


def keyframe_gap(path: Path) -> int:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=key_frame",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    keys = [i for i, line in enumerate(done.stdout.split()) if line.startswith("1")]
    return max(b - a for a, b in pairwise(keys))


@pytest.mark.parametrize(("motion", "frames", "rate"), [("auto", 50, "25/1"), ("bob", 100, "50/1")])
def test_review_copies_of_a_clip_are_in_step(context, motion, frames, rate):
    round_id = stored_round(context, motion, ["lanczos", "lanczos"])
    render_round(context, round_id)
    with context.sessions() as session:
        round_ = repo.get(session, round_id)
    assert round_.status == "ready"
    assert round_.clips[0].frame_rate == float(Fraction(rate))
    seen, sizes = [], set()
    for output in round_.clips[0].outputs:
        path = review_path(context.settings, round_id, output.public_id)
        assert path.stat().st_mtime == 0, "the file time would tell the render order"
        found = streams(path)
        video = found["video"]
        assert (video["codec_name"], video["height"], video["pix_fmt"]) == ("h264", 480, "yuv420p")
        assert (video["nb_read_frames"], video["r_frame_rate"]) == (str(frames), rate)
        assert found["audio"]["codec_name"] == "aac"
        sizes.add((video["width"], video["height"]))
        assert keyframe_gap(path) <= 12
        seen.append((video["duration"], found["audio"]["duration"]))
    assert len(set(seen)) == 1
    assert len(sizes) == 1


def test_a_failed_engine_fails_the_round_but_not_the_others(context):
    # span's weight file here is not a model, and there is no GPU runner to call.
    round_id = stored_round(context, "progressive", ["lanczos", "span"])
    original = excerpts.render_engine

    def failing(ctx, excerpt, engine, height, folder):
        if engine == "span":
            raise excerpts.RenderError("boom")
        return original(ctx, excerpt, engine, height, folder)

    excerpts.render_engine = failing
    try:
        render_round(context, round_id)
    finally:
        excerpts.render_engine = original
    with context.sessions() as session:
        round_ = repo.get(session, round_id)
    assert round_.status == "failed"
    assert {o.engine: o.status for o in round_.clips[0].outputs} == {
        "lanczos": "done",
        "span": "failed",
    }


def test_a_missing_source_fails_the_round(context):
    round_id = stored_round(context, "progressive", ["lanczos", "lanczos"])
    (context.settings.media_dir / "tv/Show/one.mkv").unlink()
    render_round(context, round_id)
    with context.sessions() as session:
        assert repo.get(session, round_id).status == "failed"
