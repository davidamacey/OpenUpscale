"""Presets."""

from __future__ import annotations

from fastapi import APIRouter

from app import schemas
from app.api.deps import Config, Db
from app.services import presets

router = APIRouter(prefix="/presets", tags=["presets"])


@router.get("")
def list_presets(db: Db, settings: Config) -> list[schemas.Preset]:
    return presets.listing(db, settings)


@router.post("")
def create_preset(request: schemas.PresetRequest, db: Db, settings: Config) -> schemas.Preset:
    return presets.create(db, settings, request)


@router.post("/{preset_id}/summary")
def summarise_preset(
    preset_id: str, own: schemas.Overrides, db: Db, settings: Config
) -> schemas.PresetSummary:
    return presets.summary(db, settings, preset_id, own)


@router.put("/{preset_id}")
def update_preset(
    preset_id: str, request: schemas.PresetRequest, db: Db, settings: Config
) -> schemas.Preset:
    return presets.update(db, settings, preset_id, request)


@router.delete("/{preset_id}", status_code=204)
def delete_preset(preset_id: str, db: Db) -> None:
    presets.remove(db, preset_id)
