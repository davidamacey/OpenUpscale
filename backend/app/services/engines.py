"""The engines the app offers. Weight file names and licences come from models/manifest.tsv."""

from __future__ import annotations

from app import schemas
from app.config import Settings
from app.services import weights
from app.services.errors import Invalid

_VSR_LICENCE = "NVIDIA Video Effects SDK licence"
# id: (name, description)
ENGINES = {
    "lanczos": ("Plain resize", "No model: the control that every model has to beat."),
    "span": ("SPAN LiveAction", "Fast 2x model trained for live action."),
    "x2plus": ("Real-ESRGAN x2plus", "General 2x model: more detail, slower."),
    "x4plus": ("Real-ESRGAN x4plus", "Large 4x model: most detail, by far the slowest."),
    "anime": ("Real-ESRGAN anime video", "Small model for drawn animation."),
    "general": ("Real-ESRGAN general", "Small general model that also removes noise."),
    "vsr": ("NVIDIA VSR high", "NVIDIA Video Super Resolution, high quality."),
    "vsr-ultra": ("NVIDIA VSR ultra", "NVIDIA Video Super Resolution, highest quality."),
}


# NVIDIA's advice for its VSR; the others have none.
MIN_LINES = {"vsr": 360, "vsr-ultra": 360}


def listing(settings: Settings) -> list[schemas.Engine]:
    listed = {item.name: item for item in weights.listed(settings, weights.CORE)}
    found = []
    for engine, (name, description) in ENGINES.items():
        if item := listed.get(engine):
            licence = item.licence
            installed = weights.installed(settings, item)
        else:
            licence = _VSR_LICENCE if engine.startswith("vsr") else "none needed"
            installed = True
        found.append(
            schemas.Engine(
                id=engine,
                name=name,
                description=description,
                licence=licence,
                installed=installed,
                min_lines=MIN_LINES.get(engine, 0),
            )
        )
    return found


def require_known(engine: str) -> None:
    if engine not in ENGINES:
        raise Invalid(f"unknown engine: {engine}")


def require_installed(settings: Settings, wanted: list[str]) -> None:
    installed = {engine.id: engine.installed for engine in listing(settings)}
    for engine in wanted:
        require_known(engine)
        if not installed[engine]:
            raise Invalid(f"{ENGINES[engine][0]} is not downloaded yet")
