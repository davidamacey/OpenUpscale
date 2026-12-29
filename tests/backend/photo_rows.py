"""Rows of photos, as the services store them, and generated photos in the media folders."""

from pathlib import Path

from app.models import Clip, Job, Output, Preset, Preview, PreviewOutput, Round
from PIL import Image

SETTINGS = {"format": "same", "quality": 95, "clean": None, "location": True}
MADE = {"scale": 2, "photo_settings": SETTINGS}
AREA = {"area_x": 0, "area_y": 0, "area_w": 32, "area_h": 32}
FILE = {"root": "home", "path": "a.png", "media": "photo"}


def photo(settings, path: str = "a.png", size=(64, 48), root: str = "home", **options) -> Path:
    file = settings.media_dir / root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    Image.linear_gradient("L").resize(size).convert("RGB").save(file, **options)
    return file


def job(path: str = "a.png", **fields) -> Job:
    target = f"home/{Path(path).stem}.2x.span"
    row = {**FILE, **MADE, "engine": "span", "status": "queued", "target": target, "path": path}
    return Job(**row | fields)


def preview(*engines: str, **fields) -> Preview:
    state = {"status": "queued", "frame_rate": 0.0, "pixels": 64 * 48}
    versions = [
        PreviewOutput(position=n, label=name, preset="", engine=name, status="queued", **MADE)
        for n, name in enumerate(engines or ("lanczos", "span"))
    ]
    return Preview(**{**FILE, **AREA, **state, "outputs": versions} | fields)


def blind_round(*engines: str, **fields) -> Round:
    clip = Clip(position=0, **FILE, **AREA)
    clip.outputs = [
        Output(label="AB"[n], engine=name) for n, name in enumerate(engines or ("span", "lanczos"))
    ]
    about = {"name": "scans", "source_kind": "old-photo", "held_out": False, "status": "rendering"}
    return Round(**{**about, "media": "photo", "scale": 2, "clips": [clip]} | fields)


def preset(**fields) -> Preset:
    return Preset(**{"name": "Mine", "source_kind": "photo", "media": "photo", **MADE} | fields)
