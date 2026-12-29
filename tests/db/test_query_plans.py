"""Every query of the repository layer on PostgreSQL, at the size of a big library: no scan of a large table.

Also what only PostgreSQL shows: two first saves at once, and the sweep's updates.
"""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable, Iterator
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.models import (
    Job,
    MediaFile,
    OutputGrade,
    Preset,
    Preview,
    Profile,
    Round,
    TaskRun,
    UploadFile,
    UploadSet,
    utcnow,
)
from app.repositories import (
    batches,
    grades,
    jobs,
    library,
    model_files,
    photos,
    presets,
    previews,
    rounds,
    scans,
    state,
    uploads,
)
from app.repositories.lease import Gone
from app.schemas_photo_values import Area
from sqlalchemy import Engine, create_engine, event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

LARGE = ("rounds", "clips", "outputs", "output_grades", "jobs", "media_files", "upload_files")
# These add up nearly every row of the scored rounds, so reading the tables whole is the right plan.
READS_EVERYTHING = {rounds.results, grades.judged, grades.graded}
SEED = """
INSERT INTO rounds (public_id, name, search, source_kind, held_out, height, motion, status, grade_status)
SELECT gen_random_uuid(), 'r', 'r Show ' || n % 300 || '/' || n || '.mkv', 'film', n % 2 = 0, 480, 'auto',
       CASE WHEN n % 500 = 0 THEN 'rendering' ELSE 'scored' END,
       CASE WHEN n % 500 = 1 THEN 'queued' WHEN n % 500 = 2 THEN 'running' ELSE 'done' END
FROM generate_series(1, 2000) n;
INSERT INTO rounds (public_id, name, search, source_kind, held_out, height, motion, status)
SELECT gen_random_uuid(), 'c', 'c Other ' || n || '.mkv', 'film', false, 480, 'auto', 'cancelled'
FROM generate_series(1, 20000) n;
INSERT INTO clips (public_id, round_id, position, root, path, start_s, seconds, frame_rate, original_status)
SELECT gen_random_uuid(), r.id, p, 'tv', 'Show/' || r.id || '.mkv', 0, 10, 25,
       CASE WHEN r.id % 500 = 3 THEN 'queued' ELSE 'done' END
FROM rounds r, generate_series(0, 7) p WHERE r.status <> 'cancelled';
INSERT INTO outputs (public_id, clip_id, label, engine, status, rank, severe)
SELECT gen_random_uuid(), c.id, chr(65 + e), 'e' || e, 'done', e + 1, false
FROM clips c, generate_series(0, 3) e;
INSERT INTO output_grades (output_id, version, grade, flags, metrics)
SELECT id, 'v1', 50, '[]', '{}' FROM outputs;
INSERT INTO batches (public_id, label) SELECT gen_random_uuid(), 'tv' FROM generate_series(1, 5000);
INSERT INTO jobs (public_id, batch_id, root, path, engine, height, motion, status, target, log)
SELECT gen_random_uuid(), n % 5000 + 1, 'tv', n || '.mkv', 'span', 480, 'auto',
       CASE WHEN n % 2000 = 0 THEN 'queued' WHEN n % 2000 = 1 THEN 'running' ELSE 'done' END,
       'tv/' || n || '.mkv', ''
FROM generate_series(1, 50000) n;
INSERT INTO jobs (public_id, media, root, path, engine, scale, photo_settings, status, target, log, pixels,
                  worker, started_at, finished_at, output_bytes)
SELECT gen_random_uuid(), 'photo', 'home', n || '.jpg', 'x4plus', 2, '{"clean": null}',
       CASE WHEN n % 1000 = 0 THEN 'queued' ELSE 'done' END, 'home/' || n || '.2x.jpg', '', 12000000,
       'gpu0', now(), now(), 1
FROM generate_series(1, 20000) n;
INSERT INTO media_files (public_id, root, path, size_bytes, mtime_ns, height, upscaled, show, title,
                         season, episode, search, sort)
SELECT gen_random_uuid(), CASE WHEN n % 10 = 0 THEN 'movies' ELSE 'tv' END, 'Show ' || n % 200 || '/' || n || '.mkv',
       1, 1, CASE WHEN n % 7 = 0 THEN 1080 WHEN n % 5000 = 1 THEN 2160 ELSE 480 END, n % 1000 = 0,
       'Show ' || n % 200, 'Title ' || md5(n::text), n % 9, n % 24,
       'show ' || n % 200 || ' title ' || md5(n::text) || ' s0' || n % 9 || 'e' || n % 24,
       'show ' || n % 200 || ' ' || n
FROM generate_series(1, 50000) n;
INSERT INTO upload_sets (public_id, media, name, folder)
SELECT gen_random_uuid(), CASE WHEN n % 2 = 0 THEN 'photo' ELSE 'video' END, 'Trip', 'folder' || n
FROM generate_series(1, 100) n;
INSERT INTO upload_files (public_id, set_id, path, original, bytes, modified_ms, status)
SELECT gen_random_uuid(), n % 100 + 1, n || '.jpg', n || '.jpg', 1, 1,
       CASE n % 2000 WHEN 0 THEN 'receiving' WHEN 1 THEN 'checking' ELSE 'ready' END
FROM generate_series(1, 50000) n;
"""


@pytest.fixture
def engine(config: Config) -> Iterator[Engine]:
    command.upgrade(config, "head")
    made = create_engine(config.get_main_option("sqlalchemy.url").replace("%%", "%"))
    yield made
    made.dispose()


def searches(session: Session) -> list[tuple[Callable, tuple, dict]]:
    """The filters of the lists, which one call for each function would leave out."""
    file = session.scalars(select(MediaFile).limit(1)).one()
    after = (file.sort, file.id)
    waits = session.scalars(select(Job.public_id).where(Job.status == "queued").limit(1)).one()
    every = {"q": "", "root": None, "resolution": None, "upscaled": None, "after": None}
    asked = [
        {"q": file.title.split()[1][:8]},
        {"q": "title nothing-like-it"},
        {"q": "show 17", "after": after},
        {"q": "s0"},
        {"root": "movies"},
        {"resolution": "sd", "upscaled": False, "after": after},
        {"upscaled": True},
        {"q": "show", "root": "tv", "resolution": "hd", "upscaled": True},
    ]
    return [
        *((library.page, (), {**every, **filters, "limit": 61}) for filters in asked),
        (library.videos_of, ("tv", "Show 17", None, 2001), {}),
        (jobs.page, (None, 26, "4711"), {}),
        (jobs.page, (None, 26, "", "running"), {}),
        (jobs.page, (None, 26, "mkv", "failed"), {}),
        (jobs.page, (None, 26), {"view": "waiting"}),
        (jobs.page, (waits, 26), {"view": "waiting"}),
        (jobs.page, (None, 26), {"view": "now"}),
        (jobs.page, (None, 26), {"view": "finished"}),
        *(
            (jobs.page, (None, 26), {"view": view, "media": media})
            for view in (None, "waiting", "now", "finished")
            for media in ("video", "photo")
        ),
        (jobs.set_progress, (waits, "gpu0"), {"log": "x", "fps": 1.0}),
        (model_files.update_file, ("span",), {"status": "ready"}),
        (previews.set_output, (-1, "gpu0"), {"status": "done"}),
        (rounds.page, (None, 26, "show 1234"), {}),
        (rounds.page, (None, 26, "nothing-like-it"), {}),
        (rounds.page, (None, 26, "", "rendering", "film"), {}),
        *((rounds.page, (None, 26), {"media": media}) for media in ("video", "photo")),
        (uploads.files, (1, "refused", None, 101), {}),
    ]


def calls(session: Session) -> dict[Callable, tuple]:
    """Arguments for every public function of the repositories that runs a query."""
    round_ = session.scalars(select(Round).where(Round.status == "scored").limit(1)).one()
    job = session.scalars(select(Job).limit(1)).one()
    output = rounds.get(session, round_.public_id).clips[0].outputs[0]
    saved = Preset(name="x", source_kind="film", height=480, motion="auto", output_settings={})
    preview = Preview(root="tv", path="x.mkv", start_s=0, seconds=3, duration_s=9)
    preview.motion, preview.status, preview.frame_rate = "auto", "done", 25
    session.add_all([saved, preview])
    session.flush()
    of_set = session.scalars(select(UploadSet).limit(1)).one()
    upload = session.scalars(select(UploadFile).where(UploadFile.set_id == of_set.id).limit(1))
    upload = upload.one()
    now = utcnow()
    old = now - timedelta(minutes=2)
    stranger = uuid4()
    gone = Gone("gpu0", old, old)
    file = {"root": "tv", "size_bytes": 1, "mtime_ns": 1, "height": 1, "upscaled": False}
    file |= {"show": None, "title": None, "season": None, "episode": None, "search": "", "sort": ""}
    return {
        jobs.get: (job.public_id,),
        jobs.live_by_targets: ([f"tv/{n}.mkv" for n in range(1, 501)],),
        jobs.live_paths: ("tv", [f"{n}.mkv" for n in range(1, 501)]),
        jobs.page: (job.public_id, 25),
        jobs.claim_next: ("gpu0", 0, now, ["x4plus"]),
        jobs.waiting: (),
        jobs.any_waiting: ("photo",),
        jobs.waiting_by_recipe: (),
        jobs.waiting_media: (),
        jobs.recent_times: (200,),
        jobs.first_position: (),
        jobs.running_videos: (),
        jobs.states: ([job.public_id, *(uuid4() for _ in range(99))],),
        jobs.medium_with: ("scunet", "noise"),
        jobs.renew: (stranger, "gpu0", now),
        jobs.requeue_stale: (gone,),
        jobs.interrupt: (stranger, "gpu0"),
        batches.get: (stranger,),
        batches.page: (None, 26, True),
        batches.counts: ([1, 2, 3],),
        batches.media: ([1, 2, 3],),
        batches.results: (1,),
        batches.cancel: (1, now),
        state.preferences: (),
        rounds.get: (round_.public_id,),
        rounds.page: (round_.public_id, 25),
        rounds.key_of: (round_.public_id,),
        rounds.any_rendering: (),
        rounds.waiting_outputs: (),
        rounds.any_waiting: (["x4plus"],),
        rounds.waiting_engine: (stranger,),
        rounds.unscored_videos: (0.0, 3.0),
        rounds.states: ([round_.public_id, *(uuid4() for _ in range(99))],),
        rounds.any_exist: (),
        rounds.claim_output: (stranger, "gpu0", now),
        rounds.output_place: (output.public_id,),
        rounds.renew_output: (-1, "gpu0", now),
        rounds.lock: (-1,),
        rounds.output_for_video: (output.public_id,),
        rounds.clip_for_original: (rounds.get(session, round_.public_id).clips[0].public_id,),
        rounds.waiting_originals: (),
        rounds.waits_for_original: (-1,),
        rounds.set_original: (-1, "done"),
        rounds.set_frame_rate: (-1, 25.0),
        rounds.close_output: (-1, "gpu0", "done"),
        rounds.set_error: (-1, "x"),
        rounds.requeue_stale: (gone,),
        rounds.results: (),
        grades.claim: (stranger, "gpu0", now),
        grades.renew: (-1, "gpu0", now),
        grades.finish: (-1, "gpu0", "done", []),
        grades.waiting_ids: (),
        grades.requeue_stale: (gone,),
        grades.of_round: (round_.id,),
        grades.judged: ("v1",),
        grades.graded: ("v1",),
        library.position: (session.scalars(select(MediaFile.public_id).limit(1)).one(),),
        library.known: ("tv", "Show 1", 1000),
        library.show_of: ("tv", "Show 1/1.mkv"),
        library.videos_of: ("tv", "Show 17", 3, 2001),
        library.states: ("tv", [f"Show {n % 200}/{n}.mkv" for n in range(1, 501)]),
        library.save: ([{**file, "path": "new.mkv"}],),
        library.remove: ([-1],),
        library.set_upscaled: ([-1], True),
        library.was_upscaled: ("tv", "Show 1/1.mkv"),
        library.names: (100, 500),
        library.rename: ([{"id": 1, "title": "x"}],),
        model_files.listing: (),
        model_files.get: ("span",),
        model_files.claim_next: (now,),
        model_files.requeue_stale: (old,),
        photos.claim_previews: ("gpu0", now, 1),
        photos.claim_outputs: ("gpu0", now, 4),
        photos.claim_jobs: ("gpu0", 0, now, 4),
        photos.previews: ([preview.public_id],),
        photos.outputs: ([output.public_id],),
        photos.jobs: ([job.public_id],),
        photos.renew: (Job, [stranger], "gpu0", now),
        photos.any_waiting: (0,),
        photos.waiting_original: (),
        photos.any_running: (),
        photos.unscored: (Area(x=0, y=0, w=9, h=9),),
        photos.recent: (200,),
        photos.waiting_by_recipe: (),
        previews.get: (preview.public_id,),
        previews.waiting_ids: (["x4plus"],),
        previews.waiting_for: (["x4plus"],),
        previews.any_live_with: ("scunet", "noise"),
        previews.claim: (stranger, "gpu0", now),
        previews.renew: (-1, "gpu0", now),
        previews.set_frame_rate: (-1, 25.0),
        previews.is_with: (-1, "gpu0"),
        previews.close: (-1, "gpu0", "done", None),
        previews.requeue_stale: (gone,),
        previews.newest_first: (),
        previews.remove: ([stranger],),
        presets.listing: (50,),
        presets.get: (uuid4(),),
        presets.remove: (saved,),
        scans.get: ("tv", "x.mkv"),
        scans.any_waiting: (),
        scans.claim_next: (now,),
        scans.renew: (-1, now),
        scans.finish: (-1, "done", {}),
        scans.requeue_stale: (old,),
        state.ping: (),
        state.profiles: (),
        state.save_profile: ("film", "span", None),
        state.task_run: ("smoke",),
        state.claim_task: ("smoke", "gpu0", now),
        state.queue_if_due: ("index", now),
        state.fail_stale_task: ("smoke", gone, "x"),
        state.workers: (),
        state.worker: ("gpu0",),
        state.save_worker: ("gpu0", 0, None, now),
        state.save_encoders: ("gpu0", []),
        state.save_lacks: ("gpu0", {}),
        uploads.get_set: (of_set.public_id,),
        uploads.page: ("photo", of_set.public_id, 26),
        uploads.counts: ([1, 2, 3],),
        uploads.booked_bytes: (),
        uploads.files: (of_set.id, None, upload.public_id, 501),
        uploads.file_ids: (of_set.id,),
        uploads.taken_paths: (of_set.id, [f"{n}.jpg" for n in range(100)]),
        uploads.book: (of_set.id, 5, now),
        uploads.unbook: (of_set.id, 5),
        uploads.receiving: (),
        uploads.arrived: (upload.public_id,),
        uploads.any_to_check: (),
        uploads.claim_checks: (now, 50),
        uploads.release: ([1, 2],),
        uploads.requeue_stale: (old,),
        uploads.lock_file: (upload.public_id,),
        uploads.remove_file: (upload,),
        uploads.folders: (),
        uploads.name_of: ("2026-01-01_0123abcd",),
        uploads.known: ([uuid4() for _ in range(50)],),
        uploads.unused_since: (now,),
        uploads.in_use: ("folder1",),
        uploads.last_used: ("2026-01-01_0123abcd",),
        uploads.remove_jobs: ("2026-01-01_0123abcd",),
        uploads.remove_set: (of_set.id,),
    }


def every_query() -> set[Callable]:
    """Public functions, without those that only build a statement or add a row."""
    found = set()
    for module in (
        batches,
        grades,
        jobs,
        library,
        model_files,
        photos,
        presets,
        previews,
        rounds,
        scans,
        state,
        uploads,
    ):
        for name, function in inspect.getmembers(module, inspect.isfunction):
            own = function.__module__ == module.__name__ and not name.startswith("_")
            if own and not name.endswith("_query") and not name.startswith("add"):
                found.add(function)
    # Take keyword arguments. The first is the same statement as claim_task, the others are in searches().
    return found - {
        state.update_task,
        model_files.update_file,
        previews.set_output,
        library.page,
        jobs.set_progress,
    }


def scanned_tables(node: dict) -> list[str]:
    own = [node["Relation Name"]] if node["Node Type"] == "Seq Scan" else []
    return own + [name for child in node.get("Plans", []) for name in scanned_tables(child)]


@pytest.mark.db
def test_no_query_scans_a_large_table(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(SEED))
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("VACUUM ANALYZE"))
    ran: list[tuple] = []

    def remember(_connection, _cursor, statement, parameters, *_):
        ran.append((statement, parameters))

    scanned = {}
    with Session(engine) as session:
        wanted = calls(session)
        assert every_query() == set(wanted), "a new query needs a line in calls()"
        event.listen(engine, "before_cursor_execute", remember)
        single = [(function, arguments, {}) for function, arguments in wanted.items()]
        for function, arguments, named in [*single, *searches(session)]:
            ran.clear()
            session.expire_all()
            function(session, *arguments, **named)
            statements = list(ran)
            assert statements, function
            for statement, parameters in statements:
                explain = f"EXPLAIN (FORMAT JSON) {statement}"
                plan = session.connection().exec_driver_sql(explain, parameters).scalar_one()
                if found := set(scanned_tables(plan[0]["Plan"])) & set(LARGE):
                    name = f"{function.__module__}.{function.__name__} {arguments} {named}"
                    scanned[name] = (function, found)
        event.remove(engine, "before_cursor_execute", remember)
        session.rollback()
    unexpected = {name: found for name, (f, found) in scanned.items() if f not in READS_EVERYTHING}
    assert unexpected == {}


@pytest.mark.db
def test_two_first_saves_of_a_profile_at_once_both_succeed(engine: Engine) -> None:
    sessions = sessionmaker(engine)
    ready, errors = threading.Barrier(5), []

    def save(name: str) -> None:
        with sessions() as session:
            session.execute(select(1))
            ready.wait(30)
            try:
                state.save_profile(session, "film", name, None)
                session.commit()
            except SQLAlchemyError as error:
                errors.append(error)

    threads = [threading.Thread(target=save, args=(f"e{n}",)) for n in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert errors == []
    with sessions() as session:
        assert len(session.scalars(select(Profile)).all()) == 1


@pytest.mark.db
def test_workers_that_claim_at_once_never_take_the_same_job_nor_wait(engine: Engine) -> None:
    sessions = sessionmaker(engine)
    fields = {"root": "tv", "engine": "span", "height": 480, "motion": "auto", "status": "queued"}
    with sessions.begin() as session:
        session.add_all(Job(**fields, path=f"{n}", target=f"{n}", position=-n) for n in range(4))
    ready, taken = threading.Barrier(4), []

    def claim(name: str) -> None:
        with sessions.begin() as session:
            session.execute(select(1))
            ready.wait(30)
            taken.append(jobs.claim_next(session, name, 0, utcnow()))
            # Every row stays locked until all four have theirs.
            ready.wait(30)

    threads = [threading.Thread(target=claim, args=(f"gpu-{n}",)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert len(set(taken) - {None}) == 4
    with sessions() as session:
        assert jobs.claim_next(session, "gpu0", 0, utcnow()) is None


@pytest.mark.db
def test_the_sweep_releases_stale_work_and_a_grade_is_stored_once(engine: Engine) -> None:
    now = utcnow()
    with engine.begin() as connection:
        connection.execute(text(SEED.replace("50000", "4000").replace("2000)", "501)")))
    with Session(engine) as session:
        before = jobs.waiting(session)
        gone = Gone("gpu0", now, now)
        jobs.requeue_stale(session, gone)
        assert jobs.waiting(session) == before + 2
        graded = grades.requeue_stale(session, gone)
        assert all(isinstance(key, UUID) for key in graded)
        assert len(graded) == 1
        assert grades.claim(session, graded[0], "gpu0", now)
        round_ = rounds.get(session, graded[0])
        output = round_.clips[0].outputs[0]
        for _ in range(2):  # the answer to the first commit was lost
            row = OutputGrade(output_id=output.id, version="v2", grade=1.0, flags=[], metrics={})
            grades.finish(session, round_.id, "gpu0", "done", [row])
            session.flush()
        stored = select(OutputGrade).where(OutputGrade.version == "v2")
        assert len(session.scalars(stored).all()) == 1
        session.add(TaskRun(kind="smoke", status="running", log=""))
        session.flush()
        state.fail_stale_task(session, "smoke", gone, "x")
        assert state.task_run(session, "smoke").status == "failed"
