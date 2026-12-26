"""The committed contract and the migration match the code."""

from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from app import openapi
from app.models import Base
from conftest import ROOT
from sqlalchemy import create_engine, inspect


def _identity_only(difference) -> bool:
    return isinstance(difference, list) and all(
        change[0] == "modify_default" and change[3] == "id" for change in difference
    )


def test_openapi_file_is_current():
    hint = "run: cd backend && python -m app.openapi"
    assert openapi.TARGET.read_text() == openapi.document(), hint


def test_migrations_build_the_models_and_round_trip(tmp_path):
    url = f"sqlite:///{tmp_path}/m.db"
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = create_engine(url)
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    with engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        # SQLite has no identity columns, so it cannot report the one on each integer key.
        assert [d for d in differences if not _identity_only(d)] == []
    engine.dispose()
