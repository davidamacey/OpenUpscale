"""The Alembic revisions on a real PostgreSQL (the db tier).

One database for the module, one test for each promise of the revisions.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "backend" / "alembic.ini"
ALLOWED_IMPORT_ROOTS = {"alembic", "sqlalchemy", *sys.stdlib_module_names}
NAMED_OPS = {
    "create_check_constraint",
    "create_unique_constraint",
    "create_foreign_key",
    "create_primary_key",
    "create_index",
}
NAMED_SA = {
    "CheckConstraint",
    "UniqueConstraint",
    "ForeignKeyConstraint",
    "PrimaryKeyConstraint",
    "Index",
}


def scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))


def applied_revision(config: Config) -> str:
    engine = create_engine(config.get_main_option("sqlalchemy.url"), poolclass=NullPool)
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def revision_files() -> list[Path]:
    return sorted(p for p in Path(scripts().versions).glob("*.py") if p.name != "__init__.py")


@pytest.mark.db
def test_upgrade_empty_to_head(config: Config) -> None:
    command.upgrade(config, "head")

    assert applied_revision(config) == scripts().get_current_head()


@pytest.mark.db
def test_downgrade_to_base_then_upgrade_again(config: Config) -> None:
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    assert applied_revision(config) == scripts().get_current_head()


@pytest.mark.db
def test_models_match_migrations(config: Config) -> None:
    command.upgrade(config, "head")
    command.check(config)  # raises when autogenerate would produce a change

    assert applied_revision(config) == scripts().get_current_head()


def test_there_is_exactly_one_head() -> None:
    heads = scripts().get_heads()
    assert len(heads) == 1, f"merge or rebase the revisions: heads are {heads}"


def test_revisions_import_no_application_code() -> None:
    offenders = []
    for path in revision_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            roots = []
            if isinstance(node, ast.Import):
                roots = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = [node.module.split(".")[0]]
            offenders += [
                f"{path.name}: imports {r}" for r in roots if r not in ALLOWED_IMPORT_ROOTS
            ]
    assert not offenders, offenders


def test_explicit_names_use_op_f() -> None:
    offenders = []
    for path in revision_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            attr = func.attr if isinstance(func, ast.Attribute) else ""
            if attr in NAMED_OPS and node.args and isinstance(node.args[0], ast.Constant):
                offenders.append(f"{path.name}:{node.lineno}: {attr} name needs op.f()")
            if attr in NAMED_SA:
                offenders += [
                    f"{path.name}:{node.lineno}: {attr}(name=...) needs op.f()"
                    for kw in node.keywords
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant)
                ]
    assert not offenders, offenders


@pytest.mark.db
def test_rounds_made_before_search_can_be_found(config: Config) -> None:
    command.upgrade(config, "0004")
    engine = create_engine(config.get_main_option("sqlalchemy.url"), poolclass=NullPool)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO rounds (public_id, name, source_kind, held_out, height, motion, status)"
                " VALUES (gen_random_uuid(), 'Pilot', 'film', false, 1080, 'auto', 'ready'),"
                " (gen_random_uuid(), 'Empty', 'film', false, 1080, 'auto', 'ready')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO clips (public_id, round_id, position, root, path, start_s, seconds,"
                " frame_rate) SELECT gen_random_uuid(), id, 0, 'tv', 'Show/one.mkv', 0, 10, 25"
                " FROM rounds WHERE name = 'Pilot'"
            )
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        found = connection.execute(text("SELECT search FROM rounds ORDER BY id")).scalars().all()
        assert found == ["Pilot Show/one.mkv", "Empty "]
        assert connection.execute(text("SELECT original_status FROM clips")).scalar() == "queued"


@pytest.mark.db
def test_every_installation_leaves_room_on_its_card(config: Config) -> None:
    command.upgrade(config, "0013")
    engine = create_engine(config.get_main_option("sqlalchemy.url"), poolclass=NullPool)
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO worker_state (name, gpus, seen_at) VALUES ('gpu', '[]', now())")
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        needed = connection.execute(text("SELECT min_free_gpu_mb FROM preferences")).scalars()
        assert set(needed) <= {5120}
        assert connection.execute(text("SELECT count(*) FROM worker_state")).scalar() == 0
