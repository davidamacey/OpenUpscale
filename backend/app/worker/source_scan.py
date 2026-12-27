"""Measure videos, so that settings can be suggested. Reads a few seconds at five places, on the CPU: the downloader
runs this, so that nobody waits for a card."""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

from app.models import MediaScan, utcnow
from app.repositories import scans as repo
from app.services import media
from app.services.errors import ServiceError
from app.worker import process
from app.worker.context import Context
from app.worker.lease import Lease, closed_on_error, stored

LOG = logging.getLogger("openupscale.scans")
STEP_TIMEOUT_S = 10 * 60
MOTION = re.compile(r"^(progressive|ivtc|match|bob) (?:tff|bff)$", re.MULTILINE)


class ScanError(Exception):
    pass


def run_waiting(context: Context) -> None:
    while row := stored(context, lambda s: repo.claim_next(s, utcnow())):
        _scan(context, row)


def _scan(context: Context, row: MediaScan) -> None:
    lease = Lease(context, lambda s, now: repo.renew(s, row.id, now))

    def close(status: str, found: dict | None = None) -> None:
        stored(context, lambda s: repo.finish(s, row.id, status, found))

    with closed_on_error(lambda: close("failed")):
        try:
            source = media.resolve_video(context.settings, row.root, row.path)
            found = {"motion": _motion(context, source, lease)} | _numbers(context, source, lease)
        except (ScanError, ServiceError, OSError, ValueError):
            LOG.exception("%s/%s was not measured", row.root, row.path)
            close("failed")
        else:
            close("done", found)


def _run(context: Context, command: list[str], lease: Lease) -> str:
    env = {"PYTHONPATH": str(context.settings.repo_root)}
    done = process.run(command, timeout_s=STEP_TIMEOUT_S, env=env, should_stop=lease.lost)
    if not done.ok:
        raise ScanError(done.log)
    return done.log


def _motion(context: Context, source: Path, lease: Lease) -> str:
    """As openupscale.sh finds it."""
    script = context.settings.repo_root / "scripts/motion.sh"
    command = ["bash", "-c", 'source "$1" && detect_motion "$2"', "bash", str(script), str(source)]
    said = _run(context, command, lease)
    if found := MOTION.search(said):
        return found[1]
    raise ScanError(f"no motion type in:\n{said}")


def _numbers(context: Context, source: Path, lease: Lease) -> dict[str, float | None]:
    said = _run(context, [sys.executable, "-m", "grader.source", str(source)], lease)
    return json.loads(said.strip().splitlines()[-1])
