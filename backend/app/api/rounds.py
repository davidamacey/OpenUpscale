"""Blind rounds, their videos, results and profiles."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app import schemas
from app.api.deps import Config, Db, Queue
from app.services import agreement, results, rounds

router = APIRouter(tags=["judge"])
VIDEO = {200: {"content": {"video/mp4": {}}}, 206: {"content": {"video/mp4": {}}}}
Limit = Annotated[int, Query(ge=1, le=25)]


@router.post("/rounds")
def create_round(
    request: schemas.RoundRequest, db: Db, settings: Config, queue: Queue
) -> schemas.Round:
    return rounds.create(db, settings, queue, request)


@router.get("/rounds")
def list_rounds(
    db: Db, cursor: UUID | None = None, limit: Limit = 25
) -> schemas.Page[schemas.RoundSummary]:
    return rounds.page(db, cursor, limit)


@router.get("/rounds/{round_id}")
def get_round(round_id: UUID, db: Db) -> schemas.Round:
    return rounds.get(db, round_id)


@router.post("/rounds/{round_id}/cancel")
def cancel_round(round_id: UUID, db: Db) -> schemas.Round:
    return rounds.cancel(db, round_id)


@router.put("/rounds/{round_id}/scores")
def put_scores(round_id: UUID, scores: schemas.Scores, db: Db) -> schemas.Round:
    return rounds.score(db, round_id, scores)


@router.post("/rounds/{round_id}/originals")
def retry_originals(round_id: UUID, db: Db, queue: Queue) -> schemas.Round:
    return rounds.retry_originals(db, queue, round_id)


@router.get("/clips/{clip_id}/original", response_class=FileResponse, responses=VIDEO)
def original_video(clip_id: UUID, db: Db, settings: Config) -> FileResponse:
    path = rounds.original_file(db, settings, clip_id)
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private"})


@router.get("/outputs/{output_id}/video", response_class=FileResponse, responses=VIDEO)
def output_video(output_id: UUID, db: Db, settings: Config) -> FileResponse:
    path = rounds.video_file(db, settings, output_id)
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private"})


@router.get("/results")
def result_list(db: Db) -> list[schemas.Result]:
    return results.listing(db)


@router.get("/results/agreement")
def agreement_list(db: Db) -> list[schemas.Agreement]:
    return agreement.listing(db)


@router.get("/profiles")
def profile_list(db: Db) -> list[schemas.Profile]:
    return results.profiles(db)


@router.put("/profiles/{source_kind}")
def put_profile(
    source_kind: schemas.SourceKind, request: schemas.ProfileRequest, db: Db
) -> schemas.Profile:
    return results.set_profile(db, source_kind, request)
