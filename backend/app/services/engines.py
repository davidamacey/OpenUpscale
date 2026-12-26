"""The engines the app offers. Weight file names and licences come from models/manifest.tsv."""

from __future__ import annotations

from app import schemas
from app.config import Settings
from app.services.errors import Invalid

_VSR_LICENCE = "NVIDIA Video Effects SDK licence"
# id: (name, description)
ENGINES = {
    "lanczos": ("Plain resize", "No model: the control that every model has to beat."),
    "span": ("SPAN LiveAction", "Fast 2x model trained for live action."),
    "x2plus": ("Real-ESRGAN x2plus", "General 2x model: more detail, slower."),
    "anime": ("Real-ESRGAN anime video", "Small model for drawn animation."),
    "general": ("Real-ESRGAN general", "Small general model that also removes noise."),
    "vsr": ("NVIDIA VSR high", "NVIDIA Video Super Resolution, high quality."),
    "vsr-ultra": ("NVIDIA VSR ultra", "NVIDIA Video Super Resolution, highest quality."),
}


def _manifest(settings: Settings) -> dict[str, tuple[str, str]]:
    """Core engines with weights: id to (file, licence)."""
    lines = (settings.repo_root / "models" / "manifest.tsv").read_text().splitlines()
    rows = (line.split("\t") for line in lines if line and not line.startswith("#"))
    return {row[0]: (row[2], row[5]) for row in rows if row[1] == "core"}


def listing(settings: Settings) -> list[schemas.Engine]:
    weights = _manifest(settings)
    found = []
    for engine, (name, description) in ENGINES.items():
        if engine in weights:
            file, licence = weights[engine]
            installed = (settings.model_store_dir / file).is_file()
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
            )
        )
    return found


def require_installed(settings: Settings, wanted: list[str]) -> None:
    installed = {engine.id: engine.installed for engine in listing(settings)}
    for engine in wanted:
        if engine not in installed:
            raise Invalid(f"unknown engine: {engine}")
        if not installed[engine]:
            raise Invalid(f"engine {engine} is not downloaded yet")
