"""The GPU worker records what nvidia-smi says, so the API can show it."""

from __future__ import annotations

import logging
import subprocess
import threading

from sqlalchemy.exc import SQLAlchemyError

from app.models import utcnow
from app.repositories import state
from app.services.options import GPU_WORKER
from app.worker import process
from app.worker.context import Context
from app.worker.lease import stored

LOG = logging.getLogger("openupscale.heartbeat")
EVERY_S = 15
TRIAL_TIMEOUT_S = 120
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


def try_encoders(context: Context) -> None:
    """What the card and its driver can really encode, found out by doing it."""
    done = process.run([str(context.settings.openupscale), "encoders"], timeout_s=TRIAL_TIMEOUT_S)
    if not done.ok:
        LOG.warning("the encoders could not be tried: %s", done.log)
        return
    found = [
        {"codec": codec, "bits": int(bits), "encoder": encoder, "works": works == "yes"}
        for codec, bits, encoder, works in (line.split() for line in done.log.splitlines())
    ]
    stored(context, lambda s: state.save_encoders(s, GPU_WORKER, found))


def start(context: Context) -> threading.Thread:
    stop = threading.Event()

    def loop() -> None:
        tried = False
        while True:
            try:
                beat(context)
                if not tried:
                    try_encoders(context)
                    tried = True
            except (SQLAlchemyError, OSError, ValueError):
                LOG.exception("could not record the heartbeat")
            stop.wait(EVERY_S)

    thread = threading.Thread(target=loop, name="heartbeat", daemon=True)
    thread.start()
    return thread
