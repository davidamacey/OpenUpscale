"""The queue as a whole, and its batches."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app import schemas
from app.api.deps import Config, Db, Queue
from app.services import batches, queue

router = APIRouter(tags=["queue"])


@router.get("/queue")
def queue_state(db: Db, settings: Config) -> schemas.Queue:
    return queue.report(db, settings)


@router.put("/queue")
def steer_queue(
    request: schemas.QueueRequest, db: Db, settings: Config, dispatcher: Queue
) -> schemas.Queue:
    return queue.pause(db, settings, dispatcher, request)


@router.get("/batches")
def list_batches(
    db: Db, query: Annotated[schemas.BatchQuery, Query()]
) -> schemas.Page[schemas.Batch]:
    return batches.page(db, query)


@router.post("/batches/{batch_id}/cancel")
def cancel_batch(batch_id: UUID, db: Db) -> schemas.Batch:
    return batches.cancel(db, batch_id)
