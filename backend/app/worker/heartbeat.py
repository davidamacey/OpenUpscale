"""The GPU worker records what nvidia-smi says, so the API can show it."""

from __future__ import annotations

import logging
import subprocess
import threading

from sqlalchemy.exc import SQLAlchemyError

from app.models import utcnow
from app.repositories import state
from app.services.system import GPU_WORKER
from app.worker.context import Context

LOG = logging.getLogger("openupscale.heartbeat")
EVERY_S = 15
QUERY = [
    "nvidia-smi",
    "--query-gpu=index,name,memory.used,memory.total",
    "--format=csv,noheader,nounits",
]


def parse(report: str) -> list[dict]:
    gpus = []
    for line in report.strip().splitlines():
        index, name, used, total = (part.strip() for part in line.split(","))
        gpus.append(
            {
                "index": int(index),
                "name": name,
                "memory_used_mb": int(used),
                "memory_total_mb": int(total),
            }
        )
    return gpus


def beat(context: Context) -> None:
    try:
        done = subprocess.run(QUERY, capture_output=True, text=True, timeout=10, check=True)
        gpus = parse(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        LOG.warning("nvidia-smi: %s", error)
        gpus = []
    with context.sessions.begin() as session:
        state.save_worker(session, GPU_WORKER, gpus, utcnow())


def start(context: Context) -> threading.Thread:
    stop = threading.Event()

    def loop() -> None:
        while True:
            try:
                beat(context)
            except SQLAlchemyError:
                LOG.exception("could not record the heartbeat")
            stop.wait(EVERY_S)

    thread = threading.Thread(target=loop, name="heartbeat", daemon=True)
    thread.start()
    return thread
