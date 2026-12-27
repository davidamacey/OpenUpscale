"""Settings read from the environment. Defaults are the paths inside the containers."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.engine import URL

MEDIA_ROOT_NAMES = ("tv", "movies", "home", "pictures")
_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_url: str
    broker_url: str
    repo_root: Path
    media_dir: Path
    output_dir: Path
    work_dir: Path
    model_store_dir: Path
    plex_url: str = ""
    # Never in a repr, so it cannot reach a log with the settings.
    plex_token: str = field(default="", repr=False)
    ai_grade: bool = True
    # Compares faces on this machine; off until the owner turns it on.
    ai_grade_faces: bool = False

    @property
    def openupscale(self) -> Path:
        return self.repo_root / "openupscale.sh"

    def media_roots(self) -> dict[str, Path]:
        """The mounted media folders by the name the browser uses."""
        found = {name: self.media_dir / name for name in MEDIA_ROOT_NAMES}
        return {name: path for name, path in found.items() if path.is_dir()}


def _switch(name: str, default: bool) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return value in ("on", "true", "yes", "1") if value else default


def _database_url() -> str:
    if url := os.environ.get("DATABASE_URL"):
        return url
    return URL.create(
        "postgresql+psycopg",
        username=os.environ.get("POSTGRES_USER", "openupscale"),
        password=os.environ.get("POSTGRES_PASSWORD"),
        host=os.environ.get("POSTGRES_HOST", "postgres"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ.get("POSTGRES_DB", "openupscale"),
    ).render_as_string(hide_password=False)


def load_settings() -> Settings:
    env = os.environ
    return Settings(
        database_url=_database_url(),
        broker_url=env.get("CELERY_BROKER_URL", "redis://redis:6379/0"),
        repo_root=Path(env.get("OPENUPSCALE_ROOT", _REPO_ROOT)),
        media_dir=Path(env.get("MEDIA_DIR", "/media")),
        output_dir=Path(env.get("OUTPUT_DIR", "/output")),
        work_dir=Path(env.get("WORK_DIR", "/work")),
        model_store_dir=Path(env.get("MODEL_STORE_DIR", "/models")),
        plex_url=env.get("PLEX_URL", ""),
        plex_token=env.get("PLEX_TOKEN", ""),
        ai_grade=_switch("AI_GRADE", True),
        ai_grade_faces=_switch("AI_GRADE_FACES", False),
    )
