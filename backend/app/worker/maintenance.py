"""The GPU smoke test and the weight download."""

from __future__ import annotations

from app.models import utcnow
from app.repositories import state
from app.services import engines, weights
from app.worker import process
from app.worker.context import Context
from app.worker.lease import closed_on_error, stored, tried

SMOKE_TIMEOUT_S = 3600
DOWNLOAD_TIMEOUT_S = 4 * 3600


def _run(context: Context, kind: str, command: list[str], timeout_s: float) -> None:
    if not stored(context, lambda s: state.claim_task(s, kind, utcnow())):
        return

    def progress(log: str) -> None:
        # Called every few seconds while the command runs, so it is the heartbeat too.
        tried(
            context,
            lambda s: state.update_task(s, kind, log=log, heartbeat_at=utcnow()),
            otherwise=None,
        )

    def close(status: str, log: str) -> None:
        stored(
            context,
            lambda s: state.update_task(s, kind, status=status, log=log, heartbeat_at=None),
        )

    with closed_on_error(lambda: close("failed", "stopped by an unexpected error")):
        try:
            done = process.run(
                command,
                timeout_s=timeout_s,
                env={"MODEL_STORE_DIR": str(context.settings.model_store_dir)},
                on_log=progress,
            )
        except OSError as error:
            close("failed", str(error))
        else:
            close("done" if done.ok else "failed", done.log)


def smoke(context: Context) -> None:
    """Card 0 is the only card the worker container sees."""
    tested = [e.id for e in engines.listing(context.settings) if e.installed and e.id != "lanczos"]
    script = context.settings.repo_root / "scripts" / "gpu_smoke.sh"
    _run(context, "smoke", [str(script), "0", *tested], SMOKE_TIMEOUT_S)


def download(context: Context) -> None:
    script = context.settings.repo_root / "scripts" / "fetch_models.sh"
    groups = [weights.CORE]
    if context.settings.ai_grade:
        groups.append(weights.GRADING)
        if context.settings.ai_grade_faces:
            groups.append(weights.GRADING_FACES)
    _run(context, "download", [str(script), *groups], DOWNLOAD_TIMEOUT_S)
