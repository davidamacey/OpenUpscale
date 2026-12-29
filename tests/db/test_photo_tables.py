"""Photos beside videos in the same tables (revision 0019), on a real PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.models import Clip, Job, Preset, Preview, PreviewOutput, Round, utcnow
from app.repositories import jobs
from sqlalchemy import Engine, create_engine, event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

VIDEOS = """
INSERT INTO batches (public_id, label) VALUES (gen_random_uuid(), 'tv');
INSERT INTO jobs (public_id, batch_id, root, path, engine, height, motion, status, target, log)
SELECT gen_random_uuid(), 1, 'tv', s || '.mkv', 'span', 1080, 'auto', s, 'tv/' || s || '.mkv', 'its log'
FROM unnest(ARRAY['queued', 'running', 'done', 'failed']) s;
INSERT INTO rounds (public_id, name, source_kind, held_out, height, motion, status)
VALUES (gen_random_uuid(), 'pilot', 'film', true, 1080, 'auto', 'scored');
INSERT INTO clips (public_id, round_id, position, root, path, start_s, seconds, frame_rate)
VALUES (gen_random_uuid(), 1, 0, 'tv', 'one.mkv', 30, 20, 25);
INSERT INTO outputs (public_id, clip_id, label, engine, status, rank, severe)
VALUES (gen_random_uuid(), 1, 'A', 'span', 'done', 1, false);
INSERT INTO previews (public_id, root, path, start_s, seconds, duration_s, motion, status, frame_rate)
VALUES (gen_random_uuid(), 'tv', 'one.mkv', 3, 8, 90, 'auto', 'done', 25);
INSERT INTO preview_outputs (public_id, preview_id, position, label, preset, engine, height, output_settings, status)
VALUES (gen_random_uuid(), 1, 0, 'Film', 'Film', 'span', 1080, '{"codec": "hevc"}', 'done');
INSERT INTO presets (public_id, name, source_kind, height, motion, output_settings)
VALUES (gen_random_uuid(), 'Mine', 'film', 720, 'auto', '{"codec": "hevc"}');
UPDATE preferences SET default_preset = 'film';
"""
TABLES = ("jobs", "rounds", "clips", "outputs", "previews", "preview_outputs", "presets")
SETTINGS = {"format": "same", "quality": 95, "clean": None, "location": True}
AREA = {"area_x": 0, "area_y": 10, "area_w": 512, "area_h": 400}
PHOTO = {"media": "photo", "scale": 2, "photo_settings": SETTINGS}
FILE = {"root": "photos", "path": "a.jpg"}


def job(**fields) -> Job:
    return Job(**{**FILE, "engine": "x4plus", "target": str(uuid4()), **PHOTO, **fields})


def preview(**fields) -> Preview:
    state = {"status": "queued", "frame_rate": 0.0, "media": "photo"}
    return Preview(**{**FILE, **state, **AREA, **fields})


def version(**fields) -> PreviewOutput:
    settings = {"scale": 2, "photo_settings": SETTINGS}
    named = {"position": 0, "label": "x", "preset": "x", "engine": "x4plus", "status": "queued"}
    return PreviewOutput(**{**named, **settings, **fields})


def round_(**fields) -> Round:
    named = {"name": "p", "source_kind": "old-photo", "held_out": False, "status": "ready"}
    return Round(**{**named, "media": "photo", "scale": 2, **fields})


def clip(**fields) -> Clip:
    return Clip(**{"position": 0, **FILE, "media": "photo", **AREA, **fields})


def preset(**fields) -> Preset:
    return Preset(**{"name": str(uuid4()), "source_kind": "photo", **PHOTO, **fields})


def engine_of(config: Config) -> Engine:
    return create_engine(config.get_main_option("sqlalchemy.url").replace("%%", "%"))


@pytest.fixture
def engine(config: Config) -> Iterator[Engine]:
    command.upgrade(config, "head")
    made = engine_of(config)
    yield made
    made.dispose()


def contents(engine: Engine, columns: dict[str, list[str]] | None = None) -> dict[str, list[dict]]:
    with engine.connect() as connection:
        return {
            table: [
                dict(row)
                for row in connection.execute(
                    text(f"SELECT {', '.join((columns or {}).get(table, ['*']))} FROM {table}")
                ).mappings()
            ]
            for table in (*TABLES, "preferences")
        }


@pytest.mark.db
def test_a_database_with_videos_is_upgraded_and_keeps_every_value(config: Config) -> None:
    command.upgrade(config, "0018")
    engine = engine_of(config)
    with engine.begin() as connection:
        connection.execute(text(VIDEOS))
    before = contents(engine)
    columns = {table: list(rows[0]) for table, rows in before.items()}
    command.upgrade(config, "0019")
    assert contents(engine, columns) == before
    for table in ("jobs", "rounds", "clips", "previews", "presets"):
        assert {row["media"] for row in contents(engine)[table]} == {"video"}, table
    command.downgrade(config, "0018")
    assert contents(engine) == before
    command.upgrade(config, "head")
    engine.dispose()


@pytest.mark.db
def test_photos_are_stored_beside_videos(engine: Engine) -> None:
    with Session(engine) as session:
        session.add_all([job(pixels=12_000_000), preset(), preview(outputs=[version()])])
        session.add(round_(clips=[clip()]))
        session.commit()
        stored = session.scalars(select(Job)).one()
        assert (stored.media, stored.scale, stored.photo_settings) == ("photo", 2, SETTINGS)
        assert (stored.height, stored.motion, stored.pixels) == (None, None, 12_000_000)
        assert session.scalars(select(Preview)).one().outputs[0].output_settings is None


@pytest.mark.db
@pytest.mark.parametrize(
    "row",
    [
        lambda: job(scale=None),
        lambda: job(scale=3),
        lambda: job(photo_settings=None),
        lambda: job(media="video"),
        lambda: job(media="video", height=1080),
        lambda: job(media="sound", height=1080, motion="auto"),
        lambda: preview(area_w=None),
        lambda: preview(area_w=0),
        lambda: preview(area_x=-1),
        lambda: preview(media="video", start_s=0.0, seconds=8, duration_s=9.0),
        lambda: preview(outputs=[version(scale=None)]),
        lambda: preview(outputs=[version(photo_settings=None)]),
        lambda: round_(scale=None),
        lambda: round_(media="video", height=1080),
        lambda: round_(clips=[clip(area_h=None)]),
        lambda: round_(clips=[clip(media="video", start_s=1.0)]),
        lambda: preset(photo_settings=None),
        lambda: preset(media="video", height=1080, motion="auto"),
    ],
)
def test_a_row_that_is_neither_a_whole_video_nor_a_whole_photo_is_refused(
    engine: Engine, row
) -> None:
    with Session(engine) as session:
        session.add(row())
        with pytest.raises(IntegrityError, match="ck_"):
            session.commit()


@pytest.mark.db
@pytest.mark.parametrize(
    "row", [job, preset, round_, lambda: preview(outputs=[version()])], ids=str
)
def test_the_way_back_refuses_to_lose_photos(config: Config, engine: Engine, row) -> None:
    with Session(engine) as session:
        session.add(row())
        session.commit()
    with pytest.raises(RuntimeError, match="photo"):
        command.downgrade(config, "0018")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == (
            "0019"
        )


def indexes(node: dict) -> set[str]:
    own = {node["Index Name"]} if "Index Name" in node else set()
    return own.union(*(indexes(child) for child in node.get("Plans", [])))


@pytest.mark.db
def test_each_medium_is_claimed_from_an_index_of_its_own(engine: Engine) -> None:
    """Ten thousand photos may be queued before a video, and the other way round."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (public_id, media, root, path, engine, height, motion, scale,"
                " photo_settings, status, target, log, started_at, output_bytes)"
                " SELECT gen_random_uuid(), CASE WHEN photo THEN 'photo' ELSE 'video' END, 'r',"
                " n || '.x', 'span', CASE WHEN photo THEN NULL ELSE 1080 END,"
                " CASE WHEN photo THEN NULL ELSE 'auto' END, CASE WHEN photo THEN 2 END,"
                " CASE WHEN photo THEN '{}'::json END,"
                " CASE WHEN n > 30000 THEN 'queued' ELSE 'done' END, n::text, '', now(), 1"
                " FROM (SELECT n, n % 1000 <> 0 AS photo FROM generate_series(1, 40000) n) s"
            )
        )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("VACUUM ANALYZE"))
    ran: list[tuple] = []
    event.listen(engine, "before_cursor_execute", lambda *seen: ran.append((seen[2], seen[3])))
    with Session(engine) as session:
        for call, index in (
            (lambda: jobs.claim_next(session, "gpu0", 0, utcnow()), "ix_jobs_waiting_video"),
            (
                lambda: jobs.claim_next(session, "gpu0", 0, utcnow(), media="photo"),
                "ix_jobs_waiting_photo",
            ),
            (lambda: jobs.recent_times(session, 200), "ix_jobs_finished"),
        ):
            ran.clear()
            assert call()
            statement, parameters = next(asked for asked in ran if asked[0].startswith("SELECT"))
            plan = session.connection().exec_driver_sql(
                f"EXPLAIN (FORMAT JSON) {statement}", parameters
            )
            assert indexes(plan.scalar_one()[0]["Plan"]) == {index}
        claimed = session.scalars(select(Job).where(Job.status == "running").order_by(Job.media))
        assert [job.media for job in claimed] == ["photo", "video"]
        assert all(height for _, height, *_ in jobs.recent_times(session, 200))
