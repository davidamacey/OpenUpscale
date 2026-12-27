"""An empty database on a real PostgreSQL for each test (the db tier).

``MIGRATION_TEST_URL`` names a server whose role may create databases. Without it a throwaway
PostgreSQL container is started from the image docker-compose.yml pins; without Docker the
database tests are skipped (CI fails instead). Never the running app's database: each test
creates its own and drops it.
"""

from __future__ import annotations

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
from alembic.config import Config
from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = ROOT / "backend" / "alembic.ini"
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))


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


@pytest.fixture(scope="session")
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
