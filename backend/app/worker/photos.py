"""The photos of a card, in a thread beside its videos: a film takes hours, and a photo seconds.

It looks into the database for work and gives it to one program (photo_program.py), a few photos ahead, so that one is
read while another is on the card. The program goes when there was no work for a while, and with it the model.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import utcnow
from app.repositories import photos as repo
from app.repositories import state
from app.services import cards, queue
from app.services.errors import ServiceError
from app.worker import heartbeat, photo_work
from app.worker.context import Context
from app.worker.lease import RENEW_EVERY_S, closed_on_error, stored, tried
from app.worker.photo_program import Empty, Program
from app.worker.photo_work import Piece

LOG = logging.getLogger("openupscale.photos")
AHEAD = 4
LOOK_EVERY_S = 2.0
# While some are on their way: their answers come between.
LOOK_BUSY_S = 0.5
KEEP_MODEL_S = 60.0
# After the program did not start or ended by itself.
REST_S = 60.0


@dataclass
class _Open:
    piece: Piece
    begun: bool = False


class Lane:
    def __init__(self, context: Context) -> None:
        self._context = context
        # On the disk of the results, so that a finished one is only moved.
        self._folder = context.settings.output_dir / ".staging" / f"photos.{context.worker}"
        self._program: Program | None = None
        self._open: dict[str, _Open] = {}
        self._renewed = self._worked = 0.0
        self._rests_until = 0.0

    def turn(self, stop: threading.Event) -> None:
        """Take what there is room for, and wait a moment for answers."""
        self._take()
        drew = not self._open and photo_work.draw_waiting_original(self._context)
        if self._program:
            self._hear(LOOK_BUSY_S if self._open or drew else LOOK_EVERY_S)
        elif not drew:
            stop.wait(LOOK_EVERY_S)
        self._renew()
        if self._program and not self._open and time.monotonic() - self._worked > KEEP_MODEL_S:
            self.end()

    def end(self) -> None:
        """Without the program. What was open is found again by the sweep, when its lease has run out."""
        program, self._program = self._program, None
        self._open.clear()
        if program:
            program.end()
        shutil.rmtree(self._folder, ignore_errors=True)

    def _take(self) -> None:
        room = AHEAD - len(self._open)
        if room <= 0 or time.monotonic() < self._rests_until:
            return
        enabled, waits, with_jobs, needed_mb = stored(self._context, self._look)
        if not enabled and not self._open:
            self.end()
        if not enabled or not waits or not (self._program or _has_room(needed_mb)):
            return
        for piece in photo_work.claim(self._context, room, with_jobs):
            self._give(piece)

    def _look(self, session: Session) -> tuple[bool, bool, bool, int]:
        """(the card is on, something waits for it, jobs too, memory to be free)."""
        row = state.worker(session, self._context.worker)
        with_jobs = queue.blocked(session, self._context.settings, "photo") is None
        waits = repo.any_waiting(session, self._context.card if with_jobs else None)
        return row is None or row.enabled, waits, with_jobs, cards.photos_need_mb(session)

    def _give(self, piece: Piece) -> None:
        if self._program is None:
            shutil.rmtree(self._folder, ignore_errors=True)
            for name in ("work", "made"):
                (self._folder / name).mkdir(parents=True)
            self._program = Program(self._context.settings, self._folder / "work")
        name = uuid.uuid4().hex
        self._open[name] = _Open(piece)
        self._worked = time.monotonic()
        # The program gives it the extension of what it writes.
        self._program.give(
            {**piece.ask, "id": name, "target": str(self._folder / f"made/{name}.png")}
        )

    def _hear(self, wait_s: float) -> None:
        """All answers there are. The leases are renewed in between, since storing one can take seconds."""
        assert self._program
        while True:
            try:
                answer = self._program.answer(wait_s)
            except Empty:
                return
            if answer is None:
                self._fallen()
                return
            self._store(answer)
            self._renew()
            wait_s = 0

    def _store(self, answer: dict) -> None:
        one = self._open.get(answer["id"])
        if one is None:
            LOG.warning("an answer to nothing: %s", answer)
            return
        self._worked = time.monotonic()
        if answer["state"] == "started":
            one.begun = True
            one.piece.began()
            return
        del self._open[answer["id"]]
        try:
            with closed_on_error(lambda: one.piece.failed(photo_work.UNEXPECTED)):
                self._settle(one, answer)
        finally:
            if made := answer.get("target"):
                Path(made).unlink(missing_ok=True)

    def _settle(self, one: _Open, answer: dict) -> None:
        if answer["state"] == "done":
            # A cancelled one too: it then says that it can be tried again, and publishes nothing.
            one.piece.done(answer)
        elif one.begun:
            one.piece.failed(answer["note"])
        else:
            # Nothing is wrong with a photo that was not opened.
            LOG.warning("%s", answer["note"])
            one.piece.dropped()

    def _fallen(self) -> None:
        LOG.error("the program that enlarges photos ended, next try in %g s", REST_S)
        left = [one.piece for one in self._open.values()]
        self.end()
        self._rests_until = time.monotonic() + REST_S
        for piece in left:
            piece.dropped()

    def _renew(self) -> None:
        if not self._open or time.monotonic() - self._renewed < RENEW_EVERY_S:
            return
        now, worker = utcnow(), self._context.worker
        for table in {one.piece.table for one in self._open.values()}:
            ids = {one.piece.row for one in self._open.values() if one.piece.table is table}
            tried(self._context, lambda s, t=table, i=ids: repo.renew(s, t, i, worker, now), None)
        self._renewed = time.monotonic()


def _has_room(needed_mb: int) -> bool:
    """Asked before the program starts. A video may be on the card: its memory is taken then, and the rest counts."""
    gpu = heartbeat.ask_card()
    return gpu is not None and gpu["memory_total_mb"] - gpu["memory_used_mb"] >= needed_mb


def run(lane: Lane, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            lane.turn(stop)
        except (SQLAlchemyError, ServiceError, OSError, ValueError, LookupError, TypeError):
            LOG.exception("the photos stopped, starting again")
            lane.end()
            stop.wait(LOOK_EVERY_S)
    lane.end()


def start(context: Context) -> threading.Thread:
    args = (Lane(context), threading.Event())
    thread = threading.Thread(target=run, args=args, name="photos", daemon=True)
    thread.start()
    return thread
