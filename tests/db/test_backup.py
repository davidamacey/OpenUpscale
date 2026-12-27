"""scripts/backup.sh on a real PostgreSQL, with a stand-in for `docker compose`."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.pool import NullPool

pytestmark = pytest.mark.db
ROOT = Path(__file__).resolve().parents[2]
COMPOSE = """#!/usr/bin/env bash
echo "$*" >> "$LOG"
[[ $1 == compose ]] || exec "$DOCKER" "$@"
[[ $2 == exec ]] || exit 0
shift 4
exec "$DOCKER" exec -i "$("$DOCKER" ps -q --filter "publish=$PORT")" "$@"
"""


class App:
    def __init__(self, folder: Path, url: URL) -> None:
        self.root, self.url, self.log = folder / "app", url, folder / "docker.log"
        (folder / "bin").mkdir()
        (folder / "bin/docker").write_text(COMPOSE)
        (folder / "bin/docker").chmod(0o755)
        shutil.copytree(ROOT / "scripts", self.root / "scripts")
        (self.root / ".env").write_text(
            f"POSTGRES_USER={url.username}\nPOSTGRES_DB={url.database}\n"
        )
        self.env = os.environ | {
            "PATH": f"{folder / 'bin'}:{os.environ['PATH']}",
            "DOCKER": str(shutil.which("docker")), "PORT": str(url.port), "LOG": str(self.log),
        }  # fmt: skip

    def backup(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.root / "scripts/backup.sh", *args],
            env=self.env, check=False, capture_output=True, text=True, timeout=120,
        )  # fmt: skip

    def saved(self) -> list[Path]:
        return sorted((self.root / "results/backups").iterdir())

    def sql(self, statement: str) -> list:
        engine = create_engine(self.url, poolclass=NullPool)
        with engine.begin() as connection:
            done = connection.execute(text(statement))
            return list(done.scalars()) if done.returns_rows else []


@pytest.fixture
def app(tmp_path: Path, config: Config) -> App:
    made = App(tmp_path, make_url(config.get_main_option("sqlalchemy.url")))
    made.sql("CREATE TABLE scores (name text PRIMARY KEY)")
    made.sql("INSERT INTO scores VALUES ('span')")
    return made


def test_what_was_saved_is_put_back_and_nothing_else_stays(app: App) -> None:
    done = app.backup()
    assert done.returncode == 0, done.stderr
    (dump,) = app.saved()
    assert dump.stat().st_mode & 0o077 == 0
    assert "compose stop" not in app.log.read_text()
    app.sql("DELETE FROM scores")
    app.sql("CREATE TABLE made_later (id int)")
    done = app.backup("--restore", str(dump))
    assert done.returncode == 0, done.stderr
    assert app.sql("SELECT name FROM scores") == ["span"]
    assert app.sql("SELECT to_regclass('made_later')::text") == [None]
    left = app.sql(f"SELECT datname FROM pg_database WHERE datname LIKE '{app.url.database}%'")
    assert left == [app.url.database]


def test_the_backup_that_is_put_back_is_never_written_over(app: App) -> None:
    date = app.log.parent / "bin/date"  # a clock that stands still: both backups get the same time
    date.write_text("#!/bin/sh\necho 20260101-120000\n")
    date.chmod(0o755)
    assert app.backup().returncode == 0
    (dump,) = app.saved()
    app.sql("DELETE FROM scores")
    done = app.backup("--restore", str(dump))
    assert done.returncode == 0, done.stderr
    assert app.sql("SELECT name FROM scores") == ["span"]
    assert len(app.saved()) == 2


def test_a_file_that_is_no_backup_stops_nothing(app: App, tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("not a dump")
    assert app.backup("--restore", str(tmp_path / "notes.txt")).returncode != 0
    assert "compose stop" not in app.log.read_text()


def test_a_backup_that_breaks_off_changes_nothing(app: App) -> None:
    app.sql("INSERT INTO scores SELECT md5(i::text) FROM generate_series(1, 20000) i")
    assert app.backup().returncode == 0
    (dump,) = app.saved()
    dump.write_bytes(dump.read_bytes()[:-200_000])
    app.sql("INSERT INTO scores VALUES ('newer')")
    done = app.backup("--restore", str(dump))
    assert done.returncode != 0
    assert app.sql("SELECT count(*) FROM scores") == [20002]
