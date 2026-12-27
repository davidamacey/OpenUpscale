"""Grading a round after it is rendered: it never fails, delays or changes the round."""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from app.models import Clip, Output, OutputGrade, Round, utcnow
from app.repositories import rounds as repo
from app.services import grading, weights
from app.worker import excerpts, grade, process, recover, render
from conftest import readings
from sqlalchemy import func, select


@pytest.fixture(autouse=True)
def cpu_encoder(monkeypatch):
    monkeypatch.setenv("OPENUPSCALE_ENCODER", "x265")


def stored_round(context, engines: list[str], **values) -> UUID:
    clip = Clip(position=0, root="tv", path="Show/one.mkv", start_s=1.0, seconds=2)
    clip.outputs = [Output(label="ABC"[i], engine=e) for i, e in enumerate(engines)]
    fields = {"status": "rendering", "motion": "progressive", "height": 480, **values}
    round_ = Round(name="r", source_kind="film", held_out=False, clips=[clip], **fields)
    with context.sessions.begin() as session:
        session.add(round_)
    return round_.public_id


def load(context, round_id: UUID) -> tuple[Round, dict[str, OutputGrade]]:
    with context.sessions() as session:
        round_ = repo.get(session, round_id)
        engines = {output.id: output.engine for output in round_.clips[0].outputs}
        rows = session.scalars(select(OutputGrade))
        return round_, {engines[row.output_id]: row for row in rows}


def stand_in(monkeypatch, asked: list, **changed):
    def run(_context, request, _folder):
        asked.append(request)
        return {key: readings(**changed) for clip in request["clips"] for key in clip["versions"]}

    monkeypatch.setattr(grade, "run_grader", run)


def test_a_round_is_ready_first_and_graded_after(context, queue, grading_weights, monkeypatch):
    round_id = stored_round(context, ["lanczos", "lanczos"])
    render.render_round(context, round_id)
    round_, _ = load(context, round_id)
    assert (round_.status, round_.grade_status) == ("ready", "queued")
    grade.send_waiting(context, queue)
    assert queue.sent == [("grade_round", round_id)]

    asked: list = []
    stand_in(monkeypatch, asked, faces=None)
    for _ in range(2):  # delivered twice
        grade.grade_round(context, round_id)
    round_, found = load(context, round_id)
    assert (round_.status, round_.grade_status) == ("ready", "done")
    assert len(asked) == 1
    with context.sessions() as session:
        assert session.scalar(select(func.count()).select_from(OutputGrade)) == 2
    assert (found["lanczos"].grade, found["lanczos"].flags) == (50, [])
    assert found["lanczos"].version == grading.CURRENT_VERSION
    # Its own plain resize is the comparison, and the source's stored size goes with it.
    clip = asked[0]["clips"][0]
    assert clip["baseline"] in clip["versions"].values()
    assert clip["coded_size"] == [160, 120]


def test_the_hidden_plain_resize_has_no_row_and_no_engine_is_named(
    client, context, grading_weights, monkeypatch
):
    round_id = stored_round(context, ["span", "vsr"], status="ready", grade_status="queued")
    asked: list = []
    stand_in(monkeypatch, asked)
    grade.grade_round(context, round_id)
    round_, found = load(context, round_id)
    assert round_.grade_status == "done"
    assert set(found) == {"span", "vsr"}
    clip = asked[0]["clips"][0]
    baseline = context.settings.work_dir / "rounds" / str(round_id) / str(round_.clips[0].public_id)
    assert clip["baseline"] == str(baseline / "baseline.mp4")
    assert (baseline / "baseline.mp4").is_file()
    assert not any(name in json.dumps(asked) for name in ("span", "vsr", "lanczos", "rank"))
    assert client.get(f"/api/outputs/{round_.clips[0].public_id}/video").status_code == 404


def failing(monkeypatch, how: str) -> None:
    done = {
        "crashes": process.Done(1, "Traceback"),
        "is out of time": process.Done(124, "stopped: took longer"),
        "writes nothing": process.Done(0, ""),
    }
    monkeypatch.setattr(grade.process, "run", lambda *_, **__: done[how])


@pytest.mark.parametrize("how", ["crashes", "is out of time", "writes nothing"])
def test_a_grader_that_fails_leaves_the_round_usable(
    client, context, grading_weights, monkeypatch, caplog, how
):
    round_id = stored_round(context, ["lanczos", "span"], status="ready", grade_status="queued")
    round_, _ = load(context, round_id)
    source = context.settings.work_dir / "rounds" / str(round_id) / str(round_.clips[0].public_id)
    excerpts.cut_excerpt(context, round_.clips[0], "progressive", source)
    failing(monkeypatch, how)
    grade.grade_round(context, round_id)
    round_, found = load(context, round_id)
    assert (round_.status, round_.grade_status, found) == ("ready", "failed", {})
    assert "was not graded" in caplog.text
    scores = [{"output_id": str(o.public_id), "rank": 1} for o in round_.clips[0].outputs]
    saved = client.put(f"/api/rounds/{round_id}/scores", json={"scores": scores})
    assert saved.status_code == 200
    assert saved.json()["grade_status"] == "failed"


def test_a_real_child_process_is_started_and_its_error_is_kept(context, grading_weights, caplog):
    """The test machine has no torch: the grader itself must fail, and only the grade with it."""
    round_id = stored_round(context, ["lanczos"], status="rendering")
    render.render_round(context, round_id)
    grade.grade_round(context, round_id)
    round_, found = load(context, round_id)
    assert (round_.status, round_.grade_status, found) == ("ready", "failed", {})
    assert "the grader stopped with code 1" in caplog.text


def test_an_unexpected_error_does_not_leave_the_round_waiting(context, monkeypatch):
    round_id = stored_round(context, ["lanczos"], status="ready", grade_status="queued")
    monkeypatch.setattr(grade, "_grade", lambda *_: [].pop())
    with pytest.raises(IndexError):
        grade.grade_round(context, round_id)
    assert load(context, round_id)[0].grade_status == "failed"


def test_grading_gives_way_to_a_round_that_waits(context, queue, grading_weights, monkeypatch):
    round_id = stored_round(context, ["lanczos"])
    render.render_round(context, round_id)
    waiting = []

    def run(_command, *, should_stop, **_):
        assert should_stop() is False
        waiting.append(stored_round(context, ["lanczos"]))
        assert should_stop() is True
        return process.Done(-15, "", stopped=True)

    # Its own patch: monkeypatch.undo() would also drop the settings that keep tests off the graphics card.
    with monkeypatch.context() as patch:
        patch.setattr(grade.process, "run", run)
        grade.grade_round(context, round_id)
        assert load(context, round_id)[0].grade_status == "queued"
        # A second try before that round is done does not even start.
        grade.grade_round(context, round_id)
        assert len(waiting) == 1
        assert load(context, round_id)[0].grade_status == "queued"
    render.render_round(context, waiting[0])
    grade.send_waiting(context, queue)
    assert queue.sent == [("grade_round", round_id), ("grade_round", waiting[0])]


def test_without_weights_or_when_switched_off_nothing_is_graded(client, context, queue):
    round_id = stored_round(context, ["lanczos"])
    render.render_round(context, round_id)
    assert load(context, round_id)[0].grade_status == "off"
    grade.send_waiting(context, queue)
    grade.grade_round(context, round_id)
    assert queue.sent == []
    assert load(context, round_id)[0].grade_status == "off"
    assert client.get("/api/system").json()["grading"] == {
        "status": "not-installed",
        "faces": "off",
    }


def test_a_failed_round_is_not_graded(context, grading_weights):
    round_id = stored_round(context, ["lanczos"])
    (context.settings.media_dir / "tv/Show/one.mkv").unlink()
    render.render_round(context, round_id)
    assert load(context, round_id)[0].grade_status == "off"


def test_an_interrupted_grade_is_queued_again(context, queue):
    round_id = stored_round(context, ["lanczos"], status="scored", grade_status="running")
    recover.gpu(context, queue, utcnow())
    assert ("grade_round", round_id) in queue.sent
    assert load(context, round_id)[0].grade_status == "queued"


def test_faces_are_compared_only_when_asked_for(context, grading_weights, monkeypatch):
    commands = []

    def run(command, **_):
        commands.append(command)
        return process.Done(1, "")

    monkeypatch.setattr(process, "run", run)
    assert weights.wanted_groups(context.settings) == ["core", "grading"]
    with pytest.raises(grade.GradeError):
        grade.run_grader(context, {"clips": []}, context.settings.work_dir / "g")
    assert "--faces" not in commands[-1]
