"""Queueing a season, a show or a folder in one go: what is left out, and the counts before it is confirmed."""

from __future__ import annotations

import pytest
from app.models import Job, MediaFile
from app.services import media
from conftest import job_body, queue_videos
from sqlalchemy import func, select, update
from test_search import add, index

SEVEN = "Sample Programme/Season 7/Sample Programme - S07E{:02}.avi"
TEN = "Sample Programme/Season 10/Sample Programme - S10E01.avi"
# Of the same season, in a folder of its own.
EXTRA = "More/Sample Programme - S07E04.avi"


def edit(context, path: str, **values) -> None:
    with context.sessions.begin() as session:
        session.execute(update(MediaFile).where(MediaFile.path == path).values(**values))


def body(path: str, scope: str = "path", *, needed_only: bool = True, **choices) -> dict:
    return job_body(path, **choices) | {"scope": scope, "needed_only": needed_only}


def plan(client, asked: dict) -> dict:
    """The counts that are not 0, after making sure that asking changes nothing."""
    before = client.get("/api/queue").json()["waiting"]
    answer = client.post("/api/jobs/plan", json=asked)
    assert answer.status_code == 200, answer.text
    assert client.get("/api/queue").json()["waiting"] == before
    return {name: value for name, value in answer.json().items() if value}


def waiting(client) -> list[str]:
    rows = client.get("/api/jobs", params={"view": "waiting"}).json()["items"]
    return [row["source"].removeprefix("tv/") for row in rows]


@pytest.fixture
def library(client, context, settings, sample):
    add(
        settings,
        sample,
        *(f"tv/{SEVEN.format(n)}" for n in (1, 2, 3, 10)),
        f"tv/{TEN}",
        f"tv/{EXTRA}",
        "tv/Other Show/Other Show - S07E01.avi",
    )
    assert index(client, context)["status"] == "done"
    return client


def test_a_season_is_queued_from_one_of_its_videos_in_the_order_of_its_episodes(library):
    asked = body(SEVEN.format(3), "season")
    assert plan(library, asked) == {"label": "Sample Programme, season 7", "new": 5}
    answer = library.post("/api/jobs", json=asked).json()
    assert (answer["batch"]["label"], answer["batch"]["queued"]) == (
        "Sample Programme, season 7",
        5,
    )
    assert waiting(library) == [
        *(SEVEN.format(n) for n in (1, 2, 3)),
        EXTRA,
        SEVEN.format(10),
    ]


def test_a_show_is_all_its_seasons_and_no_other_show(library):
    asked = body(TEN, "show")
    assert plan(library, asked) == {"label": "Sample Programme", "new": 6}
    library.post("/api/jobs", json=asked).raise_for_status()
    assert waiting(library)[-1] == TEN
    assert not any("Other" in path for path in waiting(library))


def test_videos_that_do_not_need_it_are_counted_and_left_out(library, context):
    edit(context, SEVEN.format(1), height=720)
    edit(context, SEVEN.format(2), upscaled=True)
    edit(context, SEVEN.format(10), height=None)
    # Queued with other settings: another file, but the same video.
    queue_videos(library, SEVEN.format(3), height=720)
    asked = body(SEVEN.format(1), "season")
    counts = {"hd": 1, "finished": 1, "already": 1}
    assert plan(library, asked) == {
        "label": "Sample Programme, season 7", "new": 2, "unmeasured": 1, **counts,
    }  # fmt: skip
    answer = library.post("/api/jobs", json=asked).json()
    assert {name: answer[name] for name in counts} == counts
    assert waiting(library) == [SEVEN.format(3), EXTRA, SEVEN.format(10)]


def test_every_video_can_be_asked_for(library, context):
    edit(context, SEVEN.format(1), height=1080)
    edit(context, SEVEN.format(2), upscaled=True)
    queue_videos(library, SEVEN.format(3), height=720)
    found = plan(library, body(SEVEN.format(1), "season", needed_only=False))
    assert found == {"label": "Sample Programme, season 7", "new": 5}


def test_a_folder_leaves_out_the_same_videos(library, context, settings, sample):
    edit(context, SEVEN.format(1), height=1080)
    add(settings, sample, "tv/Sample Programme/Season 7/new.avi")
    folder = "Sample Programme/Season 7"
    # The new file is not in the index yet, so nobody knows whether it is HD.
    counts = {"label": f"tv/{folder}", "new": 4, "hd": 1, "unmeasured": 1}
    assert plan(library, body(folder)) == counts
    # A request that says nothing about it means every video, as before.
    assert library.post("/api/jobs", json=job_body(folder)).json()["batch"]["queued"] == 5


def test_a_file_that_is_gone_since_it_was_indexed_is_not_queued(library, settings):
    (settings.media_dir / "tv" / EXTRA).unlink()
    (settings.media_dir / "tv" / EXTRA).parent.rmdir()
    assert plan(library, body(SEVEN.format(1), "season"))["new"] == 4


@pytest.mark.parametrize(
    ("path", "values", "scope", "why"),
    [
        (TEN, {"season": None}, "season", "which season"),
        (TEN, {"show": None}, "show", "which show"),
        ("Show/none.mkv", {}, "show", "which show"),
    ],
)
def test_a_video_of_no_known_show_or_season_is_refused(library, context, path, values, scope, why):
    if values:
        edit(context, path, **values)
    for address in ("/api/jobs", "/api/jobs/plan"):
        answer = library.post(address, json=body(path, scope))
        assert answer.status_code == 400
        assert why in answer.json()["detail"]
    with context.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_a_show_has_the_limit_of_a_folder(library, monkeypatch):
    monkeypatch.setattr(media, "MAX_FOLDER_JOBS", 5)
    assert plan(library, body(TEN, "season"))["new"] == 1
    answer = library.post("/api/jobs/plan", json=body(TEN, "show"))
    assert (answer.status_code, "more than 5" in answer.json()["detail"]) == (400, True)
