"""Work whose model does not fit this worker's card, handed on to a card that has the memory.

A message goes to whichever card is free. When none has room now, the work stays in the database, and the next sweep
(recover.py) sends it again.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.repositories import previews, rounds
from app.services import cards
from app.services.dispatch import Dispatcher
from app.worker.context import Context
from app.worker.lease import stored


def _hand_on(
    context: Context, dispatcher: Dispatcher, engine: str, send: Callable[[int], None]
) -> None:
    card = stored(context, lambda s: cards.with_room(s, engine))
    # One message is enough: the sweeps send it again and again while that card works.
    if card is not None and dispatcher.is_empty(cards.worker_name(card)):
        send(card)


def output_fits(context: Context, dispatcher: Dispatcher, output_id: UUID) -> bool:
    """One version of a blind round."""
    engine = stored(context, lambda s: rounds.waiting_engine(s, output_id))
    if engine not in stored(context, lambda s: cards.too_large(s, context.card)):
        return True
    _hand_on(context, dispatcher, engine, lambda card: dispatcher.render_output(output_id, card))
    return False


def hand_on_previews(context: Context, dispatcher: Dispatcher) -> None:
    too_large = stored(context, lambda s: cards.too_large(s, context.card))
    for engine in (
        stored(context, lambda s: previews.waiting_for(s, too_large)) if too_large else ()
    ):
        _hand_on(context, dispatcher, engine, lambda card: dispatcher.previews(card))
