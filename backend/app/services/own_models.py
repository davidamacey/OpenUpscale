"""The models that the owner added with `openupscale.sh add-model`: a .safetensors and a .json file each, in own/ in
the model store. runner/add_model.py writes them after the model has made a proper picture."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import schemas
from app.config import Settings
from app.schemas_photo_values import Media

LOG = logging.getLogger("openupscale.own_models")
FOLDER = "own"
# As in runner/weights.py, and no longer than the columns of the database.
ID = re.compile(r"(?=.{1,32}$)own-[a-z0-9]+(-[a-z0-9]+)*")
MAX_MODELS = 50
MAX_RECORD_BYTES = 10_000


class OwnModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    name: str = Field(min_length=1, max_length=60)
    licence: str = Field(min_length=1, max_length=120)
    # Becomes a link on the page.
    source: str = Field(max_length=500, pattern=r"^https?://[^\s\"'<>]+$")
    scale: int = Field(ge=1, le=16)
    cost: schemas.Cost
    size_bytes: int = Field(gt=0)
    # Those from before 0.3.0 do not say it.
    media: tuple[Media, ...] = ("video",)


def _read(about: Path) -> OwnModel | None:
    try:
        if about.stat().st_size > MAX_RECORD_BYTES:
            raise ValueError("it is too long")
        model = OwnModel.model_validate_json(about.read_bytes())
        if about.with_suffix(".safetensors").stat().st_size != model.size_bytes:
            raise ValueError("the model's file has another size")
    except (OSError, ValidationError, ValueError) as error:
        LOG.warning("%s is left out: %s", about.name, error)
        return None
    return model


def listing(settings: Settings) -> dict[str, OwnModel]:
    """By id. One whose files are gone or were changed is left out."""
    records = sorted((settings.model_store_dir / FOLDER).glob("own-*.json"))
    wanted = [path for path in records if ID.fullmatch(path.stem)][:MAX_MODELS]
    found = {path.stem: _read(path) for path in wanted}
    return {engine: model for engine, model in found.items() if model}


def card(engine: str, model: OwnModel) -> schemas.Engine:
    return schemas.Engine(
        id=engine,
        name=model.name,
        scale=model.scale,
        min_lines=0,
        cost=model.cost,
        needs_gb=0,
        media=list(model.media),
        kinds=["live-action", "film", "interlaced", "black-and-white", "animation", "home-video"],
        good_for="Your own model: nobody has judged it here. Try it in a blind round.",
        weak_at="It runs in PyTorch in full precision, which is slower than the built-in models.",
        page=model.source,
        licence=model.licence,
        licence_page=None,
        state="ready",
        installed=True,
        size_bytes=model.size_bytes,
        bytes_done=0,
        note=None,
        removable=False,
    )
