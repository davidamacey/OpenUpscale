"""The Alembic revisions on a real PostgreSQL (the db tier).

``MIGRATION_TEST_URL`` names a server whose role may create databases. Without it a throwaway
PostgreSQL container is started from the image docker-compose.yml pins; without Docker the
database tests are skipped (CI fails instead). Never the running app's database: each test
creates its own and drops it. The structure follows the claude-setup migration template.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import URL, create_engine, make_url, text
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


def docker(*args: str, timeout: int = 60) -> str:
    done = subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=timeout
    )
    return done.stdout.strip()


def no_docker_reason() -> str | None:
    if shutil.which("docker") is None:
        return "docker is not installed"
    try:
        docker("info", "--format", "{{.ServerVersion}}")
    except subprocess.SubprocessError:
        return "the Docker daemon does not answer"
    return None


def wait_until_ready(container: str) -> None:
    deadline = time.monotonic() + 120
    while True:
        try:
            # Over TCP: the temporary server of a first start answers only on the socket.
            docker("exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
            return
        except subprocess.CalledProcessError:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


@pytest.fixture(scope="module")
def server() -> Iterator[URL]:
    if given := os.environ.get("MIGRATION_TEST_URL"):
        yield make_url(given)
        return
    if reason := no_docker_reason():
        if os.environ.get("CI"):
            pytest.fail(f"the database tests must run in CI: {reason}")
        pytest.skip(f"no MIGRATION_TEST_URL and {reason}")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    image = re.search(r"image: (postgres:\S+)", compose).group(1)
    password = uuid.uuid4().hex
    container = docker(
        "run",
        "-d",
        "--rm",
        "--tmpfs=/var/lib/postgresql",
        "-p=127.0.0.1::5432",
        f"-e=POSTGRES_PASSWORD={password}",
        image,
        timeout=600,
    )
    try:
        wait_until_ready(container)
        port = int(docker("port", container, "5432/tcp").rsplit(":", 1)[1])
        yield URL.create("postgresql+psycopg", "postgres", password, "127.0.0.1", port, "postgres")
    finally:
        docker("rm", "-f", "-v", container)


@pytest.fixture
def config(server: URL) -> Iterator[Config]:
    """Alembic on an empty database of its own, dropped afterwards."""
    name = f"migration_{uuid.uuid4().hex}"
    admin = create_engine(server, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        made = Config(str(ALEMBIC_INI))
        url = server.set(database=name).render_as_string(hide_password=False)
        made.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        yield made
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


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
