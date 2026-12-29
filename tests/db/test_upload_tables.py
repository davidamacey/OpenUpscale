"""Uploads (revision 0021) on a real PostgreSQL: there and back, and files that are announced at the same time."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app import schemas_uploads
from app.config import Settings
from app.models import Preferences, UploadFile, UploadSet
from app.services import uploads
from app.services.errors import TooLarge
from sqlalchemy import Engine, create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker

pytestmark = pytest.mark.db


@pytest.fixture
def engine(config: Config) -> Iterator[Engine]:
    made = create_engine(config.get_main_option("sqlalchemy.url").replace("%%", "%"))
    yield made
    made.dispose()


def test_the_tables_come_and_go(config, engine):
    command.upgrade(config, "0018")
    before = set(inspect(engine).get_table_names())
    command.upgrade(config, "0021")
    assert set(inspect(engine).get_table_names()) - before == {"upload_sets", "upload_files"}
    command.downgrade(config, "0018")
    assert set(inspect(engine).get_table_names()) == before
    command.upgrade(config, "head")


def test_files_announced_at_once_share_neither_room_nor_names(config, engine, tmp_path: Path):
    command.upgrade(config, "head")
    settings = Settings(
        database_url="unused", broker_url="unused", upload_dir=tmp_path, upload_max_total_gb=1
    )
    sessions = sessionmaker(engine)
    with sessions.begin() as session:
        session.merge(Preferences(id=1, min_free_disk_gb=0))
    with sessions() as session:
        asked = schemas_uploads.UploadRequest(media="video", files=8, bytes=1)
        made = uploads.create(session, settings, asked)
    ready, taken, refused = threading.Barrier(8), [], []

    def announce() -> None:
        file = uploads.Asked(made.id, "image.mkv", 3 * 10**8, 0)
        with sessions() as session:
            session.execute(select(1))
            ready.wait(30)
            try:
                taken.append(uploads.book(session, settings, file))
            except TooLarge:
                refused.append(1)

    threads = [threading.Thread(target=announce) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert (len(taken), len(refused)) == (3, 5)
    with Session(engine) as session:
        paths = set(session.scalars(select(UploadFile.path)))
        assert paths == {"image.mkv", "image (2).mkv", "image (3).mkv"}
        (row,) = session.scalars(select(UploadSet))
        assert (row.files, row.bytes) == (3, 9 * 10**8)
