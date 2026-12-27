"""Write the API contract: python -m app.openapi (from backend/)."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import load_settings
from app.db import make_sessions
from app.main import create_app

TARGET = Path(__file__).resolve().parents[1] / "openapi.json"


def document() -> str:
    # No database or broker is contacted to describe the routes.
    settings = load_settings().model_copy(update={"database_url": "sqlite://"})
    app = create_app(settings, sessions=make_sessions(settings))
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    TARGET.write_text(document())
