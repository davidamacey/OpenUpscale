"""What waits of photos is left alone by everything that is about videos, and the other way round."""

from datetime import timedelta

import photo_rows as rows
import pytest
from app.models import Job, Output, Preview, utcnow
from app.repositories import jobs, photos, previews
from app.services import queue as queue_service
from app.services.wire import aware
from app.worker import previews as video_previews
from app.worker import recover, render, upscale
from conftest import install, queue_videos
from sqlalchemy import select


def store(context, *found) -> list:
    with context.sessions.begin() as session:
        session.add_all(found)
        session.flush()
        return [row.public_id for row in found]


def states(context, table) -> list[str]:
    with context.sessions() as session:
        return list(session.scalars(select(table.status).order_by(table.id)))


@pytest.fixture
def waiting(context):
    return store(context, rows.preview(), rows.blind_round(), rows.job())


def test_the_worker_for_videos_takes_no_photo(context, queue, waiting):
    with context.sessions() as session:
        assert not queue_service.goes_first(session)
        output = session.scalars(select(Output.public_id)).first()
        queue_service.wake(session, queue)
    video_previews.run_waiting(context)
    render.render_output(context, output)
    assert not upscale.run_next(context)
    recover.gpu(context, queue, utcnow())
    assert queue.sent == []
    for table in (Preview, Output, Job):
        assert set(states(context, table)) == {"queued"}


def test_ten_waiting_photos_do_not_keep_a_video_from_being_previewed(client, context):
    store(context, *(rows.preview() for _ in range(10)))
    asked = {
        "root": "tv",
        "path": "Show/one.mkv",
        "seconds": 3,
        "settings": [{"preset_id": "film"}],
    }
    install(context.settings, context.sessions, "x4plus", "webphoto", "anime", "general", "x2plus")
    answer = client.post("/api/previews", json=asked)
    assert answer.status_code == 200, answer.text


def test_lost_photo_work_waits_again_and_is_not_sent(context, queue, waiting):
    old = utcnow() - timedelta(minutes=5)
    with context.sessions.begin() as session:
        for table in (Preview, Output, Job):
            for row in session.scalars(select(table)):
                row.status, row.worker, row.heartbeat_at = "running", "gpu0", old
    recover.gpu(context, queue, utcnow())
    assert queue.sent == []
    for table in (Preview, Output, Job):
        assert set(states(context, table)) == {"queued"}


def test_a_photo_that_stops_its_worker_three_times_says_so_of_a_photo(context):
    store(context, rows.job(status="running", worker="gpu0", interrupted=2))
    with context.sessions.begin() as session:
        jobs.requeue_stale(session, recover.gone("gpu0", utcnow()))
        [job] = session.scalars(select(Job))
        session.refresh(job)
        assert job.status == "failed" and "during this photo" in job.note


def test_a_preset_for_photos_is_not_among_those_for_videos(client, context):
    [key] = store(context, rows.preset())
    assert "Mine" not in {preset["name"] for preset in client.get("/api/presets").json()}
    assert client.delete(f"/api/presets/{key}").status_code == 404


def test_each_medium_waits_for_its_own_media_folder_only(client, context):
    queue_videos(client)
    store(context, rows.job())
    with context.sessions() as session:
        settings = context.settings
        assert "home" in queue_service.blocked(session, settings, "photo")
        assert queue_service.blocked(session, settings, "video") is None
        assert "home" in queue_service.hold(session, settings)


def test_a_model_that_a_photo_waits_for_stays(context):
    from app.services.model_files import in_use

    clean = {**rows.SETTINGS, "clean": "noise"}
    store(context, rows.job(photo_settings=clean))
    with context.sessions() as session:
        assert in_use(session, "scunet") == "a photo in the queue needs it"
        assert in_use(session, "span") == "a photo in the queue needs it"
        assert in_use(session, "dejpg") is None


def test_the_lane_takes_several_and_keeps_only_its_own(context):
    keys = store(context, *(rows.job(f"{n}.png") for n in range(3)))
    now = utcnow()
    with context.sessions.begin() as session:
        assert photos.claim_jobs(session, "gpu0", 0, now, 2) == keys[:2]
        assert photos.claim_jobs(session, "gpu1", 1, now, 2) == keys[2:]
    with context.sessions.begin() as session:
        photos.renew(session, Job, keys, "gpu0", now + timedelta(hours=1))
    with context.sessions() as session:
        beats = [aware(job.heartbeat_at) for job in photos.jobs(session, keys)]
    assert [beat > now for beat in beats] == [True, True, False]


def test_a_job_that_was_interrupted_three_times_fails(context):
    [key] = store(context, rows.job())
    for state in ("queued", "queued", "failed"):
        with context.sessions.begin() as session:
            photos.claim_jobs(session, "gpu0", 0, utcnow(), 1)
            jobs.interrupt(session, key, "gpu1")
        assert states(context, Job) == ["running"], "of another worker"
        with context.sessions.begin() as session:
            jobs.interrupt(session, key, "gpu0")
        assert states(context, Job) == [state]


def test_the_lane_sees_whether_something_waits_for_its_card(context):
    def waits(card: int | None) -> bool:
        with context.sessions() as session:
            return photos.any_waiting(session, card)

    assert not waits(0)
    store(context, rows.job(card=1))
    assert (waits(0), waits(1), waits(None)) == (False, True, False)
    store(context, rows.preview())
    assert waits(None)


def test_only_photos_are_claimed_by_the_lane(client, context):
    queue_videos(client)
    store(context, rows.preview(), rows.blind_round(), rows.job())
    now = utcnow()
    with context.sessions.begin() as session:
        assert len(photos.claim_previews(session, "gpu0", now, 5)) == 1
        assert len(photos.claim_outputs(session, "gpu0", now, 5)) == 2
        assert len(photos.claim_jobs(session, "gpu0", 0, now, 5)) == 1
        assert previews.waiting_ids(session, media="photo") == []
        [clip] = [found[1] for found in [photos.waiting_original(session)] if found]
        assert clip.path == "a.png"


@pytest.mark.parametrize(
    ("area", "found"), [((0, 0, 8, 8), 1), ((32, 0, 8, 8), 0), ((31, 31, 9, 9), 1), (None, 1)]
)
def test_a_part_of_a_photo_in_an_unscored_round_is_known(context, area, found):
    from app.schemas_photo_values import Area

    store(context, rows.blind_round(), rows.blind_round(status="scored"))
    asked = Area(**dict(zip("xywh", area, strict=True))) if area else None
    with context.sessions() as session:
        assert photos.unscored(session, asked) == [("home", "a.png")][:found]
