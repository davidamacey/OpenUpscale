"""Grade a finished round by machine. The round can be judged before, during and without this.

Grading gives way: when a round is waiting to be rendered it stops, and starts again after that round. A round
that lost its worker does not block it for ever: the sweep (recover.py) has it rendered again. Whatever
goes wrong only sets grade_status to failed and logs why.
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.db import AWAY
from app.models import Clip, OutputGrade, Round, utcnow
from app.repositories import grades
from app.repositories import rounds as rounds_repo
from app.services import grading, probe, weights
from app.services.dispatch import Dispatcher
from app.services.errors import ServiceError, Unavailable
from app.services.rounds import review_path
from app.worker import excerpts, process
from app.worker.context import Context
from app.worker.lease import Lease, closed_on_error, stored, tried

LOG = logging.getLogger("openupscale.grade")
GRADE_TIMEOUT_S = 30 * 60
PLAIN_RESIZE = "lanczos"


class GradeError(Exception):
    pass


def send_waiting(context: Context, dispatcher: Dispatcher) -> None:
    """Queue every round that waits for a grade, unless a version has to be made first: grading gives way to it. A
    task too many is harmless: each one claims its round."""
    with context.sessions() as session:
        waiting = [] if rounds_repo.any_waiting(session) else grades.waiting_ids(session)
    for round_id in waiting:
        try:
            dispatcher.grade_round(round_id)
        except Unavailable:
            LOG.exception("round %s will be graded later", round_id)
            return


def grade_round(context: Context, round_id: UUID) -> None:
    if not stored(context, lambda s: grades.claim(s, round_id, context.worker, utcnow())):
        return
    round_ = stored(context, lambda s: rounds_repo.get(s, round_id))
    lease = Lease(context, lambda s, now: grades.renew(s, round_.id, context.worker, now))
    own = replace(context, should_stop=lambda: lease.lost() or _round_waits(context))
    # The page must not wait for a grade that never comes.
    with closed_on_error(lambda: _close(context, round_, "failed", [])):
        try:
            found = _grade(own, round_)
        except process.Stopped:
            LOG.info("round %s gives way to a round that waits", round_id)
            _close(context, round_, "queued", [])
        except (GradeError, excerpts.RenderError, ServiceError, OSError, KeyError, ValueError):
            LOG.exception("round %s was not graded", round_id)
            _close(context, round_, "failed", [])
        else:
            _close(context, round_, "done", found)


def _close(context: Context, round_: Round, status: str, found: list[OutputGrade]) -> None:
    try:
        stored(context, lambda s: grades.finish(s, round_.id, context.worker, status, found))
    except AWAY:
        raise
    except SQLAlchemyError:
        LOG.exception("the grades of round %s could not be stored", round_.public_id)
        stored(context, lambda s: grades.finish(s, round_.id, context.worker, "failed", []))


def _round_waits(context: Context) -> bool:
    return tried(context, rounds_repo.any_waiting, otherwise=False)


def _baseline(context: Context, round_: Round, clip: Clip, folder: Path) -> Path:
    """The plain resize of the clip: the round's own, or a hidden one that has no row and no URL."""
    for output in clip.outputs:
        if output.engine == PLAIN_RESIZE:
            return review_path(context.settings, round_.public_id, output.public_id)
    target = folder / "baseline.mp4"
    if not target.is_file():
        excerpt = excerpts.cut_excerpt(context, clip, round_.motion, folder)
        own = folder / "baseline"
        made = excerpts.render_engine(context, excerpt, PLAIN_RESIZE, round_.height, own)
        excerpts.review_copy(context, excerpt, made.file, target)
        shutil.rmtree(own, ignore_errors=True)
    return target


def _coded_size(folder: Path) -> list[int]:
    streams = probe.ffprobe(folder / "source" / "excerpt.mkv")["streams"]
    return next([s["width"], s["height"]] for s in streams if s["codec_type"] == "video")


def _request(context: Context, round_: Round) -> dict:
    """What the grader is told: files and output ids, never an engine or a rank."""
    clips = []
    for clip in round_.clips:
        if context.should_stop():
            raise process.Stopped("between two clips")
        folder = context.settings.work_dir / "rounds" / str(round_.public_id) / str(clip.public_id)
        baseline = _baseline(context, round_, clip, folder)
        files = {
            str(output.public_id): str(
                review_path(context.settings, round_.public_id, output.public_id)
            )
            for output in clip.outputs
        }
        clips.append(
            {"baseline": str(baseline), "coded_size": _coded_size(folder), "versions": files}
        )
    return {"clips": clips}


def run_grader(context: Context, request: dict, folder: Path) -> dict[str, dict]:
    """The grader as a child process, so the GPU memory is free afterwards. Returns readings by output id."""
    folder.mkdir(parents=True, exist_ok=True)
    asked, report = folder / "request.json", folder / "report.json"
    asked.write_text(json.dumps(request))
    report.unlink(missing_ok=True)
    command = [
        sys.executable, "-m", "grader.grade_clips", "--request", str(asked), "--report", str(report),
        "--models", str(context.settings.model_store_dir),
    ]  # fmt: skip
    if stored(context, lambda s: weights.grading(s, context.settings)).faces == "ready":
        command.append("--faces")
    done = process.run(
        command,
        timeout_s=GRADE_TIMEOUT_S,
        env={"PYTHONPATH": str(context.settings.repo_root), "HF_HUB_OFFLINE": "1"},
        should_stop=context.should_stop,
    )
    if done.stopped:
        raise process.Stopped("grading")
    if not done.ok:
        raise GradeError(f"the grader stopped with code {done.code}:\n{done.log}")
    if done.log:
        LOG.warning("the grader said:\n%s", done.log)
    return json.loads(report.read_text())["versions"]


def _grade(context: Context, round_: Round) -> list[OutputGrade]:
    rules = grading.load_rules()
    work = (
        context.settings.work_dir / "rounds" / str(round_.public_id) / f"grading.{context.worker}"
    )
    readings = run_grader(context, _request(context, round_), work)
    found = []
    for clip in round_.clips:
        for output in clip.outputs:
            own = readings[str(output.public_id)]
            metrics = {name: own[name] for name in rules.metrics if name in own}
            grade, flags = grading.score(metrics, rules)
            if grade is None:
                LOG.warning("output %s has no grade: a measurement failed", output.public_id)
            found.append(
                OutputGrade(
                    output_id=output.id,
                    version=rules.version,
                    grade=grade,
                    flags=flags,
                    metrics=metrics,
                )
            )
    return found
