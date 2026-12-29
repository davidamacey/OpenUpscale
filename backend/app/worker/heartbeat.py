"""The worker of a card records what nvidia-smi says of it, so the API can show it."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections.abc import Callable

from kombu.exceptions import KombuError
from sqlalchemy.exc import SQLAlchemyError

from app.repositories import state
from app.services import cards
from app.worker import process
from app.worker.context import Context
from app.worker.lease import stored

LOG = logging.getLogger("openupscale.heartbeat")
EVERY_S = 15
TRIAL_TIMEOUT_S = 120
QUERY = [
    "nvidia-smi",
    "--query-gpu=uuid,name,memory.used,memory.total",
    "--format=csv,noheader,nounits",
]


def parse(report: str) -> dict:
    """Of the first card: a worker's container has only one."""
    uuid, name, used, total = (part.strip() for part in report.strip().splitlines()[0].split(","))
    return {
        "uuid": uuid,
        "name": name,
        "memory_used_mb": int(used),
        "memory_total_mb": int(total),
    }


def ask_card() -> dict | None:
    """None when it does not answer."""
    try:
        done = subprocess.run(QUERY, capture_output=True, text=True, timeout=10, check=True)
        return parse(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as error:
        LOG.warning("nvidia-smi: %s", error)
        return None


def beat(context: Context, *, busy: bool = False, starting: bool = False) -> str | None:
    """Records the card, and gives the reason why it takes nothing now (cards.record)."""
    gpu = ask_card()
    return stored(
        context, lambda s: cards.record(s, context.card, gpu, busy=busy, starting=starting)
    )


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
    stored(context, lambda s: state.save_encoders(s, context.worker, found))


def find_lacks(context: Context) -> None:
    """The models that this installation has no program for. Only the worker's image can tell."""
    script = context.settings.openupscale.parent / "runner" / "nvidia_parts.py"
    done = process.run([sys.executable, str(script), "missing"], timeout_s=TRIAL_TIMEOUT_S)
    if not done.ok:
        LOG.warning("the missing models could not be listed: %s", done.log)
        return
    found = dict(line.split("\t", 1) for line in done.log.splitlines() if "\t" in line)
    stored(context, lambda s: state.save_lacks(s, context.worker, found))


def start(context: Context, look: Callable[[], None]) -> threading.Thread:
    """Calls look, which beats, for as long as the worker runs."""
    stop = threading.Event()

    def loop() -> None:
        tried = False
        while True:
            try:
                look()
                if not tried:
                    find_lacks(context)
                    try_encoders(context)
                    tried = True
            except (SQLAlchemyError, KombuError, OSError, ValueError):
                LOG.exception("could not record the heartbeat")
            stop.wait(EVERY_S)

    thread = threading.Thread(target=loop, name="heartbeat", daemon=True)
    thread.start()
    return thread
